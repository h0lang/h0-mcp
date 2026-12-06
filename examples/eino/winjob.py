"""Run one owned Windows process tree in a kill-on-close Job Object."""
import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass
import math
import msvcrt
import os
import subprocess
import time

K = c.WinDLL('kernel32', use_last_error=True)
SIZE = c.c_size_t


class BasicLimits(c.Structure):
    _fields_ = [('process_time', c.c_longlong), ('job_time', c.c_longlong), ('flags', w.DWORD),
                ('minimum', SIZE), ('maximum', SIZE), ('active_limit', w.DWORD),
                ('affinity', SIZE), ('priority', w.DWORD), ('scheduling', w.DWORD)]


class IO(c.Structure):
    _fields_ = [(name, c.c_ulonglong) for name in ['reads', 'writes', 'other', 'read_bytes', 'write_bytes', 'other_bytes']]


class ExtendedLimits(c.Structure):
    _fields_ = [('basic', BasicLimits), ('io', IO), ('process_memory', SIZE), ('job_memory', SIZE),
                ('peak_process', SIZE), ('peak_job', SIZE)]


class Accounting(c.Structure):
    _fields_ = [('user', c.c_longlong), ('kernel', c.c_longlong), ('period_user', c.c_longlong),
                ('period_kernel', c.c_longlong), ('faults', w.DWORD), ('total', w.DWORD),
                ('active', w.DWORD), ('terminated', w.DWORD)]


class Startup(c.Structure):
    _fields_ = [('cb', w.DWORD), ('reserved', w.LPWSTR), ('desktop', w.LPWSTR), ('title', w.LPWSTR),
                ('x', w.DWORD), ('y', w.DWORD), ('xs', w.DWORD), ('ys', w.DWORD),
                ('xc', w.DWORD), ('yc', w.DWORD), ('fill', w.DWORD), ('flags', w.DWORD),
                ('show', w.WORD), ('reserved_count', w.WORD), ('reserved_bytes', c.c_void_p),
                ('stdin', w.HANDLE), ('stdout', w.HANDLE), ('stderr', w.HANDLE)]


class StartupEx(c.Structure):
    _fields_ = [('startup', Startup), ('attributes', c.c_void_p)]


class ProcessInfo(c.Structure):
    _fields_ = [('process', w.HANDLE), ('thread', w.HANDLE), ('pid', w.DWORD), ('tid', w.DWORD)]


def signature(name, result, *args):
    fn = getattr(K, name)
    fn.restype, fn.argtypes = result, args
    return fn


create_job = signature('CreateJobObjectW', w.HANDLE, c.c_void_p, w.LPCWSTR)
set_job = signature('SetInformationJobObject', w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD)
query_job = signature('QueryInformationJobObject', w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.c_void_p)
assign = signature('AssignProcessToJobObject', w.BOOL, w.HANDLE, w.HANDLE)
terminate_job = signature('TerminateJobObject', w.BOOL, w.HANDLE, w.UINT)
terminate_process = signature('TerminateProcess', w.BOOL, w.HANDLE, w.UINT)
resume = signature('ResumeThread', w.DWORD, w.HANDLE)
wait = signature('WaitForSingleObject', w.DWORD, w.HANDLE, w.DWORD)
exit_code = signature('GetExitCodeProcess', w.BOOL, w.HANDLE, c.POINTER(w.DWORD))
close = signature('CloseHandle', w.BOOL, w.HANDLE)
current = signature('GetCurrentProcess', w.HANDLE)
duplicate = signature('DuplicateHandle', w.BOOL, w.HANDLE, w.HANDLE, w.HANDLE, c.POINTER(w.HANDLE), w.DWORD, w.BOOL, w.DWORD)
init_attributes = signature('InitializeProcThreadAttributeList', w.BOOL, c.c_void_p, w.DWORD, w.DWORD, c.POINTER(SIZE))
update_attributes = signature('UpdateProcThreadAttribute', w.BOOL, c.c_void_p, w.DWORD, SIZE, c.c_void_p, SIZE, c.c_void_p, c.c_void_p)
delete_attributes = signature('DeleteProcThreadAttributeList', None, c.c_void_p)
create_process = signature('CreateProcessW', w.BOOL, w.LPCWSTR, w.LPWSTR, c.c_void_p, c.c_void_p,
                           w.BOOL, w.DWORD, c.c_void_p, w.LPCWSTR, c.POINTER(StartupEx), c.POINTER(ProcessInfo))


