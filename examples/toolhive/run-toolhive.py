"""Owner-authored Linux CI fixture; inspect actual CI artifacts for execution outcomes.

One output directory is one attempt. This file has not been run locally.
Operation timeouts record failure; they never introduce a process killer/reaper.
"""
import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit, urlunsplit

SOURCE_COMMIT = "790c464ecb68066bd95babe4ceec7e5a0f6d711f"
SOURCE_URL = "https://codeload.github.com/stacklok/toolhive/tar.gz/" + SOURCE_COMMIT
SOURCE_SIZE = 11088340
SOURCE_SHA = "f86fbd0f4b20707fdcb60da2a662c811b946911b4f88e8f6aeac2428712f4e1f"
CLI_URL = "https://github.com/stacklok/toolhive/releases/download/v0.76.0/toolhive_0.76.0_linux_amd64.tar.gz"
CLI_SIZE = 45473993
CLI_SHA = "f81e0a301647eeb5037320d164434181e631a9c93402cd0b7e20d60d1d2147f9"
CLI_BINARY_SIZE = 143192224
CLI_BINARY_SHA = "050adc3602e8a3a3a43efaf2b99976eca6bd782c4cbfdc787d376abddd31616d"
IMAGE_URL = "https://github.com/h0lang/h0-mcp/releases/download/v0.1.7/h0-mcp-linux-amd64-image.tar.gz"
IMAGE_SIZE = 20118
IMAGE_SHA = "02cd21a68e94d8303bedb30d4a8288a40dbc65533cdc44e825a2792c60fb2567"
IMAGE_TAG = "h0-mcp:0.1.7"
NATIVE_SHA = "ce61ac1092f8552d347e12be064d1793ab902bdd3b9129eb7b5e907ac07c5af9"
CLIENT_SHA = "7f5b1464e72c7a371f63682fab940bf4e4be80ff53726841dc53586e91970b46"
CASES_SHA = "505ea1cba2bf82b958c27970d00d2d5798dac4b5c09f9c67136531213492b4b3"
H0_SOURCE_SHA = "a5685d87def816b23a41f4204697c8f863ebfd6adc3d6feebc3f626f907e397e"
VALIDATOR_SHA = "0ae3dc9cd5e0308cfb2753099f8e81dffddd32cf1387d9c0b28fd640e0095f1f"
GO_MOD_SHA = "3e188303d610d6300d9a5e0012cfa88a43039acb0f319ce402f86d047f4f2bf7"
GO_SUM_SHA = "28f7dab62e344801e369a4f66642275eb182d2d3e53d29a2bedfe0cf597ec258"
ALLOWED_DOWNLOAD_HOSTS = {"github.com", "release-assets.githubusercontent.com", "codeload.github.com"}
CORE_FILES = {
    "go.mod": "375b96ad0a8aeffa8fb21e0755ae15e07c106c36d2b50d53fb2f5b3746a14921",
    "mcpcompat/client/client.go": "5d2d5a071b4d0e7c12a734f1b8c6bf5023e88b1c66a6646550e494798961a007",
    "mcpcompat/client/errors.go": "694af1f5bdd16d06b807d6d8f4b42393ed9e7a3640c54aa75b422db89284b0fa",
    "mcpcompat/client/transport/streamable_http.go": "b99a01be2817e5e486ec97517d09fa8c1e50d12b9a0e4b885b14a9ff8b3e9741",
    "mcpcompat/mcp/content.go": "77df5ca969a44d2523dcb34500ba9375a4e9a7d8fdbc4443bd275277042d7965",
    "mcpcompat/mcp/initialize.go": "cc24122b62b5adc7fe7c7efccd540b4df0543fa004f43c3a96bddff993cc74b1",
    "mcpcompat/mcp/jsonrpc.go": "679f0fa208d27bd302eb54b1ee572892fa775d7bb02ad1fe01851f4144f5a59b",
    "mcpcompat/mcp/tools.go": "de527aea81aa20a6085b1b4f7fb634c6083fbf8c424fa9436b57f77f07f355c5",
}
SDK_FILES = {
    "internal/jsonrpc2/wire.go": "1655b71dd4491cf0661fbe478ef9c79639dc93e0578ebc03809ed3f156c25a83",
    "jsonrpc/jsonrpc.go": "cedbb6f20e77bac2da6377b7d676de4623a89356c37859472228d8010ef72a6c",
}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(value, ensure_ascii=True, indent=2).encode("utf-8") + b"\n"
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def copy_new(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as src, destination.open("xb") as dst:
        shutil.copyfileobj(src, dst)


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        require(target.scheme == "https" and target.hostname in ALLOWED_DOWNLOAD_HOSTS,
                "Unexpected download redirect")
        require(target.username is None and target.password is None, "Credential-bearing redirect")
        return super().redirect_request(request, fp, code, msg, headers, newurl)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        raise RuntimeError("Local health endpoint redirected")


def download(root, name, url, size, expected):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), SafeRedirect())
    path = root / "downloads" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    save(path.with_suffix(path.suffix + ".intent.json"), {"URL": url, "expected_bytes": size,
         "expected_sha256": expected, "one_attempt": True, "started_at": now()})
    received = 0
    deadline = time.monotonic() + 180
    with opener.open(urllib.request.Request(url, headers={"User-Agent": "H0-owned-CI-fixture"}), timeout=30) as response:
        require(response.status == 200, "Download did not return 200")
        target = urlsplit(response.geturl())
        require(target.scheme == "https" and target.hostname in ALLOWED_DOWNLOAD_HOSTS,
                "Unexpected final download origin")
        final_url = urlunsplit((target.scheme, target.netloc, target.path, "", ""))
        with path.open("xb") as stream:
            while True:
                require(time.monotonic() < deadline, "Download operation deadline exceeded")
                block = response.read(1024 * 1024)
                if not block:
                    break
                received += len(block)
                require(received <= size, "Download exceeds pinned size")
                stream.write(block)
            stream.flush()
            os.fsync(stream.fileno())
    actual = file_hash(path)
    require(received == size and actual == expected, "Download bytes/SHA do not match pin")
    save(path.with_suffix(path.suffix + ".json"), {"URL": url, "final_URL": final_url,
         "bytes": received, "sha256": actual, "anonymous_TLS": True, "finished_at": now()})
    return path


def safe_name(name):
    require(name and "\\" not in name and "\x00" not in name, "Unsafe archive name")
    value = PurePosixPath(name)
    require(not value.is_absolute() and all(part not in ("..", "") and ":" not in part for part in value.parts),
            "Unsafe archive path")
    return value


