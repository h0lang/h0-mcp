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
import signal
import subprocess
import sys
import time
import tempfile


class ReplayError(RuntimeError):
    pass


def require(ok, message):
    if not ok:
        raise ReplayError(message)


def check_cancelled(observer):
    if observer["pending"] and not observer["creating"] and not observer["finalizing"]:
        raise KeyboardInterrupt


@contextmanager
def native_observer(native, children):
    import signal

    original_popen = subprocess.Popen
    windows_utils = None
    original_windows_popen = None
    if os.name == "nt":
        from asyncio import windows_utils
        original_windows_popen = windows_utils.Popen
    original_sigint = signal.getsignal(signal.SIGINT)
    state = {"creating": 0, "active": False, "finalizing": False, "pending": False,
             "sealed": False, "terminal_shutdown": False, "deferred_sigint_count": 0}

    def on_sigint(signum, frame):
        if state["sealed"]:
            return
        state["pending"] = True
        state["deferred_sigint_count"] += 1
        if not (state["creating"] or state["active"] or state["finalizing"]):
            raise KeyboardInterrupt

    def tracking_class(base):
        class TrackingPopen(base):
            def __init__(self, args, *positional, **kwargs):
                owned = (isinstance(args, (list, tuple)) and bool(args)
                         and str(args[0]).lower() == str(native).lower())
                if owned:
                    state["creating"] += 1
                try:
                    super().__init__(args, *positional, **kwargs)
                finally:
                    if owned:
                        if getattr(self, "_child_created", False):
                            children.append(self)
                        state["creating"] -= 1

        return TrackingPopen

    try:
        signal.signal(signal.SIGINT, on_sigint)
        subprocess.Popen = tracking_class(original_popen)
        if windows_utils is not None:
            windows_utils.Popen = tracking_class(original_windows_popen)
        yield state
    finally:
        if windows_utils is not None:
            windows_utils.Popen = original_windows_popen
        subprocess.Popen = original_popen
        signal.signal(signal.SIGINT, signal.SIG_IGN if state["sealed"] and state["terminal_shutdown"] else original_sigint)


@contextmanager
def staged_executable(output, verified_bytes, verified_digest):
    require(os.name == "nt", "This replay requires Windows")
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel.CreateFileW
    create_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                           wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create_file.restype = wintypes.HANDLE
    close_handle = kernel.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    close_handle.restype = wintypes.BOOL
    invalid = ctypes.c_void_p(-1).value
    # FILE_LIST_DIRECTORY participates in share enforcement; deny directory deletion/rename.
    directory_handle = create_file(str(output), 1, 1 | 2, None, 3, 0x02000000, None)
    require(directory_handle not in (None, invalid), "Could not lock owned output directory")
    try:
        staged = output / "h0-mcp-verified.exe"
        with staged.open("xb") as destination:
            destination.write(verified_bytes)
        # GENERIC_READ, FILE_SHARE_READ only: deny writes, deletion and replacement.
        handle = create_file(str(staged), 0x80000000, 1, None, 3, 0x80, None)
        require(handle not in (None, invalid), "Could not lock verified executable")
        try:
            descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            close_handle(handle)
            raise
        try:
            locked = os.fdopen(descriptor, "rb")
        except BaseException:
            os.close(descriptor)
            raise
        with locked:
            staged_bytes = locked.read()
            require(len(staged_bytes) == len(verified_bytes) and
                    hashlib.sha256(staged_bytes).hexdigest() == verified_digest,
                    "Locked executable differs from verified snapshot")
            yield staged
    finally:
        close_handle(directory_handle)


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
    preserve_base_exception = False
    try:
        yield
    except BaseException as error:
        preserve_base_exception = not isinstance(error, Exception)
        raise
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
        if not preserve_base_exception:
            require(verified, "Owned native child lifecycle verification failed")


def validate_tool_inventory(discovered, definition_type, executor_type):
    discovered = list(discovered)
    expected = {"h0_base64", "h0_sha256", "h0_merkle_root", "h0_cabi_layout"}
    require(len(discovered) == len(expected), "Unexpected discovered tool count")
    require(all(isinstance(tool, definition_type) and
                isinstance(tool.executor, executor_type) for tool in discovered),
            "Expected the real OpenHands tool and executor types")
    names = [tool.name for tool in discovered]
    require(len(set(names)) == len(names), "Duplicate discovered tool name")
    require(set(names) == expected, "Unexpected discovered tool inventory")
    return dict(zip(names, discovered))


