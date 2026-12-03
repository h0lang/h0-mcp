"""Real subprocess/pipe regression tests for the JSON-lines trace proxy.

Run: python -B test_trace_proxy.py [--proxy PATH] [--legacy-fixture-launcher]
The optional legacy launcher only substitutes a Python fixture command for the
native executable. It retains real Popen children and pipes, and lets an older
two-argument proxy participate without altering that preserved source file.
"""
import argparse
import hashlib
import json
import os
import queue
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

PARSER = argparse.ArgumentParser()
PARSER.add_argument('--proxy', type=Path, default=Path(__file__).with_name('trace-mcp.py'))
PARSER.add_argument('--legacy-fixture-launcher', action='store_true')
OPTIONS, UNITTEST_ARGS = PARSER.parse_known_args()
BOOTSTRAP = '''import runpy, subprocess, sys
proxy, trace, child = sys.argv[1:]
original = subprocess.Popen
def launch(command, *args, **kwargs):
    if command == ['h0-owned-test-fixture']:
        command = [sys.executable, '-u', '-c', child]
    return original(command, *args, **kwargs)
subprocess.Popen = launch
sys.argv = [proxy, 'h0-owned-test-fixture', trace]
runpy.run_path(proxy, run_name='__main__')
'''


class TraceProxyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='trace proxy ')
        self.root = Path(self.temporary.name)
        self.trace = self.root / 'trace.jsonl'
        self.proxy = None

    def tearDown(self):
        if self.proxy is not None and self.proxy.poll() is None:
            self.proxy.kill()
            self.proxy.communicate(timeout=3)
        for stream in (getattr(self.proxy, 'stdin', None),
                       getattr(self.proxy, 'stdout', None),
                       getattr(self.proxy, 'stderr', None)):
            if stream is not None:
                stream.close()
        self.temporary.cleanup()

    def start(self, body, trace=None):
        child = 'import sys\nfrom pathlib import Path\n' + body
        trace = self.trace if trace is None else trace
        if OPTIONS.legacy_fixture_launcher:
            command = [sys.executable, '-O', '-B', '-c', BOOTSTRAP,
                       str(OPTIONS.proxy), str(trace), child]
        else:
            command = [sys.executable, '-O', '-B', str(OPTIONS.proxy),
                       sys.executable, str(trace), '-u', '-c', child]
        self.proxy = subprocess.Popen(command, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def finish(self, payload=b'', expected=0):
        try:
            output, errors = self.proxy.communicate(payload, timeout=8)
        except subprocess.TimeoutExpired:
            self.proxy.kill()
            self.proxy.communicate(timeout=3)
            self.fail('Trace proxy hung instead of terminating within 8 seconds')
        if expected == 'failure':
            self.assertNotEqual(self.proxy.returncode, 0, errors.decode(errors='replace'))
        else:
            self.assertEqual(self.proxy.returncode, expected, errors.decode(errors='replace'))
        return output, errors

    def test_normal_echo_and_EOF_closes_child_stdin(self):
        self.start('for line in sys.stdin.buffer:\n sys.stdout.buffer.write(line); sys.stdout.buffer.flush()\n')
        payload=b'{"id":1,"value":"hello"}\n'
        output, _ = self.finish(payload)
        self.assertEqual(output, payload)
        rows=[json.loads(x) for x in self.trace.read_text().splitlines()]
        self.assertEqual([x['direction'] for x in rows], ['request','response'])
        self.assertEqual(rows[0]['message'], rows[1]['message'])

    def test_final_input_without_newline(self):
        self.start('for line in sys.stdin.buffer:\n sys.stdout.buffer.write(line); sys.stdout.buffer.flush()\n')
        output, _ = self.finish(b'{"id":2}')
        self.assertEqual(json.loads(output), {'id':2})

    def test_trace_destination_directory(self):
        self.trace.mkdir()
        self.start('sys.stdin.read()\n')
        self.finish(b'{"id":1}\n', expected='failure')

    def test_trace_destination_missing_parent(self):
        self.start('sys.stdin.read()\n', self.root/'absent'/'trace.jsonl')
        self.finish(b'{"id":1}\n', expected='failure')

    def test_existing_trace_file_is_rejected_without_modification(self):
        original=b'Existing user data must stay unchanged.\n'
        self.trace.write_bytes(original)
        self.start('sys.stdin.read()\n')
        self.finish(b'{"id":1}\n',expected='failure')
        self.assertEqual(self.trace.read_bytes(),original)

    @unittest.skipIf(os.name == 'nt','POSIX symlink test without Windows privileges')
    def test_initial_trace_symlink_is_rejected_without_touching_victim(self):
        victim=self.root/'victim.txt'
        original=b'Victim contents must stay unchanged.\n'
        victim.write_bytes(original)
        self.trace.symlink_to(victim)
        self.start('sys.stdin.read()\n')
        self.finish(b'{"id":1}\n',expected='failure')
        self.assertTrue(self.trace.is_symlink())
        self.assertEqual(victim.read_bytes(),original)

    def check_trace_path_swap(self, symlink=False):
        victim=self.root/'victim.txt'
        retained=self.root/'owned-original.jsonl'
        original=b'Victim contents must stay unchanged.\n'
        victim.write_bytes(original)
        ready=self.root/'native-ready'
        self.start(f'Path({str(ready)!r}).write_text("ready")\n'
                   'for line in sys.stdin.buffer:\n sys.stdout.buffer.write(line); sys.stdout.buffer.flush()\n')
        end=time.monotonic()+8
        while not ready.exists() and self.proxy.poll() is None and time.monotonic()<end:
            time.sleep(.02)
        self.assertTrue(ready.exists(),'Path-swap fixture did not become ready')
        blocked=False
        try:
            self.trace.rename(retained)
        except PermissionError:
            if os.name!='nt': raise
            # Windows may deny renaming the held descriptor. No victim is used.
            blocked=True
        if not blocked:
            if symlink:
                self.trace.symlink_to(victim)
            else:
                os.replace(victim,self.trace)
        payload=b'{"id":71,"probe":"after-path-swap"}\n'
        output,_=self.finish(payload)
        self.assertEqual(output,payload)
        if blocked:
            self.assertEqual(victim.read_bytes(),original)
            actual=self.trace
        else:
            self.assertEqual((victim if symlink else self.trace).read_bytes(),original,
                             'Trace path substitution modified the victim file')
            actual=retained
        records=[json.loads(line) for line in actual.read_text().splitlines()]
        self.assertEqual([row['direction'] for row in records],['request','response'])
        print('Trace path swap: '+('denied by Windows while held' if blocked else 'original descriptor retained'),file=sys.stderr)

    def test_regular_file_path_swap_cannot_redirect_trace_writes(self):
        self.check_trace_path_swap()

    @unittest.skipIf(os.name == 'nt','POSIX symlink test without Windows privileges')
    def test_post_start_symlink_cannot_redirect_trace_writes(self):
        self.check_trace_path_swap(symlink=True)

    def test_trace_write_failure_after_start_releases_stdout(self):
        wrapper=self.root/'trace-fd-write-fault.py'
        ready=self.root/'ready'
        reached=self.root/'fd-write-failure-reached'
        script=r"""import os,runpy,sys
from pathlib import Path
original_open=os.open
original_write=os.write
trace_fd=None
def open_trace(path,*args,**kwargs):
 global trace_fd
 fd=original_open(path,*args,**kwargs)
 if os.fspath(path)==TRACE: trace_fd=fd
 return fd
def write(fd,data):
 if fd==trace_fd and b'"direction": "request"' in bytes(data):
  Path(REACHED).write_text('owned trace fd write failed')
  raise OSError('injected owned trace descriptor write failure')
 return original_write(fd,data)
os.open=open_trace
os.write=write
proxy=sys.argv[1]
sys.argv=sys.argv[1:]
runpy.run_path(proxy,run_name='__main__')
"""
        settings='TRACE='+repr(str(self.trace))+'\nREACHED='+repr(str(reached))+'\n'
        wrapper.write_text(settings+script,encoding='utf-8')
        child=('import sys\nfrom pathlib import Path\n'
               f'Path({str(ready)!r}).write_text("ready")\n'
               'sys.stdin.buffer.read()\n')
        self.proxy=subprocess.Popen([sys.executable,'-O','-B',str(wrapper),
                                     str(OPTIONS.proxy),sys.executable,str(self.trace),
                                     '-u','-c',child],stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        end=time.monotonic()+8
        while not ready.exists() and self.proxy.poll() is None and time.monotonic()<end:
            time.sleep(.02)
        self.assertTrue(ready.exists(),'Owned-fd write fixture did not become ready')
        self.finish(b'{"id":1}\n',expected='failure')
        self.assertTrue(reached.exists(),'Failure injection missed the owned trace descriptor')

    def start_frame_limit_observer(self, body):
        wrapper=self.root/'frame-limit-observer.py'
        report=self.root/'frame-limit-ownership.json'
        script=r"""import json,runpy,subprocess,sys
from pathlib import Path
original_popen=subprocess.Popen
previous_trace=sys.gettrace()
owned=[]
causes=[]
def spawn(*args,**kwargs):
 child=original_popen(*args,**kwargs)
 owned.append(child)
 return child
def observe(frame,event,arg):
 if event=='exception' and frame.f_code.co_filename==proxy and frame.f_code.co_name=='main':
  error=arg[1]
  while error is not None:
   causes.append(type(error).__name__+': '+str(error))
   error=error.__cause__
 return observe
subprocess.Popen=spawn
status=0
try:
 proxy=sys.argv[1]
 sys.argv=sys.argv[1:]
 sys.settrace(observe)
 runpy.run_path(proxy,run_name='__main__')
except SystemExit as error:
 status=error.code
finally:
 sys.settrace(previous_trace)
 subprocess.Popen=original_popen
 state={'owned_children':len(owned),'causes':causes}
 if owned:
  child=owned[0]
  state['child_reaped_before_fixture_cleanup']=child.poll() is not None
  if child.poll() is None:
   child.terminate()
   try: child.wait(timeout=1)
   except subprocess.TimeoutExpired: child.kill();child.wait(timeout=3)
 Path(REPORT).write_text(json.dumps(state))
sys.exit(status)
"""
        wrapper.write_text('REPORT='+repr(str(report))+'\n'+script,encoding='utf-8')
        self.proxy=subprocess.Popen([sys.executable,'-O','-B',str(wrapper),
                                     str(OPTIONS.proxy),sys.executable,str(self.trace),
                                     '-u','-c','import sys\n'+body],stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        return report

    def check_frame_limit_failure(self, report):
        self.proxy.wait(timeout=8)
        self.finish(expected='failure')
        state=json.loads(report.read_text())
        self.assertEqual(state['owned_children'],1)
        self.assertTrue(state['child_reaped_before_fixture_cleanup'])
        self.assertIn('ValueError: Frame exceeds the 4 MiB byte limit',state['causes'])

    def test_oversized_unterminated_input_is_rejected_and_child_reaped(self):
        report=self.start_frame_limit_observer('sys.stdin.buffer.read()\n')
        try:
            self.proxy.stdin.write(b'x'*(4*1024*1024+1))
            self.proxy.stdin.flush()
        except BrokenPipeError:
            pass
        # Keep caller stdin open: rejection must happen before EOF or JSON parse.
        self.check_frame_limit_failure(report)

    def test_oversized_unterminated_output_is_rejected_and_child_reaped(self):
        report=self.start_frame_limit_observer(
            'sys.stdout.buffer.write(b"x"*(4*1024*1024+1));sys.stdout.buffer.flush()\n'
            'sys.stdin.buffer.read()\n')
        self.check_frame_limit_failure(report)

    def check_exact_frame_limit(self, newline):
        self.start('for line in sys.stdin.buffer:\n sys.stdout.buffer.write(line);sys.stdout.buffer.flush()\n')
        prefix=b'{"id":72,"value":"'
        suffix=b'"}'
        payload=prefix+b'x'*(4*1024*1024-len(prefix)-len(suffix))+suffix
        if newline: payload+=b'\n'
        output,_=self.finish(payload)
        self.assertEqual(len(output),len(payload))
        self.assertEqual(hashlib.sha256(output).digest(),hashlib.sha256(payload).digest())
        records=[json.loads(line) for line in self.trace.read_text().splitlines()]
        self.assertEqual([row['direction'] for row in records],['request','response'])

    def test_exact_frame_limit_with_LF_passes(self):
        self.check_exact_frame_limit(newline=True)

    def test_exact_frame_limit_at_EOF_passes(self):
        self.check_exact_frame_limit(newline=False)

    def test_many_small_frames_may_exceed_limit_in_aggregate(self):
        self.start('for line in sys.stdin.buffer:\n sys.stdout.buffer.write(line);sys.stdout.buffer.flush()\n')
        frame=b'{"id":73,"value":"'+b'x'*65500+b'"}\n'
        payload=frame*70
        self.assertGreater(len(payload),4*1024*1024)
        output,_=self.finish(payload)
        self.assertEqual(len(output),len(payload))
        self.assertEqual(hashlib.sha256(output).digest(),hashlib.sha256(payload).digest())
        self.assertEqual(len(self.trace.read_text().splitlines()),140)

    def test_malformed_input_terminates_waiting_child(self):
        self.start('sys.stdin.read()\n')
        self.finish(b'not-json\n', expected='failure')

    @unittest.skipIf(os.name == 'nt', 'POSIX child signal status test')
    def test_child_self_SIGTERM_maps_to_143(self):
        self.start('import os, signal\n'
                   'os.kill(os.getpid(),signal.SIGTERM)\n')
        self.finish(expected=143)

    def test_large_response_drains_before_native_exit_status(self):
        self.start('import json\n'
                   'frame=json.dumps({"id":1,"result":"x"*(2*1024*1024)}).encode()+b"\\n"\n'
                   'sys.stdout.buffer.write(frame); sys.stdout.buffer.flush(); sys.exit(7)\n')
        output, _=self.finish(expected=7)
        self.assertEqual(json.loads(output),{'id':1,'result':'x'*(2*1024*1024)})
        rows=[json.loads(x) for x in self.trace.read_text().splitlines()]
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['direction'],'response')

    def test_malformed_input_exits_with_stdout_and_stderr_backpressure(self):
        # Fill both actual caller pipes before sending invalid input. Neither
        # output stream is read until the proxy has independently exited.
        self.start('import json, os, threading\n'
                   'threading.Thread(target=lambda:os.write(2,b"e"*(2*1024*1024)),daemon=True).start()\n'
                   'frame=json.dumps({"id":1,"result":"x"*(2*1024*1024)}).encode()+b"\\n"\n'
                   'sys.stdout.buffer.write(frame); sys.stdout.buffer.flush()\n'
                   'sys.stdin.buffer.read()\n')
        def available_and_capacity(stream):
            if os.name == 'nt':
                import ctypes
                from ctypes import wintypes
                import msvcrt
                kernel=ctypes.WinDLL('kernel32',use_last_error=True)
                handle=ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
                available=wintypes.DWORD(); out_size=wintypes.DWORD(); in_size=wintypes.DWORD()
                if not kernel.GetNamedPipeInfo(handle,None,ctypes.byref(out_size),ctypes.byref(in_size),None):
                    raise ctypes.WinError(ctypes.get_last_error())
                if not kernel.PeekNamedPipe(handle,None,0,None,ctypes.byref(available),None):
                    raise ctypes.WinError(ctypes.get_last_error())
                return available.value,max(out_size.value,in_size.value)
            import array,fcntl,termios
            available=array.array('i',[0])
            fcntl.ioctl(stream.fileno(),termios.FIONREAD,available,True)
            return available[0],fcntl.fcntl(stream.fileno(),fcntl.F_GETPIPE_SZ)
        end=time.monotonic()+8
        full=False
        while self.proxy.poll() is None and time.monotonic()<end:
            out_bytes,out_capacity=available_and_capacity(self.proxy.stdout)
            err_bytes,err_capacity=available_and_capacity(self.proxy.stderr)
            if out_capacity>0 and err_capacity>0 and out_bytes>=out_capacity and err_bytes>=err_capacity:
                full=True
                break
            time.sleep(0.02)
        self.assertTrue(full,'Fixture did not fill both caller output pipes')
        self.proxy.stdin.write(b'not-json\n')
        self.proxy.stdin.flush()
        try:
            status=self.proxy.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self.fail('Proxy hung under output backpressure after malformed input')
        self.assertNotEqual(status,0,'Malformed input was ignored')

    @unittest.skipIf(os.name == 'nt', 'POSIX shared pipe file-description flags')
    def test_diagnostic_restores_inherited_stderr_blocking_flag(self):
        read_fd, write_fd=os.pipe()
        try:
            os.set_blocking(write_fd,True)
            self.assertTrue(os.get_blocking(write_fd))
            self.trace.mkdir()
            # Invalid trace destination fails before any native child is started.
            self.proxy=subprocess.Popen([sys.executable,'-O','-B',str(OPTIONS.proxy),
                                         'unused-native',str(self.trace)],
                                        stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                        stderr=write_fd)
            self.proxy.communicate(timeout=8)
            self.assertNotEqual(self.proxy.returncode,0)
            self.assertTrue(os.get_blocking(write_fd),
                            'Proxy changed the caller-held stderr pipe blocking flag')
        finally:
            os.close(write_fd)
            os.close(read_fd)

    def test_peer_stdin_half_close_preserves_delayed_response_drain(self):
        ready=self.root/'peer-stdin-closed'
        self.start('import json, os\n'
                   'sink=os.open(os.devnull,os.O_RDONLY)\n'
                   'os.dup2(sink,sys.stdin.fileno()); os.close(sink)\n'
                   f'Path({str(ready)!r}).write_text("ready")\n'
                   'for ident in [1,2]:\n'
                   ' frame=json.dumps({"id":ident,"result":"x"*(1024*1024)}).encode()+b"\\n"\n'
                   ' sys.stdout.buffer.write(frame); sys.stdout.buffer.flush()\n'
                   'sys.exit(7)\n')
        end=time.monotonic()+8
        while not ready.exists() and self.proxy.poll() is None and time.monotonic()<end:
            time.sleep(0.02)
        self.assertTrue(ready.exists(),'Child stdin half-close fixture not ready')
        self.proxy.stdin.write(b'{"id":8,"probe":"half-close"}\n')
        self.proxy.stdin.flush()
        end=time.monotonic()+8
        while time.monotonic()<end:
            if self.trace.exists() and b'"probe": "half-close"' in self.trace.read_bytes():
                break
            time.sleep(0.02)
        else:
            self.fail('Request was not traced before delayed-drain barrier')
        # Two frames are deliberate: while the proxy is blocked writing the
        # first, its native child is still writing the second into its own pipe.
        time.sleep(1.5)
        was_alive=self.proxy.poll() is None
        output, errors=self.proxy.communicate(timeout=8)
        self.assertEqual(self.proxy.returncode,7,errors.decode(errors='replace'))
        rows=[json.loads(line) for line in output.splitlines()]
        self.assertEqual(rows,[{'id':1,'result':'x'*(1024*1024)},
                               {'id':2,'result':'x'*(1024*1024)}])
        self.assertTrue(was_alive,'Proxy terminated while normal response drainage was paused')

    def start_slow_trace_fixture(self, fail_after_delay=False):
        marker=self.root/'trace-admitted'
        exiting=self.root/'native-exiting'
        written=self.root/'trace-written'
        failed=self.root/'trace-failed'
        wrapper=self.root/'real-write-wrapper.py'
        # Only the trace-file write is wrapped. Popen children, native pipes and
        # all successful writes remain real OS operations.
        code=("import os,runpy,stat,sys,time\nfrom pathlib import Path\n"
              "original=os.write\nintercepted=False\n"
              "def delayed_write(fd,data):\n global intercepted\n"
              " if not intercepted and stat.S_ISREG(os.fstat(fd).st_mode) and b'\"direction\": \"request\"' in bytes(data):\n"
              "  intercepted=True\n"
              f"  Path({str(marker)!r}).write_text('admitted')\n"
              "  end=time.monotonic()+8\n"
              f"  while not Path({str(exiting)!r}).exists():\n"
              "   if time.monotonic()>end: raise RuntimeError('Native fixture did not exit')\n"
              "   time.sleep(.01)\n"
              "  time.sleep(.6)\n"
              +(f"  Path({str(failed)!r}).write_text('failure reached')\n  raise OSError('injected delayed trace write failure')\n" if fail_after_delay else '')
              +" result=original(fd,data)\n"
              +f" if intercepted: Path({str(written)!r}).write_text('written')\n"
              +" return result\nos.write=delayed_write\n"
              +"proxy=sys.argv[1]\nsys.argv=sys.argv[1:]\nrunpy.run_path(proxy,run_name='__main__')\n")
        wrapper.write_text(code,encoding='utf-8')
        child=('import sys,time\nfrom pathlib import Path\n'
               'end=time.monotonic()+8\n'
               f'while not Path({str(marker)!r}).exists():\n'
               ' if time.monotonic()>end: sys.exit(99)\n'
               ' time.sleep(.01)\n'
               f'Path({str(exiting)!r}).write_text("exiting")\n'
               'sys.exit(0)\n')
        self.proxy=subprocess.Popen([sys.executable,'-O','-B',str(wrapper),
                                     str(OPTIONS.proxy),sys.executable,str(self.trace),
                                     '-u','-c',child],stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE,stderr=subprocess.PIPE)

    def test_admitted_slow_trace_write_finishes_before_native_status(self):
        self.start_slow_trace_fixture()
        # Both complete requests enter the caller pipe in one small write.
        output, _=self.finish(b'{"id":17,"probe":"slow-trace"}\n'
                              b'{"id":19,"probe":"same-admitted-chunk"}\n')
        self.assertEqual(output,b'')
        rows=[json.loads(x) for x in self.trace.read_text().splitlines()]
        self.assertEqual(len(rows),2,'Admitted request trace was lost after native exit')
        self.assertEqual([x['message'] for x in rows],
                         [{'id':17,'probe':'slow-trace'},
                          {'id':19,'probe':'same-admitted-chunk'}])
        self.assertEqual(rows[1]['forwarding'],'not-attempted-peer-closed')
        self.assertTrue((self.root/'trace-written').exists())

    def test_admitted_delayed_trace_failure_overrides_native_success(self):
        self.start_slow_trace_fixture(fail_after_delay=True)
        self.finish(b'{"id":18,"probe":"slow-trace-failure"}\n',expected=1)
        self.assertTrue((self.root/'trace-failed').exists())

    def check_post_spawn_setup_cleanup(self, fault_kind):
        wrapper=self.root/'post-spawn-fault.py'
        ready=self.root/'owned-native-ready'
        report=self.root/'ownership.json'
        code=("import json,runpy,subprocess,sys,threading,time\nfrom pathlib import Path\n"
              "original_popen=subprocess.Popen\noriginal_lock=threading.Lock\nowned=[]\narmed=False\ninjected=False\n"
              "def spawn(*args,**kwargs):\n global armed\n"
              " child=original_popen(*args,**kwargs)\n owned.append(child)\n"
              " end=time.monotonic()+8\n"
              f" while not Path({str(ready)!r}).exists():\n"
              "  if time.monotonic()>end: raise RuntimeError('Owned child fixture not ready')\n"
              "  time.sleep(.01)\n armed=True\n return child\n"
              "def lock(*args,**kwargs):\n global armed,injected\n"
              " if armed:\n  armed=False\n  injected=True\n"
              +( "  raise KeyboardInterrupt('post-spawn setup interruption')\n" if fault_kind=='interrupt'
                 else "  raise OSError('post-spawn setup allocation failure')\n")
              +" return original_lock(*args,**kwargs)\n"
              +"subprocess.Popen=spawn\nthreading.Lock=lock\nstatus=0\n"
              +"try:\n proxy=sys.argv[1]\n sys.argv=sys.argv[1:]\n runpy.run_path(proxy,run_name='__main__')\n"
              +"except SystemExit as error:\n status=error.code\n"
              +"finally:\n armed=False\n threading.Lock=original_lock\n subprocess.Popen=original_popen\n"
              +" state={'fault_injected':injected,'owned_children':len(owned)}\n"
              +" if owned:\n  child=owned[0]\n  state.update(child_reaped_before_fixture_cleanup=child.poll() is not None,stdin_closed_before_fixture_cleanup=child.stdin.closed,stdout_closed_before_fixture_cleanup=child.stdout.closed)\n"
              +"  if child.poll() is None:\n   child.terminate()\n   try: child.wait(timeout=1)\n   except subprocess.TimeoutExpired: child.kill();child.wait(timeout=3)\n"
              +"  child.stdin.close();child.stdout.close()\n"
              +f" Path({str(report)!r}).write_text(json.dumps(state))\n"
              +"sys.exit(status)\n")
        wrapper.write_text(code,encoding='utf-8')
        child=('import sys\nfrom pathlib import Path\n'
               f'Path({str(ready)!r}).write_text("ready")\n'
               'sys.stdin.buffer.read()\n')
        self.proxy=subprocess.Popen([sys.executable,'-O','-B',str(wrapper),
                                     str(OPTIONS.proxy),sys.executable,str(self.trace),
                                     '-u','-c',child],stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.finish(expected=130 if fault_kind=='interrupt' else 1)
        state=json.loads(report.read_text())
        self.assertTrue(state['fault_injected'],'Fixture did not reach post-Popen setup')
        self.assertEqual(state['owned_children'],1)
        self.assertTrue(state['child_reaped_before_fixture_cleanup'],
                        'Proxy left its real child alive after setup failure')
        self.assertTrue(state['stdin_closed_before_fixture_cleanup'])
        self.assertTrue(state['stdout_closed_before_fixture_cleanup'])

    def test_post_spawn_setup_exception_reaps_owned_child_and_closes_pipes(self):
        self.check_post_spawn_setup_cleanup('exception')

    def test_post_spawn_setup_KeyboardInterrupt_reaps_owned_child_and_closes_pipes(self):
        self.check_post_spawn_setup_cleanup('interrupt')

    def check_worker_start_cleanup(self, number, kind, after_start=False):
        wrapper=self.root/'worker-start-fault.py'
        ready=self.root/'owned-native-ready'
        report=self.root/'ownership.json'
        script = r"""import json,os,runpy,subprocess,sys,threading,time
from pathlib import Path
original_popen=subprocess.Popen
original_start=threading.Thread.start
original_read=os.read
owned=[]
armed=False
starts=0
injected=False
observed_exceptions=[]
previous_trace=sys.gettrace()
def observe(frame,event,arg):
 if event=='exception' and frame.f_code.co_filename==proxy and frame.f_code.co_name=='main':
  observed_exceptions.append({'type':type(arg[1]).__name__,'message':str(arg[1])})
 return observe
entered=threading.Event()
def spawn(*args,**kwargs):
 global armed
 child=original_popen(*args,**kwargs)
 owned.append(child)
 end=time.monotonic()+8
 while not Path(READY).exists():
  if time.monotonic()>end: raise RuntimeError('Owned child fixture not ready')
  time.sleep(.01)
 armed=True
 return child
def read(fd,size):
 if owned and ((NUMBER==1 and fd==0) or (NUMBER==2 and fd==owned[0].stdout.fileno())):
  entered.set()
 return original_read(fd,size)
def start(worker,*args,**kwargs):
 global starts,injected
 if not armed: return original_start(worker,*args,**kwargs)
 starts+=1
 if starts!=NUMBER: return original_start(worker,*args,**kwargs)
 if AFTER_START:
  original_start(worker,*args,**kwargs)
  if not entered.wait(4): raise RuntimeError('Real worker did not reach its raw read')
 injected=True
 if KIND=='interrupt': raise KeyboardInterrupt('worker start interruption')
 raise RuntimeError('worker start failure')
subprocess.Popen=spawn
threading.Thread.start=start
os.read=read
status=0
try:
 proxy=sys.argv[1]
 sys.argv=sys.argv[1:]
 sys.settrace(observe)
 runpy.run_path(proxy,run_name='__main__')
except SystemExit as error:
 status=error.code
finally:
 armed=False
 sys.settrace(previous_trace)
 subprocess.Popen=original_popen
 threading.Thread.start=original_start
 os.read=original_read
 state={'fault_injected':injected,'owned_children':len(owned),'actual_worker_read_entered':entered.is_set(),'main_exceptions':observed_exceptions}
 if owned:
  child=owned[0]
  state.update(child_reaped_before_fixture_cleanup=child.poll() is not None,stdin_closed_before_fixture_cleanup=child.stdin.closed,stdout_closed_before_fixture_cleanup=child.stdout.closed)
  if child.poll() is None:
   child.terminate()
   try: child.wait(timeout=1)
   except subprocess.TimeoutExpired: child.kill();child.wait(timeout=3)
  # Never close descriptors that a successfully started worker can still own.
  if NUMBER==1 and not AFTER_START: child.stdin.close()
  if not AFTER_START or NUMBER==1: child.stdout.close()
 Path(REPORT).write_text(json.dumps(state))
sys.exit(status)
"""
        settings=('READY='+repr(str(ready))+'\nREPORT='+repr(str(report))+
                  '\nNUMBER='+str(number)+'\nKIND='+repr(kind)+
                  '\nAFTER_START='+repr(after_start)+'\n')
        wrapper.write_text(settings+script,encoding='utf-8')
        child=('import sys\nfrom pathlib import Path\n'
               f'Path({str(ready)!r}).write_text("ready")\n'
               'sys.stdin.buffer.read()\n')
        self.proxy=subprocess.Popen([sys.executable,'-O','-B',str(wrapper),
                                     str(OPTIONS.proxy),sys.executable,str(self.trace),
                                     '-u','-c',child],stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        # Keep caller input open until failure cleanup and observation complete.
        self.proxy.wait(timeout=10)
        state=json.loads(report.read_text())
        try:
            self.finish(expected=130 if kind=='interrupt' else 1)
        except AssertionError as error:
            self.fail(str(error)+'; fixture state: '+json.dumps(state))
        print('Worker-start observation: '+json.dumps(state),file=sys.stderr)
        self.assertTrue(state['fault_injected'],'Worker-start fault was not injected')
        self.assertEqual(state['owned_children'],1)
        self.assertTrue(state['child_reaped_before_fixture_cleanup'])
        if after_start:
            self.assertTrue(state['actual_worker_read_entered'])
            pipe='stdin' if number==1 else 'stdout'
            self.assertFalse(state[pipe+'_closed_before_fixture_cleanup'],
                             'Cleanup closed an active worker descriptor')
        else:
            self.assertTrue(state['stdout_closed_before_fixture_cleanup'],
                            'Unowned stdout pipe remained open after start failure')
            if number==1:
                self.assertTrue(state['stdin_closed_before_fixture_cleanup'],
                                'Unowned stdin pipe remained open after start failure')

    def test_first_worker_start_failure_closes_unowned_pipes(self):
        self.check_worker_start_cleanup(1,'exception')

    def test_second_worker_start_failure_closes_unowned_stdout(self):
        self.check_worker_start_cleanup(2,'exception')

    def test_first_worker_start_interrupt_closes_unowned_pipes(self):
        self.check_worker_start_cleanup(1,'interrupt')

    def test_second_worker_start_interrupt_closes_unowned_stdout(self):
        self.check_worker_start_cleanup(2,'interrupt')

    def test_first_worker_real_start_then_interrupt_preserves_owned_pipe(self):
        self.check_worker_start_cleanup(1,'interrupt',after_start=True)

    def test_second_worker_real_start_then_interrupt_preserves_owned_pipe(self):
        self.check_worker_start_cleanup(2,'interrupt',after_start=True)

    def check_native_launch_cleanup(self, inject_sigint=False):
        wrapper=self.root/'native-launch-fault.py'
        ready=self.root/'owned-native-ready'
        report=self.root/'launch-ownership.json'
        script=r"""import json,os,runpy,signal,subprocess,sys,time
from pathlib import Path
original_popen=subprocess.Popen
previous_sigint=signal.getsignal(signal.SIGINT)
owned=[]
injected=False
observed_exceptions=[]
previous_trace=sys.gettrace()
def observe(frame,event,arg):
 if event=='exception' and frame.f_code.co_filename==proxy and frame.f_code.co_name=='main':
  observed_exceptions.append(type(arg[1]).__name__)
 return observe
def spawn(*args,**kwargs):
 global injected
 if not INJECT_SIGINT:
  injected=True
  raise FileNotFoundError('injected native launch failure')
 child=original_popen(*args,**kwargs)
 owned.append(child)
 end=time.monotonic()+8
 while not Path(READY).exists():
  if time.monotonic()>end: raise RuntimeError('Native signal fixture not ready')
  time.sleep(.01)
 injected=True
 # A real signal arrives before the proxy's Popen return is stored locally.
 os.kill(os.getpid(),signal.SIGINT)
 return child
subprocess.Popen=spawn
status=0
try:
 proxy=sys.argv[1]
 sys.argv=sys.argv[1:]
 sys.settrace(observe)
 runpy.run_path(proxy,run_name='__main__')
except SystemExit as error:
 status=error.code
finally:
 sys.settrace(previous_trace)
 subprocess.Popen=original_popen
 state={'injected':injected,'owned_children':len(owned),'main_exception_types':observed_exceptions,'original_SIGINT_handler_restored':signal.getsignal(signal.SIGINT) is previous_sigint}
 if owned:
  child=owned[0]
  state.update(child_reaped_before_fixture_cleanup=child.poll() is not None,stdin_closed_before_fixture_cleanup=child.stdin.closed,stdout_closed_before_fixture_cleanup=child.stdout.closed)
  if child.poll() is None:
   child.terminate()
   try: child.wait(timeout=1)
   except subprocess.TimeoutExpired: child.kill();child.wait(timeout=3)
  child.stdin.close();child.stdout.close()
 Path(REPORT).write_text(json.dumps(state))
sys.exit(status)
"""
        settings=('INJECT_SIGINT='+repr(inject_sigint)+'\nREADY='+repr(str(ready))+
                  '\nREPORT='+repr(str(report))+'\n')
        wrapper.write_text(settings+script,encoding='utf-8')
        child=('import signal,sys\nfrom pathlib import Path\n'
               'signal.signal(signal.SIGINT,signal.SIG_IGN)\n'
               f'Path({str(ready)!r}).write_text("ready")\n'
               'sys.stdin.buffer.read()\n')
        self.proxy=subprocess.Popen([sys.executable,'-O','-B',str(wrapper),
                                     str(OPTIONS.proxy),sys.executable,str(self.trace),
                                     '-u','-c',child],stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        _,errors=self.finish(expected=130 if inject_sigint else 1)
        state=json.loads(report.read_text())
        self.assertTrue(state['injected'])
        self.assertTrue(state['original_SIGINT_handler_restored'])
        self.assertEqual(state['owned_children'],1 if inject_sigint else 0)
        if inject_sigint:
            self.assertTrue(state['child_reaped_before_fixture_cleanup'],
                            'SIGINT before Popen return left the native child alive')
            self.assertTrue(state['stdin_closed_before_fixture_cleanup'])
            self.assertTrue(state['stdout_closed_before_fixture_cleanup'])
        else:
            self.assertIn('FileNotFoundError',state['main_exception_types'])
            self.assertNotIn('AttributeError',state['main_exception_types'])

    def test_native_launch_error_preserves_original_failure_without_child(self):
        self.check_native_launch_cleanup()

    @unittest.skipIf(os.name == 'nt','POSIX real SIGINT delivery before Popen return')
    def test_SIGINT_before_Popen_return_reaps_native_child(self):
        self.check_native_launch_cleanup(inject_sigint=True)

    def test_child_exit_seven_propagates(self):
        self.start('sys.exit(7)\n')
        self.finish(expected=7)

    def test_large_write_BrokenPipe_preserves_child_exit_seven(self):
        # The child never consumes stdin. A payload larger than a pipe buffer
        # forces the forwarding writer to observe its closed read end.
        self.start('import time\n'
                   'end=time.monotonic()+5\n'
                   f'trace=Path({str(self.trace)!r})\n'
                   'while not trace.exists() or trace.stat().st_size < 2*1024*1024:\n'
                   ' if time.monotonic()>end: sys.exit(99)\n'
                   ' time.sleep(0.01)\n'
                   'sys.exit(7)\n')
        payload=b'{"id":7,"value":"'+b'x'*(2*1024*1024)+b'"}\n'
        self.finish(payload, expected=7)
        requests=[json.loads(x) for x in self.trace.read_text().splitlines()]
        self.assertEqual(len(requests),1)
        self.assertEqual(requests[0]['direction'],'request')
        self.assertEqual(len(requests[0]['message']['value']),2*1024*1024)

    @unittest.skipIf(os.name == 'nt', 'POSIX SIGTERM handler test')
    def test_SIGTERM_ignoring_child_is_killed_after_input_failure(self):
        ready=self.root/'signal-handler-ready'
        self.start('import signal\n'
                   'signal.signal(signal.SIGTERM, signal.SIG_IGN)\n'
                   f'Path({str(ready)!r}).write_text("ready")\n'
                   # Keep stdout open regardless of stdin EOF. Self-expiry also
                   # permits cleanup when this test targets an older broken proxy.
                   'import time; time.sleep(6)\n')
        end=time.monotonic()+8
        while not ready.exists() and self.proxy.poll() is None and time.monotonic()<end:
            time.sleep(0.02)
        self.assertTrue(ready.exists(),'SIGTERM handler fixture did not become ready')
        started=time.monotonic()
        self.finish(b'not-json\n', expected='failure')
        self.assertLess(time.monotonic()-started,4,
                        'Proxy waited for self-expiry instead of bounded kill escalation')

    def test_child_stdout_EOF_reaches_caller_before_caller_stdin_EOF(self):
        ready=self.root/'native-stdout-closed'
        self.start('import os\n'
                   'sink=os.open(os.devnull,os.O_WRONLY)\n'
                   'os.dup2(sink,sys.stdout.fileno()); os.close(sink)\n'
                   f'Path({str(ready)!r}).write_text("closed")\n'
                   'sys.stdin.buffer.read()\n'
                   'sys.exit(7)\n')
        end=time.monotonic()+8
        while not ready.exists() and self.proxy.poll() is None and time.monotonic()<end:
            time.sleep(.02)
        self.assertTrue(ready.exists(),'Native stdout EOF fixture did not become ready')
        output=queue.Queue()
        def read_response_EOF():
            try:
                output.put(self.proxy.stdout.read())
            except Exception as error:
                output.put(error)
        reader=threading.Thread(target=read_response_EOF,daemon=True)
        reader.start()
        observed=False
        response=None
        try:
            response=output.get(timeout=4)
            observed=True
        except queue.Empty:
            pass
        finally:
            # Even the broken-proxy control receives EOF and exits naturally.
            self.proxy.stdin.close()
            self.proxy.stdin=None
        reader.join(timeout=4)
        self.assertFalse(reader.is_alive(),'Response reader did not finish after input close')
        _, errors=self.proxy.communicate(timeout=8)
        self.assertTrue(observed,'Caller could not observe stdout EOF while its stdin stayed open')
        self.assertEqual(response,b'')
        self.assertEqual(self.proxy.returncode,7,errors.decode(errors='replace'))

    def test_child_exit_without_waiting_for_caller_EOF(self):
        self.start('sys.exit(7)\n')
        try:
            status=self.proxy.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.fail('Proxy waited for caller stdin after child exit')
        self.assertEqual(status,7)

    def test_malformed_child_output_terminates_child(self):
        self.start('sys.stdout.write("not-json\\n"); sys.stdout.flush(); sys.stdin.read()\n')
        self.finish(b'{"id":1}\n', expected='failure')


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0], *UNITTEST_ARGS], verbosity=2)
