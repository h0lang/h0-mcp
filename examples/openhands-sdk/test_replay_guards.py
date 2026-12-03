"""Standard-library guard regressions; no OpenHands SDK or native process runs."""
import importlib.util
import json
import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


source = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else Path(__file__).with_name("replay.py")
spec = importlib.util.spec_from_file_location("replay_under_test", source)
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)
NAMES = ["h0_base64", "h0_sha256", "h0_merkle_root", "h0_cabi_layout"]


class UnitExecutor:
    pass


class UnitDefinition:
    def __init__(self, name):
        self.name = name
        self.executor = UnitExecutor()


class InventoryTests(unittest.TestCase):
    def validate(self, names):
        return replay.validate_tool_inventory(
            [UnitDefinition(name) for name in names], UnitDefinition, UnitExecutor)

    def test_exact_inventory(self):
        self.assertEqual(set(self.validate(NAMES)), set(NAMES))

    def test_reordered_generator(self):
        result = replay.validate_tool_inventory(
            (UnitDefinition(name) for name in reversed(NAMES)), UnitDefinition, UnitExecutor)
        self.assertEqual(list(result), list(reversed(NAMES)))

    def test_extra_duplicate_each_name(self):
        for name in NAMES:
            with self.subTest(name=name), self.assertRaises(replay.ReplayError):
                self.validate(NAMES + [name])

    def test_same_length_duplicate(self):
        with self.assertRaisesRegex(replay.ReplayError, "Duplicate"):
            self.validate([NAMES[0], NAMES[0], NAMES[2], NAMES[3]])

    def test_missing_and_unexpected_names(self):
        for names in [[], NAMES[:-1], NAMES[:-1] + ["other"]]:
            with self.subTest(names=names), self.assertRaises(replay.ReplayError):
                self.validate(names)

    def test_wrong_definition(self):
        with self.assertRaises(replay.ReplayError):
            replay.validate_tool_inventory([object()] * 4, UnitDefinition, UnitExecutor)

    def test_wrong_executor(self):
        values = [UnitDefinition(name) for name in NAMES]
        values[-1].executor = object()
        with self.assertRaises(replay.ReplayError):
            replay.validate_tool_inventory(values, UnitDefinition, UnitExecutor)

    def test_old_dictionary_would_accept_extra_definition(self):
        values = [UnitDefinition(name) for name in NAMES + [NAMES[0]]]
        self.assertEqual(set({tool.name: tool for tool in values}), set(NAMES))
        with self.assertRaises(replay.ReplayError):
            replay.validate_tool_inventory(values, UnitDefinition, UnitExecutor)


class CancellationTests(unittest.TestCase):
    def setUp(self):
        self.original_handler = signal.getsignal(signal.SIGINT)
        self.original_popen = subprocess.Popen

    def tearDown(self):
        signal.signal(signal.SIGINT, self.original_handler)
        self.assertIs(subprocess.Popen, self.original_popen)

    def test_callable_commit_ignores_late_callback_then_restores_handler(self):
        with replay.native_observer(Path("unused.exe"), []) as state:
            state["active"] = True
            state["finalizing"] = True
            callback = signal.getsignal(signal.SIGINT)
            self.assertFalse(replay.commit_cancellation_decision(state, False))
            callback(signal.SIGINT, None)
            self.assertFalse(state["pending"])
            self.assertEqual(state["deferred_sigint_count"], 0)
        self.assertEqual(signal.getsignal(signal.SIGINT), self.original_handler)

    def test_cancellation_before_commit_is_retained(self):
        with replay.native_observer(Path("unused.exe"), []) as state:
            state["active"] = True
            callback = signal.getsignal(signal.SIGINT)
            callback(signal.SIGINT, None)
            self.assertTrue(replay.commit_cancellation_decision(state, False))
            callback(signal.SIGINT, None)
            self.assertTrue(state["pending"])
            self.assertEqual(state["deferred_sigint_count"], 1)
        self.assertEqual(signal.getsignal(signal.SIGINT), self.original_handler)

    def test_cli_commit_keeps_terminal_ignore(self):
        with replay.native_observer(Path("unused.exe"), []) as state:
            state["active"] = True
            self.assertFalse(replay.commit_cancellation_decision(state, True))
            self.assertEqual(signal.getsignal(signal.SIGINT), signal.SIG_IGN)
        self.assertEqual(signal.getsignal(signal.SIGINT), signal.SIG_IGN)

    def test_uncommitted_observer_restores_handler(self):
        with replay.native_observer(Path("unused.exe"), []):
            pass
        self.assertEqual(signal.getsignal(signal.SIGINT), self.original_handler)

    def check_publication_callback(self, before_commit):
        with tempfile.TemporaryDirectory(prefix="openhands-unit-", dir=os.environ["TEMP"]) as folder:
            output = Path(folder)
            proof = {"passed": True, "completed": True}
            original_dumps = json.dumps
            injected = []
            with replay.native_observer(Path("unused.exe"), []) as state:
                state["active"] = True
                state["finalizing"] = True
                callback = signal.getsignal(signal.SIGINT)

                def during_serialization(value, *args, **kwargs):
                    is_final = value.get("finalization_complete", False)
                    if not injected and is_final != before_commit:
                        injected.append(True)
                        callback(signal.SIGINT, None)
                    return original_dumps(value, *args, **kwargs)

                with patch.object(replay.json, "dumps", during_serialization):
                    cancelled = replay.publish_proof(output, proof, state, False)
                actual = json.loads((output / "proof.json").read_text(encoding="utf-8"))
                self.assertEqual(injected, [True])
                self.assertEqual(cancelled, before_commit)
                self.assertEqual(actual["passed"], not before_commit)
                self.assertEqual(actual["completed"], not before_commit)
                self.assertTrue(actual["cancellation_decision_committed"])
                if before_commit:
                    self.assertEqual(actual["error"]["type"], "KeyboardInterrupt")
                else:
                    self.assertNotIn("error", actual)
            self.assertEqual(signal.getsignal(signal.SIGINT), self.original_handler)

    def test_cancel_before_publication_commit_writes_failure(self):
        self.check_publication_callback(True)

    def test_callback_during_final_serialization_keeps_committed_outcome(self):
        self.check_publication_callback(False)


