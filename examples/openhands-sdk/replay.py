"""Test the published OpenHands SDK MCP tool bridge without calling a model."""
from pathlib import Path
from contextlib import contextmanager
import argparse
import hashlib
import importlib.metadata
import inspect
import json
import logging
import os
import subprocess
import sys
import time


class ReplayError(RuntimeError):
    pass


def require(ok, message):
    if not ok:
        raise ReplayError(message)


def verify_reference(actual, canonical, expected, negative):
    require(actual == canonical, "Native reference mismatch")
    require(actual == expected, "Intentional reference mismatch" if negative
            else "Native reference mismatch")


def valid_lifecycles(cycles, expected_cycles, total_children, forced_cleanup=False):
    return (not forced_cleanup and total_children == expected_cycles and len(cycles) == expected_cycles
            and all(len(cycle) == 1 and cycle[0]["exit"] == 0
                    and cycle[0]["reaped"] for cycle in cycles))


def reap_owned_children(children, grace_seconds=10):
    deadline = time.monotonic() + grace_seconds
    while any(child.poll() is None for child in children) and time.monotonic() < deadline:
        time.sleep(0.05)
    forced = []
    errors = []
    for child in children:
        if child.poll() is not None:
            continue
        forced.append(child.pid)
        try:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
        except Exception as error:
            errors.append(type(error).__name__)
    return {"forced_pids": forced, "error_types": errors}


@contextmanager
def observe_cycle(children, cycles, checks, grace_seconds=10):
    start = len(children)
    try:
        yield
    finally:
        group = list(children[start:])
        cycles.append(group)
        deadline = time.monotonic() + grace_seconds
        while len(group) == 1 and group[0].poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        exit_codes = [child.poll() for child in group]
        verified = len(group) == 1 and exit_codes == [0]
        checks.append({"observed_children": len(group), "exit_codes": exit_codes,
                       "verified_after_sdk_close": verified,
                       "verified_before_next_cycle": verified})
        require(verified, "Owned native child lifecycle verification failed")