def extract_source(archive, destination, record):
    destination.mkdir(parents=True, exist_ok=False)
    files, skipped, seen, roots = {}, [], set(), set()
    total = 0
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            name = safe_name(member.name)
            roots.add(name.parts[0])
            require(roots == {"toolhive-" + SOURCE_COMMIT}, "Unexpected pinned source archive root")
            relative = PurePosixPath(*name.parts[1:])
            if str(relative) == ".":
                require(member.isdir(), "Source root is not a directory")
                continue
            key = str(relative)
            require(key not in seen, "Duplicate source archive member")
            seen.add(key)
            target = destination.joinpath(*relative.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            require(member.isfile() or member.issym(), "Nonregular source archive member")
            if member.issym():
                require(key == "AGENTS.md" and member.linkname == "CLAUDE.md", "Unexpected source symlink")
                skipped.append({"path": key, "target": member.linkname, "extracted": False})
                total += len(member.linkname.encode("utf-8"))
                continue
            require(member.size <= 20 * 1024 * 1024, "Unexpectedly large source member")
            reader = tar.extractfile(member)
            require(reader is not None, "Missing regular member data")
            data = reader.read()
            require(len(data) == member.size, "Truncated source member")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
            target.chmod(member.mode & 0o777)
            total += len(data)
            files[key] = {"sha256": digest(data), "bytes": len(data),
                          "git_blob": hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()}
    require(len(files) == 3476 and len(skipped) == 1 and total == 50320642,
            "Pinned source archive inventory differs")
    require(file_hash(destination / "go.mod") == GO_MOD_SHA and file_hash(destination / "go.sum") == GO_SUM_SHA,
            "Released module files differ")
    save(record, {"source_commit": SOURCE_COMMIT, "archive_sha256": SOURCE_SHA,
         "archive_identity_basis": "Pinned official archive already independently matched all 3477 Git blobs",
         "regular_files": len(files), "source_bytes_including_symlink_target": total,
         "symlinks_not_extracted": skipped, "files": files})
    return files


def extract_cli(archive, destination):
    destination.mkdir(parents=True, exist_ok=False)
    members = []
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            name = str(safe_name(member.name))
            require(name in {"LICENSE", "README.md", "thv"} and member.isfile(), "Unexpected CLI member")
            require(name not in members, "Duplicate CLI member")
            members.append(name)
            reader = tar.extractfile(member)
            require(reader is not None, "Missing CLI member")
            target = destination / name
            with target.open("xb") as stream:
                shutil.copyfileobj(reader, stream)
            target.chmod(member.mode & 0o777)
    binary = destination / "thv"
    require(set(members) == {"LICENSE", "README.md", "thv"}, "Incomplete CLI archive")
    require(binary.stat().st_size == CLI_BINARY_SIZE and file_hash(binary) == CLI_BINARY_SHA,
            "CLI executable identity differs")
    with binary.open("rb") as stream:
        header = stream.read(64)
    require(header[:6] == b"\x7fELF\x02\x01" and int.from_bytes(header[18:20], "little") == 62,
            "CLI is not Linux AMD64 ELF")
    require(os.access(binary, os.X_OK), "Archive thv member is not executable")
    return binary


def image_identity(archive):
    files = {}
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            key = str(safe_name(member.name))
            if member.isdir():
                continue
            require(member.isfile() and key not in files and member.size < 4 * 1024 * 1024,
                    "Unexpected image archive member")
            reader = tar.extractfile(member)
            require(reader is not None, "Missing image member")
            files[key] = reader.read()
            if key.startswith("blobs/sha256/"):
                require(digest(files[key]) == key.split("/")[-1], "Image blob SHA mismatch")
    manifest = json.loads(files["manifest.json"])
    require(type(manifest) is list and len(manifest) == 1 and manifest[0]["RepoTags"] == [IMAGE_TAG],
            "Unexpected image tag/manifest")
    entry = manifest[0]
    config_bytes = files[str(safe_name(entry["Config"]))]
    config = json.loads(config_bytes)
    require(config["architecture"] == "amd64" and config["os"] == "linux", "Wrong native image platform")
    require(config["config"]["Entrypoint"] == ["/h0-mcp"], "Unexpected image entrypoint")
    require(config["config"].get("Labels", {}).get("org.opencontainers.image.version") == "0.1.7",
            "Wrong native image version label")
    diff_ids, found = [], []
    for layer_name in entry["Layers"]:
        packed = files[str(safe_name(layer_name))]
        raw = gzip.decompress(packed) if packed[:2] == b"\x1f\x8b" else packed
        diff_ids.append("sha256:" + digest(raw))
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
            for member in tar:
                key = str(safe_name(member.name))
                require(member.isdir() or member.isfile(), "Unexpected native layer entry")
                if member.isfile() and key == "h0-mcp":
                    reader = tar.extractfile(member)
                    require(reader is not None, "Native entry missing")
                    data = reader.read()
                    require(len(data) == 51305 and digest(data) == NATIVE_SHA, "Native executable SHA mismatch")
                    found.append({"path": key, "bytes": len(data), "sha256": digest(data)})
    require(diff_ids == config["rootfs"]["diff_ids"] and len(found) == 1, "Image layer identity differs")
    def descriptor_blob(descriptor, media_type):
        require(type(descriptor) is dict and descriptor.get("mediaType") == media_type,
                "Unexpected OCI descriptor media type")
        value = descriptor.get("digest")
        require(type(value) is str and re.fullmatch(r"sha256:[0-9a-f]{64}", value) is not None,
                "Invalid OCI descriptor digest")
        data = files["blobs/sha256/" + value.split(":")[1]]
        require(type(descriptor.get("size")) is int and descriptor["size"] == len(data)
                and value == "sha256:" + digest(data), "OCI descriptor size/SHA differs")
        return data

    require(json.loads(files["oci-layout"]) == {"imageLayoutVersion": "1.0.0"}, "Wrong OCI layout")
    outer = json.loads(files["index.json"])
    require(outer.get("schemaVersion") == 2 and outer.get("mediaType") == "application/vnd.oci.image.index.v1+json"
            and len(outer["manifests"]) == 1, "Unexpected outer OCI index")
    index_descriptor = outer["manifests"][0]
    index = json.loads(descriptor_blob(index_descriptor, "application/vnd.oci.image.index.v1+json"))
    require(index.get("schemaVersion") == 2 and index.get("mediaType") == index_descriptor["mediaType"],
            "Invalid OCI index object")
    selected = [item for item in index["manifests"]
                if item.get("platform") == {"architecture": "amd64", "os": "linux"}]
    require(len(selected) == 1, "Expected exactly one Linux AMD64 manifest")
    manifest_descriptor = selected[0]
    oci_manifest = json.loads(descriptor_blob(manifest_descriptor, "application/vnd.oci.image.manifest.v1+json"))
    require(oci_manifest.get("schemaVersion") == 2 and oci_manifest.get("mediaType") == manifest_descriptor["mediaType"],
            "Invalid OCI manifest object")
    config_descriptor = oci_manifest["config"]
    require(descriptor_blob(config_descriptor, "application/vnd.oci.image.config.v1+json") == config_bytes,
            "OCI/Docker config links differ")
    require(len(oci_manifest["layers"]) == len(entry["Layers"]), "OCI/Docker layer count differs")
    for descriptor, layer_name in zip(oci_manifest["layers"], entry["Layers"]):
        require(descriptor_blob(descriptor, "application/vnd.oci.image.layer.v1.tar+gzip") == files[layer_name]
                and layer_name == "blobs/sha256/" + descriptor["digest"].split(":")[1],
                "OCI/Docker layer links differ")
    known = {index_descriptor["digest"]: {"role": "index", "descriptor": index_descriptor},
             manifest_descriptor["digest"]: {"role": "manifest", "descriptor": manifest_descriptor},
             config_descriptor["digest"]: {"role": "config", "descriptor": config_descriptor}}
    require(len(known) == 3, "OCI identities unexpectedly overlap")
    for field in ("Cmd", "OnBuild", "Healthcheck"):
        require(not config["config"].get(field), "Unexpected active image config " + field)
    return {"tag": IMAGE_TAG, "config_id": "sha256:" + digest(config_bytes),
            "diff_ids": diff_ids, "native": found[0], "container_image_config": config,
            "verified_identity_chain": known}


def validate_loaded_image(inspected, image):
    require(type(inspected) is dict, "Loaded image inspect is not an object")
    known = image["verified_identity_chain"]
    identity = inspected.get("Id")
    require(identity in known, "Loaded image ID is outside verified OCI chain")
    descriptor = inspected.get("Descriptor")
    if descriptor is not None:
        require(type(descriptor) is dict and descriptor.get("digest") == identity,
                "Loaded descriptor does not identify loaded image")
        expected = known[identity]["descriptor"]
        require(descriptor.get("mediaType") == expected["mediaType"]
                and type(descriptor.get("size")) is int and descriptor["size"] == expected["size"],
                "Loaded descriptor metadata differs")
    config = image["container_image_config"]
    require(inspected.get("Architecture") == config["architecture"] == "amd64"
            and inspected.get("Os") == config["os"] == "linux", "Loaded image platform differs")
    require(inspected.get("RootFS") == {"Type": "layers", "Layers": image["diff_ids"]},
            "Loaded image rootfs differs")
    actual_config = inspected.get("Config")
    require(type(actual_config) is dict, "Loaded image Config absent")
    for field in ("User", "Env", "Entrypoint", "WorkingDir", "Labels"):
        require(actual_config.get(field) == config["config"].get(field), "Loaded image config differs: " + field)
    for field in ("Cmd", "OnBuild", "Healthcheck"):
        require(not actual_config.get(field), "Unexpected active loaded image config " + field)
    return {"daemon_image_id": identity, "daemon_identity_role": known[identity]["role"],
            "daemon_descriptor": descriptor, "verified_identity_chain": known,
            "config_id": image["config_id"], "source_config_fields_match": True,
            "rootfs_diff_ids_match": True, "platform": "linux/amd64"}


class Commands:
    def __init__(self, root, env):
        self.root, self.env, self.children, self.files, self.records = root, env, [], [], []

    def start(self, label, args, cwd, stdout=None, stderr=None):
        require(re.fullmatch(r"[a-z0-9-]+", label) is not None, "Unsafe command label")
        destination = self.root / "commands"
        destination.mkdir(exist_ok=True)
        out = stdout or destination / (label + ".stdout.log")
        err = stderr or destination / (label + ".stderr.log")
        out.parent.mkdir(parents=True, exist_ok=True)
        err.parent.mkdir(parents=True, exist_ok=True)
        save(destination / (label + ".intent.json"), {"argv": list(map(str, args)),
             "cwd": str(cwd), "started_at": now(), "retry": False})
        streams = [out.open("xb"), err.open("xb")]
        self.files.extend(streams)
        process = subprocess.Popen(list(map(str, args)), cwd=str(cwd), env=self.env,
                                   stdin=subprocess.DEVNULL, stdout=streams[0], stderr=streams[1],
                                   close_fds=True)
        entry = {"label": label, "pid": process.pid, "argv": list(map(str, args)),
                 "stdout": str(out.relative_to(self.root)), "stderr": str(err.relative_to(self.root)),
                 "process": process, "streams": streams, "finished": False, "wait_observations": 0}
        self.children.append(entry)
        return entry

    def finish(self, entry, timeout):
        require(not entry["finished"], "Owned process record already finalized")
        process = entry["process"]
        entry["wait_observations"] += 1
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            save(self.root / "commands" / (entry["label"] + ".wait-timeout-" + str(entry["wait_observations"]) + ".json"), {
                "at": now(), "pid": process.pid, "wait_timeout_seconds": timeout,
                "returncode_at_observation": process.poll(), "custom_termination_attempted": False})
            raise RuntimeError("Owned command wait timed out: " + entry["label"])
        for stream in entry["streams"]:
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
        entry["finished"] = True
        record = {k: v for k, v in entry.items() if k not in ("process", "streams")}
        record.update(returncode=code, finished_at=now())
        for key in ("stdout", "stderr"):
            record[key + "_sha256"] = file_hash(self.root / entry[key])
        save(self.root / "commands" / (entry["label"] + ".json"), record)
        self.records.append(record)
        return record

    def run(self, label, args, cwd, timeout=60, checked=True):
        entry = self.start(label, args, cwd)
        record = self.finish(entry, timeout)
        if checked:
            require(record["returncode"] == 0, "Command failed: " + label)
        return record

    def output(self, record):
        return (self.root / record["stdout"]).read_bytes()


def isolated_environment(root, go, docker):
    env = {"PATH": os.pathsep.join(dict.fromkeys([str(go.parent), str(docker.parent),
            str(Path(sys.executable).resolve().parent), "/usr/bin", "/bin"])),
           "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "TZ": "UTC", "TERM": "dumb",
           "CI": "true", "GITHUB_ACTIONS": "true", "NO_COLOR": "1",
           "PYTHONDONTWRITEBYTECODE": "1", "GOTOOLCHAIN": "local", "GOENV": "off",
           "GOAUTH": "off", "GOTELEMETRY": "off", "CGO_ENABLED": "0", "GOWORK": "off",
           "GOOS": "linux", "GOARCH": "amd64", "GOFLAGS": "-mod=readonly",
           "GOPROXY": "https://proxy.golang.org", "GOSUMDB": "sum.golang.org", "GOVCS": "*:off",
           "TOOLHIVE_USAGE_METRICS_ENABLED": "false", "TOOLHIVE_SKIP_UPDATE_CHECK": "true"}
    locations = {"TMPDIR": "tmp", "TMP": "tmp", "TEMP": "tmp", "GOCACHE": "cache/go-build",
                 "GOMODCACHE": "cache/go-mod", "GOPATH": "cache/go-path", "DOCKER_CONFIG": "docker-config",
                 "XDG_CONFIG_HOME": "xdg/config", "XDG_DATA_HOME": "xdg/data",
                 "XDG_CACHE_HOME": "xdg/cache", "XDG_STATE_HOME": "xdg/state",
                 "XDG_RUNTIME_DIR": "xdg/runtime"}
    for key, relative in locations.items():
        path = root / relative
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        env[key] = str(path)
    require("HOME" not in env and "CODEX_HOME" not in env and "GITHUB_TOKEN" not in env and "GH_TOKEN" not in env,
            "Forbidden environment inheritance")
    config = Path(env["XDG_CONFIG_HOME"]) / "toolhive" / "config.yaml"
    config.parent.mkdir(parents=True)
    with config.open("xb") as stream:
        stream.write(b"clients:\n  registered_clients: []\ndisable_usage_metrics: true\n")
    save(root / "runtime" / "controlled-environment.json", {"values": env,
         "parent_environment_copied": False, "HOME_or_CODEX_HOME_repurposed": False,
         "provider_keys_passed": False, "fresh_config": str(config)})
    return env


def json_objects(raw):
    decoder, text, offset, rows = json.JSONDecoder(), raw.decode("utf-8"), 0, []
    while offset < len(text):
        while offset < len(text) and text[offset].isspace():
            offset += 1
        if offset == len(text):
            break
        value, offset = decoder.raw_decode(text, offset)
        rows.append(value)
    return rows


def module_evidence(root, source, modules, packages):
    locked = {}
    for line in (source / "go.sum").read_text(encoding="utf-8").splitlines():
        path, version, value = line.split()
        locked[(path, version)] = value
    cache = root / "cache" / "go-mod"
    critical = {}
    for path, version, expected_files in [
        ("github.com/stacklok/toolhive-core", "v0.0.64", CORE_FILES),
        ("github.com/modelcontextprotocol/go-sdk", "v1.9.0", SDK_FILES),
    ]:
        module = next(value for value in modules if value["Path"] == path)
        require(module.get("Version") == version and not module.get("Replace"), "Critical module version changed")
        directory = Path(module["Dir"]).resolve(strict=True)
        require(directory.is_relative_to(cache.resolve()), "Critical module is outside isolated cache")
        verified = {}
        for relative, expected in expected_files.items():
            actual = file_hash(directory / relative)
            require(actual == expected, "Reviewed critical module source differs: " + path + "/" + relative)
            verified[relative] = actual
        prefix = cache / "cache" / "download" / path / "@v" / version
        zip_path, ziphash_path, info_path = Path(str(prefix) + ".zip"), Path(str(prefix) + ".ziphash"), Path(str(prefix) + ".info")
        h1 = ziphash_path.read_text(encoding="utf-8").strip()
        require(h1 == locked[(path, version)] and h1.startswith("h1:"), "Module cache hash disagrees with released go.sum")
        info = json.loads(info_path.read_bytes())
        require(info["Version"] == version, "Module info version mismatch")
        origin = info.get("Origin")
        core_origin_matches = None
        if path.endswith("/toolhive-core") and isinstance(origin, dict) and origin.get("Hash"):
            core_origin_matches = origin["Hash"] == "af769a1d31b584e5fcf3906eb3d0af8fca68dcab"
            require(core_origin_matches, "Published core module origin differs from reviewed tag source")
        critical[path] = {"version": version, "cache_zip_sha256": file_hash(zip_path),
                          "cache_zip_bytes": zip_path.stat().st_size, "ziphash_h1": h1,
                          "released_go_sum_h1": locked[(path, version)], "info": info,
                          "core_Origin_Hash_matches_reviewed_Git_if_available": core_origin_matches,
                          "reviewed_source_files_exact": verified,
                          "full_module_Git_tree_match_claimed": False}
    active = {}
    for package in packages:
        module = package.get("Module")
        if module is not None:
            key = module["Path"] + "@" + module.get("Version", "main-source")
            active[key] = {"Path": module["Path"], "Version": module.get("Version"), "Main": module.get("Main", False)}
    evidence = {"full_declared_module_graph_count": len(modules),
                "compiled_active_package_graph_count_including_standard": len(packages),
                "compiled_active_module_count": len(active), "compiled_active_modules": active,
                "critical_module_evidence": critical, "go_mod_sha256": GO_MOD_SHA, "go_sum_sha256": GO_SUM_SHA,
                "full_transitive_behavior_review_claimed": False,
                "module_origin_limit": "Missing Origin metadata stays unverified; selected file identity and go.sum are distinct from a full Git tree assertion."}
    save(root / "source" / "module-identity-critical.json", evidence)
    return evidence


def native_observation(value):
    return {"container_id": value["Id"], "image_id": value["Image"],
            "entrypoint": value["Config"].get("Entrypoint"), "pid": value["State"].get("Pid"),
            "started_at": value["State"].get("StartedAt"), "restart_count": value["RestartCount"],
            "running": value["State"]["Running"]}


def scoped_ids(commands, docker, root, name, label):
    record = commands.run(label, [docker, "ps", "-a", "--no-trunc", "--filter",
                          "label=toolhive-basename=" + name, "--format", "{{.ID}}"], root, timeout=20)
    ids = commands.output(record).decode("ascii").split()
    require(all(re.fullmatch(r"[0-9a-f]{64}", value) for value in ids), "Invalid Docker container ID")
    return ids


def inspect_container(commands, docker, root, identifier, label, missing_ok=False):
    record = commands.run(label, [docker, "inspect", "--type", "container", identifier], root,
                          timeout=30, checked=False)
    if record["returncode"]:
        error = (root / record["stderr"]).read_text(encoding="utf-8", errors="replace")
        require(missing_ok and ("No such object" in error or "No such container" in error),
                "Container inspect failed for a reason other than absence")
        return None
    values = json.loads(commands.output(record))
    require(type(values) is list and len(values) == 1 and values[0]["Id"] == identifier,
            "Unexpected scoped container inspect")
    return values[0]


def stderr_checkpoint(root, label):
    """Observe an immutable prefix of the original foreground stderr, without signals."""
    unix_before, mono_before = time.time_ns(), time.monotonic_ns()
    raw = (root / "runtime" / "thv.stderr.log").read_bytes()
    unix_after, mono_after = time.time_ns(), time.monotonic_ns()
    prefix = root / "runtime" / (label + ".stderr-prefix.log")
    with prefix.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    record = {"bytes": len(raw), "prefix_sha256": digest(raw),
              "prefix_file": str(prefix.relative_to(root)),
              "unix_ns_before": unix_before, "unix_ns_after": unix_after,
              "monotonic_ns_before": mono_before, "monotonic_ns_after": mono_after,
              "observed_at": now()}
    save(root / "runtime" / (label + ".json"), record)
    return record


def classify_stop_evidence(raw, before, after_spawn, events, identifier, name):
    """Pure byte/event classifier. No process APIs or product imports."""
    problems, logs, event_rows = [], [], []
    require(type(raw) is bytes and type(before) is dict and type(after_spawn) is dict,
            "Missing controlled stop checkpoints")
    p, q = before["bytes"], after_spawn["bytes"]
    require(type(p) is int and type(q) is int and 0 <= p <= q <= len(raw),
            "Stderr size regressed across controlled stop")
    require(digest(raw[:p]) == before["prefix_sha256"] and
            digest(raw[:q]) == after_spawn["prefix_sha256"], "Stderr prefix changed")
    low, high = before["unix_ns_before"], after_spawn["unix_ns_after"]
    require(type(low) is int and type(high) is int and 0 < low <= high,
            "Invalid stop observation clock interval")
    require(before["monotonic_ns_after"] <= after_spawn["monotonic_ns_before"],
            "Stop checkpoint monotonic order differs")
    markers = ("retry attempt", "docker socket unavailable, will retry",
               "error checking if container is running",
               "restart attempt", "attempting to re-attach", "successfully re-attached",
               "failed to re-attach", "re-attachment cancelled",
               "transport is no longer running, attempting automatic restart")
    offset = 0
    for line in raw.splitlines(keepends=True):
        start, end = offset, offset + len(line)
        offset = end
        text = line.decode("utf-8", errors="strict")
        matches = [m for m in markers if m in text.lower()]
        if not matches:
            continue
        phase = "before_stop" if end <= p else "after_spawn" if start >= q else "transition_unknown"
        kind = "retry_or_reattach_observed"
        try:
            row = json.loads(text)
        except (ValueError, TypeError):
            row = None
        if (phase == "after_spawn" and line.endswith(b"\n") and type(row) is dict):
            message, error = row.get("msg"), row.get("error")
            if (matches == ["re-attachment cancelled"] and message == "re-attachment cancelled or timed out" and type(error) is str
                    and "context canceled" in error.lower()
                    and "deadline" not in error.lower() and "timed out" not in error.lower()):
                kind = "stop_associated_context_cancellation"
            elif (matches == ["transport is no longer running, attempting automatic restart"]
                  and message == "transport is no longer running, attempting automatic restart"):
                kind = "post_stop_monitor_notice_not_restart_proof"
        if kind == "retry_or_reattach_observed":
            problems.append("Retry/reattachment marker before stop, ambiguous, or actual activity: " + str(start))
        logs.append({"start_byte": start, "end_byte": end, "phase": phase,
                     "classification": kind, "matching_markers": matches, "raw_JSON": row,
                     "line_sha256": digest(line)})
    actions = {}
    require(type(events) is list, "Docker events must be a list")
    for event in events:
        require(type(event) is dict and event["Actor"]["ID"] == identifier and
                event["Actor"]["Attributes"].get("toolhive-basename") == name,
                "Unexpected container in exact-owned events")
        ns = event.get("timeNano")
        require(type(ns) is int and ns > 0, "Docker event lacks integer timeNano")
        action = event.get("Action", event.get("status"))
        require(type(action) is str, "Docker event action missing")
        actions[action] = actions.get(action, 0) + 1
        phase = "before_stop" if ns < low else "after_spawn" if ns > high else "transition_unknown"
        event_rows.append({"action": action, "timeNano": ns, "phase": phase, "container_id": identifier})
        if action in ("create", "start", "restart", "attach") and phase != "before_stop":
            problems.append("Container activation/attachment in stop or ambiguous interval: " + action)
    if not all(actions.get(key, 0) == 1 for key in ("create", "start", "die", "destroy")):
        problems.append("Single-container lifecycle events not established")
    if actions.get("restart", 0) != 0 or actions.get("attach", 0) > 1:
        problems.append("Container restart or extra attachment observed")
    return {"observations_verified": not problems, "problems": problems,
            "stderr_bytes": len(raw), "stderr_sha256": digest(raw),
            "before_stop_bytes": p, "after_spawn_bytes": q,
            "log_marker_records": logs, "event_records": event_rows,
            "event_action_counts": actions,
            "stop_associated_cancellation_count": sum(x["classification"] ==
                "stop_associated_context_cancellation" for x in logs),
            "post_stop_monitor_notice_count": sum(x["classification"] ==
                "post_stop_monitor_notice_not_restart_proof" for x in logs),
            "no_container_restart_observed": actions.get("restart", 0) == 0,
            "reattachment_absence_absolutely_proven": False,
            "original_internal_policy_modified": False,
            "limit": "Post-spawn cancellation/monitor text is not completed restart proof. "
                     "Original DEBUG-only success messages may not be visible. Identity/events/ordinary "
                     "cleanup and all fourteen operations remain separate required gates."}


def execute(output):
    require(__debug__, "Normal Python is required")
    require(sys.platform == "linux" and platform.machine().lower() in {"x86_64", "amd64"}, "Linux AMD64 CI only")
    require(os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_REPOSITORY") == "h0lang/h0-mcp",
            "Owned GitHub CI only")
    run_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    require(run_attempt.isdigit() and int(run_attempt) >= 1, "Missing CI attempt identity")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    require(run_id.isdigit(), "Missing CI identity")
    temporary = Path(os.environ.get("RUNNER_TEMP", "")).resolve(strict=True)
    require(output.is_absolute(), "Output must be absolute")
    require(output.parent.resolve(strict=True).is_relative_to(temporary), "Output must be inside RUNNER_TEMP")
    require(not output.exists() and not output.is_symlink(), "Output already exists; do not repeat attempt")
    root = output.parent.resolve(strict=True) / output.name
    root.mkdir(mode=0o700)
    save(root / "attempt-intent.json", {"started_at": now(), "run_id": run_id,
         "attempt": int(run_attempt), "source_commit": SOURCE_COMMIT, "one_outer_launch": True,
         "original_supervisor_policy_unmodified": True, "no_automatic_outer_retry": True})
    result = {"format": "h0-toolhive-owned-linux-ci-v1", "passed": False, "started_at": now(),
              "model_calls": 0, "outside_adoption_verified": False, "full_agent_tested": False,
              "raw_wire_or_request_ID_claim": False, "this_unique_attempt_previously_started": False,
              "CI_run_id": run_id, "CI_run_attempt": int(run_attempt),
              "original_internal_retry_policy": {"max_retries": 10, "modified": False},
              "errors": [], "one_outer_launch": True, "outer_retry_count": 0}
    commands, foreground, identifier, docker, env = None, None, None, None, None
    thv, name, image, event_start, client_record = None, "h0-thv-" + run_id + "-a" + run_attempt, None, None, None
    operation_ok, cleanup_ok = False, False
    native_before = None
    try:
        here = Path(__file__).resolve().parent
        inputs = {"client-main.go": CLIENT_SHA, "validate-client.py": VALIDATOR_SHA,
                  "fixtures/toolhive-cases.json": CASES_SHA, "fixtures/h0-mcp.h0": H0_SOURCE_SHA}
        for relative, expected in inputs.items():
            require(file_hash(here / relative) == expected, "Reviewed fixture input changed: " + relative)
        save(root / "runtime" / "input-identity.json", {"files": inputs, "orchestrator_sha256": file_hash(Path(__file__))})
        go_found, docker_found = shutil.which("go"), shutil.which("docker")
        require(go_found is not None and docker_found is not None, "Go/Docker prerequisite unavailable")
        go, docker = Path(go_found).resolve(strict=True), Path(docker_found).resolve(strict=True)
        env = isolated_environment(root, go, docker)
        commands = Commands(root, env)
        version = commands.run("go-version", [go, "version"], root)
        require(commands.output(version).decode().split()[:3] == ["go", "version", "go1.27.4"], "Go1.27.4 required")
        commands.run("docker-version", [docker, "version", "--format", "{{json .}}"], root)
        source_archive = download(root, "toolhive-source.tar.gz", SOURCE_URL, SOURCE_SIZE, SOURCE_SHA)
        cli_archive = download(root, "toolhive-cli.tar.gz", CLI_URL, CLI_SIZE, CLI_SHA)
        image_archive = download(root, "h0-mcp-image.tar.gz", IMAGE_URL, IMAGE_SIZE, IMAGE_SHA)
        source = root / "source" / "upstream"
        inventory = extract_source(source_archive, source, root / "source" / "extraction.json")
        thv = extract_cli(cli_archive, root / "cli")
        image = image_identity(image_archive)
        save(root / "downloads" / "native-image-identity.json", image)
        own = source / "h0_owner_fixture_client"
        own.mkdir(exist_ok=False)
        copy_new(here / "client-main.go", own / "main.go")
        binary = root / "build" / "original-client"
        binary.parent.mkdir()
        commands.run("go-build", [go, "build", "-mod=readonly", "-buildvcs=false", "-o", binary,
                     "./h0_owner_fixture_client"], source, timeout=600)
        module = commands.run("go-module-graph", [go, "list", "-m", "-json", "all"], source, timeout=120)
        modules = json_objects(commands.output(module))
        active = commands.run("go-active-packages", [go, "list", "-deps", "-compiled", "-json",
                               "./h0_owner_fixture_client"], source, timeout=120)
        packages = json_objects(commands.output(active))
        module_proof = module_evidence(root, source, modules, packages)
        commands.run("go-module-verify", [go, "mod", "verify"], source, timeout=120)
        commands.run("go-client-buildinfo", [go, "version", "-m", binary], source)
        for relative, expected in inventory.items():
            require(file_hash(source / relative) == expected["sha256"], "Original source changed during build")
        require(file_hash(source / "go.mod") == GO_MOD_SHA and file_hash(source / "go.sum") == GO_SUM_SHA,
                "Readonly module files changed")
        save(root / "source" / "module-identity.json", {"go_mod_sha256": GO_MOD_SHA,
             "go_sum_sha256": GO_SUM_SHA, "graph": modules, "module_proof": module_proof,
             "source_files_unchanged": len(inventory), "full_transitive_behavior_review_claimed": False})
        save(root / "build" / "verification.json", {"compiled": True, "client_sha256": file_hash(binary),
             "client_bytes": binary.stat().st_size, "source_sha256": CLIENT_SHA,
             "ToolHive_source_commit": SOURCE_COMMIT, "CGO_ENABLED": "0", "module_files_unchanged": True})
        cli_version = commands.run("thv-version", [thv, "version"], root)
        require(re.search(rb"(?<![0-9.])v?0\.76\.0(?![0-9.])", commands.output(cli_version)) is not None,
                "CLI version output differs")
        commands.run("validator-self-test", [sys.executable, "-I", "-B", here / "validate-client.py", "--self-test"], root)
        commands.run("docker-load", [docker, "load", "--input", image_archive], root)
        loaded = commands.run("docker-loaded-image", [docker, "image", "inspect", IMAGE_TAG], root)
        inspected_image = json.loads(commands.output(loaded))
        require(type(inspected_image) is list and len(inspected_image) == 1, "Expected one loaded image")
        loaded_identity = validate_loaded_image(inspected_image[0], image)
        save(root / "runtime" / "loaded-image-identity.json", loaded_identity)
        require(not scoped_ids(commands, docker, root, name, "owned-prestate"), "Owned workload already exists")
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        endpoint = "http://127.0.0.1:" + str(port) + "/mcp"
        event_start = now()
        argv = [thv, "run", "--transport", "stdio", "--proxy-mode", "streamable-http", "--host", "127.0.0.1",
                "--proxy-port", str(port), "--name", name, "--foreground", "--permission-profile", "none",
                "--network", "none", "--read-only-rootfs", "--otel-tracing-enabled=false", "--otel-metrics-enabled=false",
                "--otel-metrics-on-transport-port=false", "--otel-enable-prometheus-metrics-path=false", IMAGE_TAG]
        foreground = commands.start("thv-foreground", argv, root,
                                    root / "runtime" / "thv.stdout.log", root / "runtime" / "thv.stderr.log")
        ready_deadline, attempt, ready = time.monotonic() + 75, 0, False
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        while time.monotonic() < ready_deadline:
            require(foreground["process"].poll() is None, "Foreground ToolHive exited before readiness")
            attempt += 1
            ids = scoped_ids(commands, docker, root, name, "ready-containers-" + str(attempt))
            require(len(ids) <= 1, "Multiple containers for this unique workload")
            if ids:
                if identifier is None:
                    identifier = ids[0]
                require(ids[0] == identifier, "Managed container changed during readiness")
                native = inspect_container(commands, docker, root, identifier, "ready-inspect-" + str(attempt))
                require(native["Image"] in image["verified_identity_chain"], "Wrong managed image")
                require(native["Config"].get("Entrypoint") == image["container_image_config"]["config"]["Entrypoint"],
                        "Wrong managed entrypoint")
                require(native["Config"]["Labels"].get("toolhive-basename") == name, "Wrong workload ownership")
                require(native["Config"]["Labels"].get("toolhive-transport") == "stdio", "Wrong backend transport")
                require(native["HostConfig"]["NetworkMode"] == "none" and native["HostConfig"]["ReadonlyRootfs"],
                        "Requested container confinement absent")
                require(native["RestartCount"] == 0, "Docker restart observed")
                health = {"attempt": attempt, "at": now(), "SDK_initialize_attempts": 0}
                try:
                    with opener.open("http://127.0.0.1:" + str(port) + "/health", timeout=2) as response:
                        raw = response.read(65537)
                        require(len(raw) <= 65536, "Oversized health response")
                        health.update(status=response.status, body=raw.decode("utf-8"))
                        value = json.loads(raw)
                        ready = (native["State"]["Running"] is True and response.status == 200 and
                                 value.get("status") == "healthy" and value.get("transport") == "streamable-http")
                except (urllib.error.URLError, TimeoutError, OSError) as error:
                    health["not_ready_exception"] = type(error).__name__
                save(root / "runtime" / ("health-" + str(attempt) + ".json"), health)
                if ready:
                    native_before = native_observation(native)
                    require(type(native_before["pid"]) is int and native_before["pid"] > 0,
                            "Running native process PID was not observed")
                    save(root / "runtime" / "native-before-client.json", native_before)
                    break
            time.sleep(0.5)
        require(ready, "Bounded proxy/container readiness failed; no MCP retry")
        commands.run("thv-owned-status", [thv, "status", name, "--format", "json"], root)
        commands.run("thv-owned-list", [thv, "list", "--format", "json"], root)
        client_record = commands.run("original-client", [binary, endpoint, here / "fixtures" / "toolhive-cases.json",
                          here / "fixtures" / "h0-mcp.h0"], root, timeout=300, checked=False)
        report_path = root / "runtime" / "client" / "client-report.json"
        copy_new(root / client_record["stdout"], report_path)
        require(client_record["returncode"] == 0, "Original client component run failed")
        verified = commands.run("validate-client", [sys.executable, "-I", "-B", here / "validate-client.py", report_path], root)
        validation = json.loads(commands.output(verified))
        require(validation.get("client_record_valid") is True, "Client record was not independently validated")
        save(root / "runtime" / "client" / "validation.json", validation)
        after = inspect_container(commands, docker, root, identifier, "after-client-inspect")
        require(after["State"]["Running"] is True and after["RestartCount"] == 0,
                "Managed container did not remain running through selected calls")
        native_after = native_observation(after)
        save(root / "runtime" / "native-after-client.json", native_after)
        require(native_before == native_after, "Observed native identity changed across selected calls")
        operation_ok = True
        result["client"] = validation
    except Exception as error:
        result["errors"].append({"phase": "operation", "type": type(error).__name__, "message": str(error)})
    finally:
        lifecycle = {"client_Close_is_separate_from_container_exit": True, "normal_stop_calls": 0,
                     "normal_rm_calls": 0, "custom_kill_or_reaper_calls": 0,
                     "managed_container_id": identifier, "cleanup_started_at": now()}
        if foreground is not None:
            cleanup_errors = []

            def cleanup_error(action, error):
                detail = {"phase": "cleanup", "action": action, "type": type(error).__name__, "message": str(error)}
                cleanup_errors.append(detail)
                result["errors"].append(detail)

            stop_before, stop_after_spawn = None, None
            stop_authorized = False
            lifecycle["stop_authorized"] = False
            try:
                require(identifier is not None, "No owned native identity before stop")
                before_stop_ids = scoped_ids(commands, docker, root, name, "before-stop-containers")
                lifecycle["container_ids_before_stop"] = before_stop_ids
                require(before_stop_ids == [identifier], "Ambiguous workload ownership before stop")
                current = inspect_container(commands, docker, root, identifier, "before-stop-inspect")
                require(current["Config"].get("Labels", {}).get("toolhive-basename") == name and
                        current["Config"].get("Labels", {}).get("toolhive-transport") == "stdio",
                        "Native workload labels differ before stop")
                native_pre_stop = native_observation(current)
                lifecycle["native_before_stop"] = native_pre_stop
                save(root / "runtime" / "native-before-stop.json", native_pre_stop)
                require(native_before is not None and native_pre_stop == native_before,
                        "Native identity changed or unavailable before controlled stop")
                require(foreground["process"].poll() is None, "Foreground exited before controlled stop")
                stop_before = stderr_checkpoint(root, "before-stop")
                lifecycle["before_stop_checkpoint"] = stop_before
                stop_authorized = True
                lifecycle["stop_authorized"] = True
            except Exception as error:
                cleanup_error("before_stop_observation", error)
            try:
                require(stop_authorized, "Name-based stop withheld: ownership or observation unverified")
                save(root / "runtime" / "controlled-stop-intent.json", {
                    "requested_at": now(), "unix_ns": time.time_ns(),
                    "monotonic_ns": time.monotonic_ns(), "owned_container_id": identifier,
                    "foreground_pid": foreground["process"].pid,
                    "foreground_returncode_at_observation": foreground["process"].poll(),
                    "before_stop_checkpoint": stop_before, "normal_named_stop_only": True})
                lifecycle["normal_stop_calls"] += 1
                stop_entry = commands.start("thv-stop", [thv, "stop", name], root)
                # Bytes written while Popen returned remain an explicit transition interval.
                try:
                    stop_after_spawn = stderr_checkpoint(root, "after-stop-spawn")
                    lifecycle["after_stop_spawn_checkpoint"] = stop_after_spawn
                except Exception as error:
                    cleanup_error("after_stop_spawn_observation", error)
                stopped = commands.finish(stop_entry, 330)
                lifecycle["stop_returncode"] = stopped["returncode"]
                require(stopped["returncode"] == 0, "Original named stop failed")
            except Exception as error:
                cleanup_error("ordinary_stop", error)
            try:
                fg = commands.finish(foreground, 45)
                lifecycle["foreground_returncode"] = fg["returncode"]
                require(fg["returncode"] == 0, "Foreground ToolHive did not exit successfully")
            except Exception as error:
                cleanup_error("original_foreground_wait", error)
            try:
                remaining = scoped_ids(commands, docker, root, name, "cleanup-containers")
                lifecycle["remaining_container_ids_before_remove"] = remaining
                if remaining:
                    require(identifier is not None and remaining == [identifier],
                            "Name-based removal withheld: ambiguous captured workload identity")
                    before_remove = inspect_container(commands, docker, root, identifier, "before-remove-inspect")
                    lifecycle["before_remove_running"] = before_remove["State"]["Running"]
                    require(before_remove["Config"].get("Labels", {}).get("toolhive-basename") == name and
                            before_remove["Config"].get("Labels", {}).get("toolhive-transport") == "stdio",
                            "Native workload labels differ before removal")
                    require(native_before is not None and before_remove["Image"] == native_before["image_id"] and
                            before_remove["Config"].get("Entrypoint") == native_before["entrypoint"] and
                            before_remove["State"].get("StartedAt") == native_before["started_at"] and
                            before_remove["RestartCount"] == 0,
                            "Native workload identity differs before removal")
                    require(before_remove["State"]["Running"] is False,
                            "Name-based removal withheld: captured container is still running")
                    # This is the one ordinary named removal, not a repeated stop or a Docker kill.
                    lifecycle["normal_rm_calls"] += 1
                    removed = commands.run("thv-rm", [thv, "rm", name], root, timeout=330, checked=False)
                    lifecycle["rm_returncode"] = removed["returncode"]
                    require(removed["returncode"] == 0, "Original named removal failed")
            except Exception as error:
                cleanup_error("ordinary_remove", error)
            if not foreground["finished"]:
                try:
                    # Observe the same owned process after ordinary removal; do not relaunch or signal it.
                    fg = commands.finish(foreground, 45)
                    lifecycle["foreground_returncode"] = fg["returncode"]
                    require(fg["returncode"] == 0, "Foreground ToolHive exit was nonzero")
                except Exception as error:
                    cleanup_error("same_foreground_post_remove_wait", error)
            try:
                require(identifier is not None, "No owned container identity was captured")
                require(inspect_container(commands, docker, root, identifier, "final-container-inspect", missing_ok=True) is None,
                        "Owned container still exists")
                lifecycle["owned_container_absent"] = True
            except Exception as error:
                cleanup_error("native_absence_observation", error)
            try:
                event_end = now()
                events_record = commands.run("docker-events", [docker, "events", "--since", event_start, "--until", event_end,
                    "--filter", "type=container", "--filter", "label=toolhive-basename=" + name,
                    "--format", "{{json .}}"], root, timeout=30)
                events_path = root / "runtime" / "docker-events.jsonl"
                copy_new(root / events_record["stdout"], events_path)
                copy_new(root / events_record["stderr"], root / "runtime" / "docker-events.stderr.log")
                events = [json.loads(line) for line in events_path.read_bytes().splitlines() if line.strip()]
                actions = {}
                for event in events:
                    require(event["Actor"]["Attributes"].get("toolhive-basename") == name,
                            "Unowned event in filtered stream")
                    require(event["Actor"]["ID"] == identifier, "Multiple container IDs in this attempt")
                    action = event.get("Action", event.get("status"))
                    actions[action] = actions.get(action, 0) + 1
                lifecycle["events_since"] = event_start
                lifecycle["events_until"] = event_end
                lifecycle["event_action_counts"] = actions
                require(all(actions.get(key, 0) == 1 for key in ("create", "start", "die", "destroy")) and
                        actions.get("restart", 0) == 0, "Single-container lifecycle events not established")
                phase = classify_stop_evidence((root / "runtime" / "thv.stderr.log").read_bytes(),
                                               stop_before, stop_after_spawn, events, identifier, name)
                save(root / "runtime" / "stop-phase-observation.json", phase)
                lifecycle["stop_phase_observation"] = phase
                require(phase["observations_verified"], "Original retry/identity/event phase criterion failed")
            except Exception as error:
                cleanup_error("raw_events_and_log_observation", error)
            lifecycle["cleanup_unknown"] = bool(cleanup_errors)
            cleanup_ok = not cleanup_errors
        else:
            lifecycle["no_managed_launch_attempted"] = True
            lifecycle["cleanup_unknown"] = False
        if commands is not None:
            for entry in commands.children:
                if not entry["finished"] and entry["process"].poll() is not None:
                    try:
                        commands.finish(entry, 0)
                    except Exception as error:
                        result["errors"].append({"phase": "final_owned_wait", "message": str(error)})
            outstanding = [{"label": entry["label"], "pid": entry["pid"],
                            "returncode_at_observation": entry["process"].poll()}
                           for entry in commands.children if not entry["finished"]]
            lifecycle["unfinalized_owned_processes"] = outstanding
            if outstanding:
                cleanup_ok = False
                result["errors"].append({"phase": "owned_process_observation", "message": "Unfinalized process/logs; no custom kill performed"})
        save(root / "runtime" / "lifecycle.json", lifecycle)
        result.update(passed=operation_ok and cleanup_ok and not result["errors"], finished_at=now(),
                      lifecycle=lifecycle, operation_verified=operation_ok,
                      cleanup_verified=cleanup_ok, benchmark_claim=False,
                      limits=["Original client API results and source-defined schema projection, not raw wire metadata/IDs.",
                              "Client Close does not establish container termination; separate exactID events/inspect are required.",
                              "Original supervisor retry policy is unchanged. Phase-aware raw log/event observations do not prove absence of all DEBUG-only reattachments.",
                              "No full dependency behavior audit, all failure-path cleanup, OS descendant reap or graceful-exit guarantee."])
        save(root / "result.json", result)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    raise SystemExit(execute(options.output))