class RuntimeStateTests(unittest.TestCase):
    def test_pending_callback_during_observer_teardown_preserves_cancellation(self):
        original_handler = signal.getsignal(signal.SIGINT)
        original_signal = signal.signal
        original_environment = dict(os.environ)
        original_logging = logging.root.manager.disable
        original_popen = subprocess.Popen
        for phase in ["initialization", "provisional_sync"]:
            injected = []

            def during_handler_restore(signum, handler):
                if signum == signal.SIGINT and handler is original_handler and not injected:
                    injected.append(True)
                    signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
                return original_signal(signum, handler)

            def synthetic_execution(*args):
                if phase == "initialization":
                    raise RuntimeError("unit-only initialization failure")
                args[-1]["finalizing"] = True
                return {"passed": True, "completed": True,
                        "cleanup": {"lifecycle_verified": True}}, None, False

            with self.subTest(phase=phase), tempfile.TemporaryDirectory(
                    prefix="openhands-unit-", dir=os.environ["TEMP"]) as folder:
                with patch.object(replay, "_run_replay", synthetic_execution), \
                     patch.object(replay, "write_progress", return_value=None), \
                     patch.object(replay.os, "fsync", side_effect=OSError("unit-only sync failure")), \
                     patch.object(replay.signal, "signal", during_handler_restore):
                    with self.assertRaises(KeyboardInterrupt):
                        replay.run_replay(None, Path(folder), Path("unused.exe"), "unit", 0, False)
                self.assertEqual(injected, [True])
                self.assertEqual(signal.getsignal(signal.SIGINT), original_handler)
                self.assertEqual(dict(os.environ), original_environment)
                self.assertEqual(logging.root.manager.disable, original_logging)
                self.assertIs(subprocess.Popen, original_popen)
                if phase == "provisional_sync":
                    proof = json.loads((Path(folder) / "proof.json").read_text())
                    self.assertFalse(proof["passed"])

    def check_tempfile_cache(self, initialized):
        previous_cache = tempfile.tempdir
        try:
            with tempfile.TemporaryDirectory(prefix="openhands-unit-", dir=os.environ["TEMP"]) as folder:
                original = str(Path(folder).parent) if initialized else None
                tempfile.tempdir = original
                with replay.replay_runtime(Path(folder)):
                    self.assertEqual(tempfile.gettempdir(), str(Path(folder) / "runtime" / "temp"))
                self.assertEqual(tempfile.tempdir, original)
                self.assertEqual(Path(tempfile.gettempdir()).resolve(), Path(os.environ["TEMP"]).resolve())
        finally:
            tempfile.tempdir = previous_cache

    def test_existing_tempfile_cache_is_scoped_and_restored(self):
        self.check_tempfile_cache(True)

    def test_uninitialized_tempfile_cache_is_scoped_and_restored(self):
        self.check_tempfile_cache(False)

    def check_stdout_failure(self, cancelled):
        original_environment = dict(os.environ)
        original_logging = logging.root.manager.disable
        original_handler = signal.getsignal(signal.SIGINT)
        failure = BrokenPipeError("unit-only stdout failure")

        def unit_only_execution(*args):
            args[-1]["finalizing"] = True
            return {"passed": True, "completed": True,
                    "cleanup": {"lifecycle_verified": True}}, None, False

        def failed_print(*args, **kwargs):
            if cancelled:
                signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
            raise failure

        with tempfile.TemporaryDirectory(prefix="openhands-unit-", dir=os.environ["TEMP"]) as folder:
            with patch.object(replay, "_run_replay", unit_only_execution), \
                 patch.object(replay, "write_progress", failed_print):
                with self.assertRaises(KeyboardInterrupt if cancelled else replay.ReplayError) as caught:
                    replay.run_replay(None, Path(folder), Path("unused.exe"), "unit", 0, False)
            if not cancelled:
                self.assertEqual(str(caught.exception), "Progress output failed")
            proof = json.loads((Path(folder) / "proof.json").read_text(encoding="utf-8"))
            self.assertFalse(proof["passed"])
            self.assertFalse(proof["completed"])
            self.assertEqual(proof["error"]["type"], "KeyboardInterrupt" if cancelled else "ReplayError")
            self.assertEqual(dict(os.environ), original_environment)
            self.assertEqual(logging.root.manager.disable, original_logging)
            self.assertEqual(signal.getsignal(signal.SIGINT), original_handler)

    def test_stdout_failure_precedes_successful_proof_publication(self):
        self.check_stdout_failure(False)

    def test_stdout_failure_with_cancel_preserves_keyboard_interrupt(self):
        self.check_stdout_failure(True)

    def check_initialization_failure(self, cancelled):
        original_environment = dict(os.environ)
        original_logging = logging.root.manager.disable
        original_handler = signal.getsignal(signal.SIGINT)
        failure = RuntimeError("unit-only initialization failure")

        def failed_initialization(*args):
            if cancelled:
                signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
            raise failure

        with tempfile.TemporaryDirectory(prefix="openhands-unit-", dir=os.environ["TEMP"]) as folder:
            with patch.object(replay, "_run_replay", failed_initialization):
                with self.assertRaises(KeyboardInterrupt if cancelled else RuntimeError) as caught:
                    replay.run_replay(None, Path(folder), Path("unused.exe"), "unit", 0, False)
            if not cancelled:
                self.assertIs(caught.exception, failure)
            self.assertEqual(dict(os.environ), original_environment)
            self.assertEqual(logging.root.manager.disable, original_logging)
            self.assertEqual(signal.getsignal(signal.SIGINT), original_handler)
            self.assertFalse((Path(folder) / "proof.json").exists())

    def test_initialization_error_without_cancellation_preserves_exception(self):
        self.check_initialization_failure(False)

    def test_initialization_error_after_cancellation_preserves_keyboard_interrupt(self):
        self.check_initialization_failure(True)

    def test_cancellation_during_runtime_teardown_restores_all_settings(self):
        original_environment = dict(os.environ)
        original_logging = logging.root.manager.disable
        original_handler = signal.getsignal(signal.SIGINT)
        original_setitem = type(os.environ).__setitem__
        injected = []

        def during_restore(environment, key, value):
            original_setitem(environment, key, value)
            if key == "TEMP" and value == original_environment["TEMP"] and not injected:
                injected.append(True)
                signal.getsignal(signal.SIGINT)(signal.SIGINT, None)

        def unit_only_execution(*args):
            observer = args[-1]
            observer["finalizing"] = True
            return {"passed": True, "completed": True,
                    "cleanup": {"lifecycle_verified": True}}, None, False

        try:
            with tempfile.TemporaryDirectory(prefix="openhands-unit-", dir=os.environ["TEMP"]) as folder:
                with patch.object(type(os.environ), "__setitem__", during_restore), \
                     patch.object(replay, "_run_replay", unit_only_execution):
                    with self.assertRaises(KeyboardInterrupt):
                        replay.run_replay(None, Path(folder), Path("unused.exe"), "unit", 0, False)
                proof = json.loads((Path(folder) / "proof.json").read_text(encoding="utf-8"))
                self.assertFalse(proof["passed"])
                self.assertEqual(proof["error"]["type"], "KeyboardInterrupt")
                self.assertEqual(injected, [True])
                self.assertEqual(dict(os.environ), original_environment)
                self.assertEqual(logging.root.manager.disable, original_logging)
                self.assertEqual(signal.getsignal(signal.SIGINT), original_handler)
        finally:
            os.environ.clear()
            os.environ.update(original_environment)
            logging.disable(original_logging)
            signal.signal(signal.SIGINT, original_handler)

    def check_restoration(self, fail):
        original_environment = dict(os.environ)
        original_logging = logging.root.manager.disable
        with tempfile.TemporaryDirectory(prefix="openhands-unit-", dir=os.environ["TEMP"]) as folder:
            try:
                try:
                    with replay.replay_runtime(Path(folder)) as blocked:
                        self.assertEqual(os.environ["LOG_TO_FILE"], "false")
                        self.assertEqual(logging.root.manager.disable, logging.CRITICAL)
                        self.assertTrue(Path(os.environ["TEMP"]).is_relative_to(Path(folder)))
                        # Raise the real CPython audit event, without a socket or connection.
                        with self.assertRaisesRegex(replay.ReplayError, "Non-loopback"):
                            sys.audit("socket.connect", None, ("203.0.113.1", 80))
                        self.assertEqual(len(blocked), 1)
                        if fail:
                            raise RuntimeError("unit-only injected failure")
                except RuntimeError as error:
                    if not fail or str(error) != "unit-only injected failure":
                        raise
                self.assertEqual(dict(os.environ), original_environment)
                self.assertEqual(logging.root.manager.disable, original_logging)
                # The installed hook is now inactive, so this emits no exception.
                sys.audit("socket.connect", None, ("203.0.113.1", 80))
                self.assertEqual(len(blocked), 1)
            finally:
                # Avoid retaining changed process settings if a regression fails a test.
                os.environ.clear()
                os.environ.update(original_environment)
                logging.disable(original_logging)

    def test_success_restores_environment_logging_and_deactivates_hook(self):
        self.check_restoration(False)

    def test_exception_restores_environment_logging_and_deactivates_hook(self):
        self.check_restoration(True)