def commit_cancellation_decision(observer, terminal_shutdown):
    # This is the cancellation cutoff for both the proof and return path.
    # Later signals are ignored until the observer restores the caller's handler.
    if terminal_shutdown:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    observer["terminal_shutdown"] = terminal_shutdown
    observer["sealed"] = True
    return observer["pending"]


def publish_proof(output, proof, observer, terminal_shutdown):
    try:
        return _publish_proof(output, proof, observer, terminal_shutdown)
    except Exception:
        if observer["pending"]:
            raise KeyboardInterrupt
        raise


def _publish_proof(output, proof, observer, terminal_shutdown):
    provisional = dict(proof, passed=False, completed=False, finalization_complete=False)
    with (output / "proof.json").open("xb") as evidence:
        evidence.write((json.dumps(provisional, indent=2) + "\n").encode("utf-8"))
        evidence.flush()
        os.fsync(evidence.fileno())
    interrupted = commit_cancellation_decision(observer, terminal_shutdown)
    if interrupted:
        proof["completed"] = False
        proof["passed"] = False
        proof["error"] = {"type": "KeyboardInterrupt", "message": "Replay interrupted"}
    try:
        proof["deferred_sigint_count_before_write"] = observer["deferred_sigint_count"]
        proof["terminal_shutdown_sigint_sealed"] = observer["sealed"] and terminal_shutdown
        proof["cancellation_decision_committed"] = observer["sealed"]
        proof["finalization_complete"] = True
        data = (json.dumps(proof, indent=2) + "\n").encode("utf-8")
        pending = output / "proof.pending.json"
        with pending.open("xb") as evidence:
            remaining = memoryview(data)
            while remaining:
                count = os.write(evidence.fileno(), remaining)
                require(count > 0, "Proof publication failed")
                remaining = remaining[count:]
            os.fsync(evidence.fileno())
        # The canonical path remains a failure until the full candidate is synced.
        os.replace(pending, output / "proof.json")
    except Exception:
        if interrupted:
            raise KeyboardInterrupt
        raise
    return interrupted


def main(terminal_shutdown=False):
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
    verified_bytes = native.read_bytes()
    verified_digest = hashlib.sha256(verified_bytes).hexdigest()
    require(len(verified_bytes) == 49152 and verified_digest
            == "444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1",
            "Expected the official h0-mcp v0.1.1 Windows x64 executable")
    require(importlib.metadata.version("openhands-sdk") == "1.66.0",
            "Expected openhands-sdk 1.66.0")
    require(not output.exists(), "Choose a new output directory")
    output.mkdir(parents=True)
    with staged_executable(output, verified_bytes, verified_digest) as staged:
        return run_replay(args, output, staged, verified_digest, len(verified_bytes), terminal_shutdown)


@contextmanager
def replay_runtime(output):
    keys = ('TEMP', 'TMP', 'TMPDIR', 'APPDATA', 'LOCALAPPDATA', 'USERPROFILE', 'XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME', 'FASTMCP_HOME', 'HF_HOME', 'LOG_DIR', 'OPENHANDS_SUPPRESS_BANNER', 'LOG_LEVEL', 'LOG_TO_FILE', 'LITELLM_LOCAL_MODEL_COST_MAP', 'OTEL_SDK_DISABLED', 'DO_NOT_TRACK')
    previous_environment = {key: os.environ.get(key) for key in keys}
    previous_logging_disable = logging.root.manager.disable
    previous_tempdir = tempfile.tempdir
    audit_state = {"active": True}
    try:
        for key in ["TEMP", "TMP", "TMPDIR", "APPDATA", "LOCALAPPDATA", "USERPROFILE",
                    "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME",
                    "FASTMCP_HOME", "HF_HOME", "LOG_DIR"]:
            directory = output / "runtime" / key.lower()
            directory.mkdir(parents=True)
            os.environ[key] = str(directory)
        tempfile.tempdir = str(output / "runtime" / "temp")
        os.environ.update(OPENHANDS_SUPPRESS_BANNER="1", LOG_LEVEL="CRITICAL",
                          LOG_TO_FILE="false", LITELLM_LOCAL_MODEL_COST_MAP="True",
                          OTEL_SDK_DISABLED="true", DO_NOT_TRACK="1")
        logging.disable(logging.CRITICAL)
        blocked = []

        def audit(event, values):
            if not audit_state["active"]:
                return
            if event == "socket.connect":
                address = values[1]
                if isinstance(address, tuple) and address[0] not in ["127.0.0.1", "::1"]:
                    blocked.append(True)
                    raise ReplayError("Non-loopback socket.connect audit event rejected")

        sys.addaudithook(audit)
        yield blocked
    finally:
        audit_state["active"] = False
        tempfile.tempdir = previous_tempdir
        for key, previous in previous_environment.items():
            if previous is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = previous
        logging.disable(previous_logging_disable)