def check(value):
    if not value:
        raise c.WinError(c.get_last_error())
    return value


def active_processes(job):
    accounting = Accounting()
    check(query_job(job, 1, c.byref(accounting), c.sizeof(accounting), None))
    return accounting.active


def drain(job, seconds=5):
    deadline = time.monotonic() + seconds
    while active_processes(job):
        if time.monotonic() >= deadline:
            raise RuntimeError('Owned Job Object still has active processes after cleanup deadline')
        time.sleep(0.02)


@dataclass
class Result:
    returncode: int
    timed_out: bool
    root_pid: int
    assigned_before_resume: bool
    active_processes_after_cleanup: int


def run(command, *, cwd, env, stdout, stderr, timeout):
    if not command or not os.path.isabs(command[0]):
        raise ValueError('An absolute executable path is required')
    if not math.isfinite(timeout) or not 0 < timeout < 3600:
        raise ValueError('Invalid timeout')
    job = check(create_job(None, None))
    info = ProcessInfo()
    assigned = False
    clean = False
    attributes_initialized = False
    inherited = []
    attributes = None
    try:
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE; no breakaway permission.
        check(set_job(job, 9, c.byref(limits), c.sizeof(limits)))
        with open(os.devnull, 'rb') as stdin:
            for stream in [stdin, stdout, stderr]:
                handle = w.HANDLE()
                check(duplicate(current(), msvcrt.get_osfhandle(stream.fileno()), current(), c.byref(handle), 0, True, 2))
                inherited.append(handle)
            size = SIZE()
            init_attributes(None, 1, 0, c.byref(size))
            if not size.value:
                raise c.WinError(c.get_last_error())
            attributes = c.create_string_buffer(size.value)
            check(init_attributes(attributes, 1, 0, c.byref(size)))
            attributes_initialized = True
            handles = (w.HANDLE * len(inherited))(*(x.value for x in inherited))
            check(update_attributes(attributes, 0, 0x20002, handles, c.sizeof(handles), None, None))
            startup = StartupEx()
            startup.startup.cb = c.sizeof(startup)
            startup.startup.flags = 0x100  # STARTF_USESTDHANDLES
            startup.startup.stdin, startup.startup.stdout, startup.startup.stderr = [x.value for x in inherited]
            startup.attributes = c.cast(attributes, c.c_void_p)
            block = '\0'.join(k + '=' + v for k, v in sorted(env.items(), key=lambda x: x[0].upper())) + '\0\0'
            environment = c.create_unicode_buffer(block)
            line = c.create_unicode_buffer(subprocess.list2cmdline([str(x) for x in command]))
            flags = 0x4 | 0x400 | 0x80000 | 0x08000000  # Suspended, Unicode environment, extended startup, no window.
            check(create_process(str(command[0]), line, None, None, True, flags, environment, str(cwd), c.byref(startup), c.byref(info)))
            check(assign(job, info.process))
            assigned = True
            if resume(info.thread) == 0xFFFFFFFF:
                raise c.WinError(c.get_last_error())
        state = wait(info.process, int(timeout * 1000))
        timed_out = state == 0x102
        if timed_out:
            check(terminate_job(job, 124))
            drain(job)
        elif state == 0:
            # A successful parent must not leave background descendants behind.
            try:
                drain(job)
            except RuntimeError:
                check(terminate_job(job, 125))
                drain(job)
                raise RuntimeError('Command exited but left descendants; owned job was terminated')
        else:
            raise c.WinError(c.get_last_error())
        code = w.DWORD()
        check(exit_code(info.process, c.byref(code)))
        clean = True
        return Result(int(code.value), timed_out, int(info.pid), assigned, active_processes(job))
    finally:
        # Every cleanup action is restricted to the job/root created in this call.
        try:
            if info.process and not clean:
                if assigned:
                    check(terminate_job(job, 126))
                    drain(job)
                else:
                    check(terminate_process(info.process, 126))
                    if wait(info.process, 5000) != 0:
                        raise RuntimeError('Unassigned suspended root did not terminate')
        finally:
            if attributes_initialized:
                delete_attributes(attributes)
            for handle in inherited:
                close(handle)
            if info.thread:
                close(info.thread)
            if info.process:
                close(info.process)
            close(job)