class DiagnosticTests(unittest.TestCase):
    def test_real_closed_stdout_pipe_preserves_failure_and_cancellation_codes(self):
        child_source = r'''
import importlib.util, pathlib, signal, sys
spec = importlib.util.spec_from_file_location("unit_replay", sys.argv[1])
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)
output = pathlib.Path(sys.argv[2])
cancelled = sys.argv[3] == "yes"
def synthetic_execution(*args):
    args[-1]["finalizing"] = True
    return {"passed": True, "completed": True, "cleanup": {"lifecycle_verified": True}}, None, False
replay._run_replay = synthetic_execution
original_progress = replay.write_progress
def progress(message):
    if cancelled:
        signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
    return original_progress(message)
replay.write_progress = progress
def synthetic_main(**kwargs):
    return replay.run_replay(None, output, pathlib.Path("unused.exe"), "unit", 0, kwargs["terminal_shutdown"])
replay.main = synthetic_main
sys.stdin.readline()
sys.exit(replay.cli())
'''
        child_environment = {key: os.environ[key] for key in
                             ["SystemRoot", "WINDIR", "PATH", "TEMP", "TMP"] if key in os.environ}
        child_environment.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        for cancelled, expected in [(False, 1), (True, 130)]:
            with self.subTest(cancelled=cancelled), tempfile.TemporaryDirectory(
                    prefix="openhands-unit-", dir=os.environ["TEMP"]) as folder:
                command = [sys.executable] + (["-O"] if sys.flags.optimize else []) + [
                    "-B", "-c", child_source, str(source.resolve()), folder, "yes" if cancelled else "no"]
                child = subprocess.Popen(command, cwd=folder, env=child_environment,
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE)
                try:
                    child.stdout.close()
                    child.stdout = None
                    child.stdin.write(b"go\n")
                    child.stdin.close()
                    child.stdin = None
                    _, stderr = child.communicate(timeout=20)
                    self.assertEqual(child.returncode, expected, stderr)
                    proof = json.loads((Path(folder) / "proof.json").read_text(encoding="utf-8"))
                    self.assertFalse(proof["passed"])
                    self.assertFalse(proof["completed"])
                    self.assertEqual(proof["error"]["type"], "KeyboardInterrupt" if cancelled else "ReplayError")
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.communicate(timeout=5)

    def test_unavailable_stderr_does_not_change_cancellation_code(self):
        with patch.object(replay, "main", side_effect=KeyboardInterrupt), \
             patch.object(replay.os, "write", side_effect=BrokenPipeError("unit-only closed stderr")):
            self.assertEqual(replay.cli(), 130)

    def test_unavailable_stderr_does_not_change_failure_code(self):
        with patch.object(replay, "main", side_effect=RuntimeError("unit-only failure")), \
             patch.object(replay.os, "write", side_effect=OSError("unit-only unavailable stderr")):
            self.assertEqual(replay.cli(), 1)


