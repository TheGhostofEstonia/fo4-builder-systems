"""Own every worker descendant with a kill-on-close Win32 Job Object."""
import ctypes as C
from ctypes import wintypes as W
import os
from pathlib import Path
import subprocess
import time


class STARTUPINFO(C.Structure):
    _fields_ = [('cb', W.DWORD), ('reserved', W.LPWSTR), ('desktop', W.LPWSTR),
        ('title', W.LPWSTR), ('x', W.DWORD), ('y', W.DWORD), ('cx', W.DWORD), ('cy', W.DWORD),
        ('xchars', W.DWORD), ('ychars', W.DWORD), ('fill', W.DWORD), ('flags', W.DWORD),
        ('show', W.WORD), ('reserved2size', W.WORD), ('reserved2', C.c_void_p),
        ('stdin', W.HANDLE), ('stdout', W.HANDLE), ('stderr', W.HANDLE)]


class PROCESS_INFORMATION(C.Structure):
    _fields_ = [('process', W.HANDLE), ('thread', W.HANDLE), ('pid', W.DWORD), ('tid', W.DWORD)]


class BASIC_LIMIT(C.Structure):
    _fields_ = [('process_time', C.c_int64), ('job_time', C.c_int64), ('flags', W.DWORD),
        ('minimum_ws', C.c_size_t), ('maximum_ws', C.c_size_t), ('active_limit', W.DWORD),
        ('affinity', C.c_size_t), ('priority', W.DWORD), ('scheduling', W.DWORD)]


class EXTENDED_LIMIT(C.Structure):
    _fields_ = [('basic', BASIC_LIMIT), ('io', C.c_uint64*6), ('process_memory', C.c_size_t),
        ('job_memory', C.c_size_t), ('peak_process', C.c_size_t), ('peak_job', C.c_size_t)]


class ACCOUNTING(C.Structure):
    _fields_ = [('user_time', C.c_int64), ('kernel_time', C.c_int64),
        ('period_user', C.c_int64), ('period_kernel', C.c_int64), ('page_faults', W.DWORD),
        ('total_processes', W.DWORD), ('active_processes', W.DWORD), ('terminated', W.DWORD)]


def run_owned(command, cwd, *, timeout, cancel=None, emit=lambda value: None, environment=None):
    """Return only after all owned descendants exit, including after cancellation.

    Create suspended, assign to the job, then resume: a child never runs outside
    ownership. The caller must retain its archive lease around this entire call.
    Exit code alone deliberately makes no native-output success claim.
    """
    if os.name != 'nt' or not command or timeout <= 0:
        raise ValueError('Expected a Windows command and positive timeout')
    if not Path(command[0]).is_absolute() or not Path(command[0]).is_file():
        raise ValueError('Worker executable must be an existing absolute path')
    api = C.WinDLL('kernel32', use_last_error=True)
    signatures = {
        'CreateJobObjectW': ([C.c_void_p, W.LPCWSTR], W.HANDLE),
        'SetInformationJobObject': ([W.HANDLE, C.c_int, C.c_void_p, W.DWORD], W.BOOL),
        'QueryInformationJobObject': ([W.HANDLE, C.c_int, C.c_void_p, W.DWORD, C.c_void_p], W.BOOL),
        'CreateProcessW': ([W.LPCWSTR, W.LPWSTR, C.c_void_p, C.c_void_p, W.BOOL, W.DWORD,
            C.c_void_p, W.LPCWSTR, C.POINTER(STARTUPINFO), C.POINTER(PROCESS_INFORMATION)], W.BOOL),
        'AssignProcessToJobObject': ([W.HANDLE, W.HANDLE], W.BOOL),
        'ResumeThread': ([W.HANDLE], W.DWORD),
        'TerminateProcess': ([W.HANDLE, W.UINT], W.BOOL),
        'WaitForSingleObject': ([W.HANDLE, W.DWORD], W.DWORD),
        'TerminateJobObject': ([W.HANDLE, W.UINT], W.BOOL),
        'GetExitCodeProcess': ([W.HANDLE, C.POINTER(W.DWORD)], W.BOOL),
        'CloseHandle': ([W.HANDLE], W.BOOL),
    }
    for name, (args, result) in signatures.items():
        function = getattr(api, name)
        function.argtypes, function.restype = args, result
    def checked(ok):
        if not ok:
            raise C.WinError(C.get_last_error())
        return ok
    job = checked(api.CreateJobObjectW(None, None))
    process = PROCESS_INFORMATION()
    assigned = False
    try:
        limits = EXTENDED_LIMIT()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE; no breakaway.
        checked(api.SetInformationJobObject(job, 9, C.byref(limits), C.sizeof(limits)))
        startup = STARTUPINFO(cb=C.sizeof(STARTUPINFO), flags=1, show=0)
        env = dict(os.environ if environment is None else environment)
        env_block = C.create_unicode_buffer('\0'.join(k+'='+v for k, v in sorted(env.items(), key=lambda row: row[0].upper()))+'\0\0')
        line = C.create_unicode_buffer(subprocess.list2cmdline([str(item) for item in command]))
        checked(api.CreateProcessW(str(command[0]), line, None, None, False,
            0x4 | 0x400 | 0x08000000, env_block, str(cwd), C.byref(startup), C.byref(process)))
        checked(api.AssignProcessToJobObject(job, process.process))
        assigned = True
        if api.ResumeThread(process.thread) == 0xffffffff:
            raise C.WinError(C.get_last_error())
        api.CloseHandle(process.thread)
        process.thread = None
        started = time.monotonic()
        reason = None
        emit({'state': 'running', 'pid': process.pid, 'command': list(map(str, command))})
        while True:
            accounting = ACCOUNTING()
            checked(api.QueryInformationJobObject(job, 1, C.byref(accounting), C.sizeof(accounting), None))
            if not accounting.active_processes:
                break
            cancelled = bool(cancel and cancel()) if reason is None else False
            if reason is None and (cancelled or time.monotonic()-started >= timeout):
                reason = 'cancelled' if cancelled else 'timeout'
                checked(api.TerminateJobObject(job, 0xC000013A))
            time.sleep(0.05)
        code = W.DWORD()
        checked(api.GetExitCodeProcess(process.process, C.byref(code)))
        return {'state': reason or 'exited', 'pid': process.pid, 'exit_code': code.value,
            'elapsed_seconds': time.monotonic()-started, 'total_processes': accounting.total_processes,
            'remaining_processes': accounting.active_processes, 'native_build_complete': False}
    finally:
        if process.process:
            # Also covers exceptions in callbacks/API calls. Do not release an archive
            # lease while a worker can still access its Data path.
            if assigned:
                api.TerminateJobObject(job, 0xC000013A)
                while True:
                    accounting = ACCOUNTING()
                    if not api.QueryInformationJobObject(job, 1, C.byref(accounting), C.sizeof(accounting), None):
                        # Fail closed: retain job and caller's lease until zero is
                        # positively observed. Kill-on-close alone is asynchronous
                        # and cannot establish that descendants have stopped.
                        time.sleep(0.1)
                        continue
                    if not accounting.active_processes:
                        break
                    time.sleep(0.05)
            else:
                api.TerminateProcess(process.process, 0xC000013A)
            api.WaitForSingleObject(process.process, 0xffffffff)
            if process.thread:
                api.CloseHandle(process.thread)
            api.CloseHandle(process.process)
        if job:
            api.CloseHandle(job)