def run_replay(args, output, native, verified_digest, verified_size, terminal_shutdown):
    children = []
    observer = None
    try:
        with native_observer(native, children) as observer:
            observer["active"] = True
            with replay_runtime(output) as blocked:
                proof, failure, interrupted = _run_replay(
                    args, output, native, verified_digest, verified_size,
                    blocked, children, observer)
            if not interrupted and not observer["pending"] and failure is None:
                try:
                    write_progress("Checks complete; publishing proof.json")
                except Exception as output_error:
                    failure = ReplayError("Progress output failed")
                    proof["passed"] = False
                    proof["completed"] = False
                    proof["error"] = {"type": "ReplayError", "message": str(failure)}
                    proof["progress_output_error_type"] = type(output_error).__name__
            interrupted = publish_proof(output, proof, observer, terminal_shutdown) or interrupted
            if interrupted:
                raise KeyboardInterrupt
            if failure:
                raise ReplayError(proof["error"]["message"])
            require(proof["cleanup"]["lifecycle_verified"], "Owned native child lifecycle verification failed")
            return 0
    except Exception:
        if observer is not None and observer["pending"]:
            raise KeyboardInterrupt
        raise


def _run_replay(args, output, native, verified_digest, verified_size, blocked, children, observer):
    cycle_children = []
    cycle_checks = []
    expected_cycles = 1 if args.negative else 3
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
             "native_release": "v0.1.1", "native_bytes": verified_size,
             "native_sha256": verified_digest,
             "native_staged_and_locked": True,
             "negative": args.negative, "model_driven": False, "model_calls": 0,
             "client_layer": "OpenHands create_mcp_tools, MCPToolDefinition and MCPToolExecutor",
             "discoveries": [], "calls": [], "sdk_modules": {}}
    for target in [create_mcp_tools, MCPToolDefinition, MCPToolExecutor]:
        file = Path(inspect.getfile(target))
        proof["sdk_modules"][target.__module__] = hashlib.sha256(file.read_bytes()).hexdigest()
    failure = None
    completed = False
    interrupted = False
    observer["active"] = True
    try:
        for cycle in range(expected_cycles):
            check_cancelled(observer)
            with observe_cycle(children, cycle_children, cycle_checks), create_mcp_tools({"native": MCPServer(command=str(native), args=[],
                                  transport="stdio", cwd=str(output))}, timeout=20) as client:
                check_cancelled(observer)
                tools = validate_tool_inventory(client.tools, MCPToolDefinition,
                                                MCPToolExecutor)
                proof["discoveries"].append({"cycle": cycle, "tools": sorted(tools),
                    "schemas": {name: tool.to_openai_tool() for name, tool in tools.items()}})
                for value, b64, digest in vectors[:1] if args.negative else vectors:
                    for name, canonical in [("h0_base64", b64), ("h0_sha256", digest)]:
                        expected = "INTENTIONAL_WRONG_REFERENCE" if args.negative else canonical
                        check_cancelled(observer)
                        action = tools[name].action_from_arguments({"input": value})
                        observation = tools[name](action)
                        check_cancelled(observer)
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
            check_cancelled(observer)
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
        observer["finalizing"] = True
        while observer["creating"]:
            time.sleep(0.01)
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
        proof["blocked_socket_connect_audit_count"] = len(blocked)
        proof["connection_audit_scope"] = "socket.connect events only; not complete network isolation"
        proof["completed"] = completed
        proof["passed"] = completed and failure is None and proof["cleanup"]["lifecycle_verified"]
    return proof, failure, interrupted


def write_progress(message):
    remaining = memoryview((message + "\n").encode("utf-8"))
    while remaining:
        count = os.write(sys.stdout.fileno(), remaining)
        require(count > 0, "Progress output failed")
        remaining = remaining[count:]


def write_diagnostic(message):
    try:
        remaining = memoryview((message + "\n").encode("utf-8", "backslashreplace"))
        while remaining:
            count = os.write(sys.stderr.fileno(), remaining)
            if count <= 0:
                return False
            remaining = remaining[count:]
        return True
    except Exception:
        return False


def cli():
    try:
        return main(terminal_shutdown=True)
    except KeyboardInterrupt:
        write_diagnostic("FAIL: Replay interrupted")
        return 130
    except Exception as error:
        # Keep diagnostic output free of machine-local paths and traceback paths.
        write_diagnostic("FAIL: " + (str(error) if isinstance(error, ReplayError)
                                    else type(error).__name__))
        return 1


if __name__ == "__main__":
    sys.exit(cli())
