"""Test the published OpenHands SDK MCP tool bridge without calling a model."""
from pathlib import Path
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
            if isinstance(address, tuple) and address[0] not in ["127.0.0.1", "::1", "localhost"]:
                blocked.append(True)
                raise ReplayError("Outbound network is disabled during the replay")

    sys.addaudithook(audit)
    children = []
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
    try:
        for cycle in range(1 if args.negative else 3):
            with create_mcp_tools({"native": MCPServer(command=str(native), args=[],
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
    except Exception as error:
        failure = error
        proof["error"] = {"type": type(error).__name__,
                          "message": str(error) if isinstance(error, ReplayError) else "SDK execution failed"}
    finally:
        deadline = time.monotonic() + 10
        while any(child.poll() is None for child in children) and time.monotonic() < deadline:
            time.sleep(0.05)
        proof["cleanup"] = {"children": [{"pid": child.pid, "exit": child.poll(),
                               "reaped": child.poll() is not None} for child in children],
                            "all_observed_children_reaped": bool(children) and
                            all(child.poll() is not None for child in children)}
        proof["blocked_outbound_connect_count"] = len(blocked)
        proof["passed"] = failure is None and proof["cleanup"]["all_observed_children_reaped"]
        (output / "proof.json").write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
        subprocess.Popen = original_popen
    require(proof["cleanup"]["all_observed_children_reaped"], "Owned native child cleanup failed")
    if failure:
        raise ReplayError(proof["error"]["message"])
    print("PASS: 4 tools discovered; 18 references; 3 stdio lifecycles; all owned children reaped")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        # Keep diagnostic output free of machine-local paths and traceback paths.
        print("FAIL: " + (str(error) if isinstance(error, ReplayError) else type(error).__name__),
              file=sys.stderr)
        sys.exit(1)