@unittest.skipUnless(os.name == "nt", "Windows asyncio launch hook")
class WindowsObserverTests(unittest.TestCase):
    def test_preloaded_windows_path_restores_and_does_not_retain_old_state(self):
        from asyncio import windows_utils

        class UnitProcess:
            def __init__(self, args, *positional, **kwargs):
                self._child_created = True

        class UnitWindowsProcess(UnitProcess):
            pass

        first, second = [], []
        with patch.object(subprocess, "Popen", UnitProcess), \
             patch.object(windows_utils, "Popen", UnitWindowsProcess):
            with replay.native_observer(Path("unused.exe"), first):
                subprocess.Popen(["unused.exe"])
                windows_utils.Popen(["unused.exe"])
                subprocess.Popen(args=["unused.exe"])
                windows_utils.Popen(args=["unused.exe"])
                subprocess.Popen(args=["other.exe"])
                windows_utils.Popen(args=["other.exe"])
                self.assertEqual(len(first), 4)
            self.assertIs(subprocess.Popen, UnitProcess)
            self.assertIs(windows_utils.Popen, UnitWindowsProcess)
            windows_utils.Popen(["unused.exe"])
            self.assertEqual(len(first), 4)
            with replay.native_observer(Path("unused.exe"), second):
                windows_utils.Popen(["unused.exe"])
            self.assertEqual(len(first), 4)
            self.assertEqual(len(second), 1)
            self.assertIs(windows_utils.Popen, UnitWindowsProcess)


