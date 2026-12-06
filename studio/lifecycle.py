"""Windows desktop sidecar owns a kill-on-close job for its own children."""
import ctypes
from ctypes import wintypes
import os
import sys
import threading

_job = None
KILL_ON_JOB_CLOSE = 0x2000
# Only a process started with CREATE_BREAKAWAY_FROM_JOB leaves the job: the Unity editor or OBS the user asked for
# (studio/toolstart.py). Every other child (AI tools, ffmpeg, the game runner) stays in it and ends with the engine.
BREAKAWAY_OK = 0x800
JOB_LIMITS = KILL_ON_JOB_CLOSE | BREAKAWAY_OK

def own_process_tree():
    global _job
    if os.name != 'nt':
        return
    class Basic(ctypes.Structure):
        _fields_=[('PerProcessUserTimeLimit',ctypes.c_longlong),('PerJobUserTimeLimit',ctypes.c_longlong),
            ('LimitFlags',wintypes.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),
            ('ActiveProcessLimit',wintypes.DWORD),('Affinity',ctypes.c_size_t),('PriorityClass',wintypes.DWORD),('SchedulingClass',wintypes.DWORD)]
    class IO(ctypes.Structure):
        _fields_=[(name,ctypes.c_ulonglong) for name in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
    class Extended(ctypes.Structure):
        _fields_=[('BasicLimitInformation',Basic),('IoInfo',IO),('ProcessMemoryLimit',ctypes.c_size_t),
            ('JobMemoryLimit',ctypes.c_size_t),('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateJobObjectW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR];kernel.CreateJobObjectW.restype=wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
    kernel.SetInformationJobObject.restype=wintypes.BOOL
    kernel.GetCurrentProcess.restype=wintypes.HANDLE
    kernel.AssignProcessToJobObject.argtypes=[wintypes.HANDLE,wintypes.HANDLE];kernel.AssignProcessToJobObject.restype=wintypes.BOOL
    handle=kernel.CreateJobObjectW(None,None)
    limits=Extended();limits.BasicLimitInformation.LimitFlags=JOB_LIMITS
    if not handle or not kernel.SetInformationJobObject(handle,9,ctypes.byref(limits),ctypes.sizeof(limits)) or not kernel.AssignProcessToJobObject(handle,kernel.GetCurrentProcess()):
        raise RuntimeError('PC 앱의 작업 프로세스 보호를 시작하지 못했습니다.')
    # Do not close it during normal cleanup; OS closure on process exit kills descendants.
    _job=handle

def watch_stdin(on_close):
    """Calls on_close once the desktop app closes our stdin pipe.

    Only the watcher keeps that pipe; children get NUL as stdin. Git for Windows hangs at startup on an inherited
    pipe that another thread is reading, which froze every topic request in the desktop app."""
    pipe = os.fdopen(os.dup(sys.stdin.fileno()), 'rb', buffering=0)
    nul = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nul, sys.stdin.fileno())
    os.close(nul)
    if os.name == 'nt':
        import msvcrt
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.SetStdHandle.argtypes = [wintypes.DWORD, wintypes.HANDLE]
        kernel.SetStdHandle(wintypes.DWORD(-10).value, msvcrt.get_osfhandle(sys.stdin.fileno()))  # what subprocess hands to children
    def wait():
        try:
            pipe.read()
        finally:
            on_close()
    threading.Thread(target=wait, daemon=True).start()

def watch_owner(parent_pid, on_exit):
    if os.name != 'nt':
        return
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    handle=kernel.OpenProcess(0x100000,False,parent_pid)
    if not handle:
        raise RuntimeError('PC 앱의 실행 상태를 확인하지 못했습니다.')
    def wait():
        try:
            kernel.WaitForSingleObject(handle,0xFFFFFFFF)
            on_exit()
        finally:
            kernel.CloseHandle(handle)
    threading.Thread(target=wait,daemon=True).start()