def main():
    parser = argparse.ArgumentParser(prog="replay.py", description=__doc__)
    parser.add_argument("--server", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path,
                        help="New owned evidence directory; must not already exist")
    parser.add_argument("--negative", action="store_true",
                        help="Use one deliberately wrong reference and exit 1")
    args = parser.parse_args()
    native = args.server.resolve()
    output = args.output.resolve()
    require(native.is_file(), "Native executable not found")
    require(native.stat().st_size == 49152 and hashlib.sha256(native.read_bytes()).hexdigest()
            == "444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1",
            "Expected the official h0-mcp v0.1.1 Windows x64 executable")
    require(importlib.metadata.version("openhands-sdk") == "1.66.0",
            "Expected openhands-sdk 1.66.0")
    require(not output.exists(), "Choose a new output directory")
    output.mkdir(parents=True)
    for key in ["TEMP", "TMP", "TMPDIR", "APPDATA", "LOCALAPPDATA", "USERPROFILE",
                "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME",
                "FASTMCP_HOME", "HF_HOME", "LOG_DIR"]:
        directory = output / "runtime" / key.lower()
        directory.mkdir(parents=True)
        os.environ[key] = str(directory)
    os.environ.update(OPENHANDS_SUPPRESS_BANNER="1", LOG_LEVEL="CRITICAL",
                      LOG_TO_FILE="false", LITELLM_LOCAL_MODEL_COST_MAP="True",
                      OTEL_SDK_DISABLED="true", DO_NOT_TRACK="1")
    logging.disable(logging.CRITICAL)
    blocked = []

    def audit(event, values):
        if event == "socket.connect":
            address = values[1]
            if isinstance(address, tuple) and address[0] not in ["127.0.0.1", "::1"]:
                blocked.append(True)
                raise ReplayError("Outbound network is disabled during the replay")

    sys.addaudithook(audit)
    children = []
    cycle_children = []
    cycle_checks = []
    expected_cycles = 1 if args.negative else 3
    original_popen = subprocess.Popen

    class TrackingPopen(original_popen):
        def __init__(self, command, *positional, **kwargs):
            super().__init__(command, *positional, **kwargs)
            if isinstance(command, (list, tuple)) and str(command[0]).lower() == str(native).lower():
                children.append(self)

    # Observe owned child PIDs only; actual SDK/FastMCP transport is unchanged.
    subprocess.Popen = TrackingPopen
    from openhands.sdk.mcp.config import MCPServer
    from openhands.sdk.mcp.utils import create_mcp_tools
    from openhands.sdk.mcp.tool import MCPToolDefinition, MCPToolExecutor

    vectors = [
        ("", "", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
        ("abc", "YWJj", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
        ("H0!", "SDAh", "d8b2e063ef206beffda80ece2b352ec5b4df306920a318d90c8c7e6ef106432c"),
    ]
    proof = {"sdk_version": "1.66.0", "platform": sys.platform,
             "python_version": sys.version.split()[0],
             "native_release": "v0.1.1", "native_bytes": native.stat().st_size,
             "native_sha256": hashlib.sha256(native.read_bytes()).hexdigest(),
             "negative": args.negative, "model_driven": False, "model_calls": 0,
             "client_layer": "OpenHands create_mcp_tools, MCPToolDefinition and MCPToolExecutor",
             "discoveries": [], "calls": [], "sdk_modules": {}}
    for target in [create_mcp_tools, MCPToolDefinition, MCPToolExecutor]:
        file = Path(inspect.getfile(target))
        proof["sdk_modules"][target.__module__] = hashlib.sha256(file.read_bytes()).hexdigest()
    failure = None
    completed = False
    interrupted = False
    try:
        for cycle in range(expected_cycles):
            with observe_cycle(children, cycle_children, cycle_checks), create_mcp_tools({"native": MCPServer(command=str(native), args=[],
                                  transport="stdio", cwd=str(output))}, timeout=20) as client:
                tools = {tool.name: tool for tool in client.tools}
                require(set(tools) == {"h0_base64", "h0_sha256", "h0_merkle_root", "h0_cabi_layout"},
                        "Unexpected discovered tool inventory")
                require(all(isinstance(tool, MCPToolDefinition) and
                            isinstance(tool.executor, MCPToolExecutor) for tool in tools.values()),
                        "Expected the real OpenHands tool and executor types")
                proof["discoveries"].append({"cycle": cycle, "tools": sorted(tools),
                    "schemas": {name: tool.to_openai_tool() for name, tool in tools.items()}})
                for value, b64, digest in vectors[:1] if args.negative else vectors:
                    for name, canonical in [("h0_base64", b64), ("h0_sha256", digest)]:
                        expected = "INTENTIONAL_WRONG_REFERENCE" if args.negative else canonical
                        action = tools[name].action_from_arguments({"input": value})
                        observation = tools[name](action)
                        require(not observation.is_error, "SDK returned a tool error")
                        texts = [block.text for block in observation.content if hasattr(block, "text")]
                        require(len(texts) == 2 and texts[0] == "[Tool '" + name + "' executed.]",
                                "Unexpected SDK observation shape")
                        actual = texts[1]
                        proof["calls"].append({"cycle": cycle, "name": name, "input": value,
                            "actual": actual, "expected": expected, "matched": actual == expected,
                            "canonical_expected": canonical, "canonical_matched": actual == canonical,
                            "observation": observation.model_dump(mode="json")})
                        verify_reference(actual, canonical, expected, args.negative)
        completed = True
    except KeyboardInterrupt:
        interrupted = True
        failure = ReplayError("Replay interrupted")
        proof["error"] = {"type": "KeyboardInterrupt", "message": str(failure)}
    except Exception as error:
        failure = error
        proof["error"] = {"type": type(error).__name__,
                          "message": str(error) if isinstance(error, ReplayError) else "SDK execution failed"}
    finally:
        owned_cleanup = reap_owned_children(children, grace_seconds=0 if failure else 10)
        def child_record(child):
            exit_code = child.poll()
            return {"pid": child.pid, "exit": exit_code, "reaped": exit_code is not None}

        records = [child_record(child) for child in children]
        cycles = [[child_record(child) for child in group] for group in cycle_children]
        boundaries_verified = (len(cycle_checks) == expected_cycles and
                               all(check["verified_before_next_cycle"] for check in cycle_checks))
        started_cycles_verified = (len(cycle_checks) == len(cycles) and
                                   all(check["verified_before_next_cycle"] for check in cycle_checks) and
                                   valid_lifecycles(cycles, len(cycles), len(records),
                                                    bool(owned_cleanup["forced_pids"])))
        lifecycle_verified = (boundaries_verified and
                              valid_lifecycles(cycles, expected_cycles, len(records),
                                               bool(owned_cleanup["forced_pids"])))
        proof["cleanup"] = {"children": records, "cycles": cycles,
                            "cycle_counts": [len(group) for group in cycles],
                            "expected_cycles": expected_cycles,
                            "boundary_checks": cycle_checks,
                            "boundary_checks_verified": boundaries_verified,
                            "started_cycles_verified": started_cycles_verified,
                            "all_observed_children_reaped": bool(records) and
                            all(child["reaped"] for child in records),
                            "all_observed_children_exit_zero": bool(records) and
                            all(child["exit"] == 0 for child in records),
                            "forced_cleanup_pids": owned_cleanup["forced_pids"],
                            "cleanup_error_types": owned_cleanup["error_types"],
                            "lifecycle_verified": lifecycle_verified}
        if not started_cycles_verified:
            failure = ReplayError("Owned native child lifecycle verification failed")
            proof["error"] = {"type": "ReplayError", "message": str(failure)}
        proof["blocked_outbound_connect_count"] = len(blocked)
        proof["completed"] = completed
        proof["passed"] = completed and failure is None and proof["cleanup"]["lifecycle_verified"]
        (output / "proof.json").write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
        subprocess.Popen = original_popen
    if interrupted:
        raise KeyboardInterrupt
    if failure:
        raise ReplayError(proof["error"]["message"])
    require(proof["cleanup"]["lifecycle_verified"], "Owned native child lifecycle verification failed")
    print("PASS: 4 tools discovered; 18 references; 3 stdio lifecycles; all owned children reaped")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("FAIL: Replay interrupted", file=sys.stderr)
        sys.exit(130)
    except Exception as error:
        # Keep diagnostic output free of machine-local paths and traceback paths.
        print("FAIL: " + (str(error) if isinstance(error, ReplayError) else type(error).__name__),
              file=sys.stderr)
        sys.exit(1)