class PublicationFailureTests(unittest.TestCase):
    def check_failure(self, kind, cancelled=False):
        real_fsync = os.fsync
        sync_count = []

        def fail_candidate_sync(descriptor):
            sync_count.append(True)
            if len(sync_count) == 2:
                raise OSError("unit-only final fsync failure")
            return real_fsync(descriptor)

        with tempfile.TemporaryDirectory(prefix="openhands-unit-", dir=os.environ["TEMP"]) as folder:
            output = Path(folder)
            target, replacement = {
                "fsync": ("fsync", fail_candidate_sync),
                "initial_fsync": ("fsync", lambda *args: (_ for _ in ()).throw(OSError("unit-only initial fsync failure"))),
                "replace": ("replace", lambda *args: (_ for _ in ()).throw(OSError("unit-only replace failure"))),
                "write": ("write", lambda *args: 0),
            }[kind]
            with replay.native_observer(Path("unused.exe"), []) as state:
                state["active"] = True
                state["finalizing"] = True
                if cancelled:
                    signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
                with patch.object(replay.os, target, replacement):
                    expected_exception = KeyboardInterrupt if cancelled else (OSError, replay.ReplayError)
                    with self.assertRaises(expected_exception):
                        replay.publish_proof(output, {"passed": True, "completed": True}, state, False)
                actual = json.loads((output / "proof.json").read_text(encoding="utf-8"))
                self.assertFalse(actual["passed"])
                self.assertFalse(actual["completed"])
                self.assertFalse(actual["finalization_complete"])
                if kind == "fsync":
                    self.assertEqual(len(sync_count), 2)
                    pending = json.loads((output / "proof.pending.json").read_text(encoding="utf-8"))
                    self.assertEqual(pending["passed"], not cancelled)

    def test_failed_final_fsync_leaves_provisional_failure(self):
        self.check_failure("fsync")

    def test_failed_atomic_publication_leaves_provisional_failure(self):
        self.check_failure("replace")

    def test_zero_length_write_leaves_provisional_failure(self):
        self.check_failure("write")

    def test_cancel_then_sync_failure_preserves_keyboard_interrupt(self):
        self.check_failure("fsync", cancelled=True)

    def test_cancel_then_replace_failure_preserves_keyboard_interrupt(self):
        self.check_failure("replace", cancelled=True)

    def test_initial_sync_failure_without_cancel_is_ordinary_failure(self):
        self.check_failure("initial_fsync")

    def test_cancel_then_initial_sync_failure_preserves_keyboard_interrupt(self):
        self.check_failure("initial_fsync", cancelled=True)


if __name__ == "__main__":
    unittest.main()
