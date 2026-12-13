"""Own the entire dedicated browser process tree on Windows (never personal browser)."""
import ctypes
from ctypes import wintypes as w
import subprocess

class ManagedBrowser:
    def __init__(self,args):
        import _winapi
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        self.k=k; self.job=None; self.process=None; self.returncode=None
        # Native structure layouts, including pointer-sized fields on x64.
        class Basic(ctypes.Structure):
            _fields_=[('PerProcessUserTimeLimit',ctypes.c_longlong),('PerJobUserTimeLimit',ctypes.c_longlong),('LimitFlags',w.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),('ActiveProcessLimit',w.DWORD),('Affinity',ctypes.c_size_t),('PriorityClass',w.DWORD),('SchedulingClass',w.DWORD)]
        class IO(ctypes.Structure):
            _fields_=[(n,ctypes.c_ulonglong) for n in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
        class Extended(ctypes.Structure):
            _fields_=[('BasicLimitInformation',Basic),('IoInfo',IO)]+[(n,ctypes.c_size_t) for n in ('ProcessMemoryLimit','JobMemoryLimit','PeakProcessMemoryUsed','PeakJobMemoryUsed')]
        for name,restype,argtypes in [
            ('CreateJobObjectW',w.HANDLE,[ctypes.c_void_p,w.LPCWSTR]),
            ('SetInformationJobObject',w.BOOL,[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD]),
            ('AssignProcessToJobObject',w.BOOL,[w.HANDLE,w.HANDLE]),
            ('ResumeThread',w.DWORD,[w.HANDLE]),
            ('CloseHandle',w.BOOL,[w.HANDLE]),
            ('TerminateProcess',w.BOOL,[w.HANDLE,w.UINT]),
            ('WaitForSingleObject',w.DWORD,[w.HANDLE,w.DWORD]),
            ('GetExitCodeProcess',w.BOOL,[w.HANDLE,ctypes.POINTER(w.DWORD)])]:
            f=getattr(k,name); f.restype=restype; f.argtypes=argtypes
        job=k.CreateJobObjectW(None,None)
        if not job:raise ctypes.WinError(ctypes.get_last_error())
        self.job=job; thread=None
        try:
            info=Extended();info.BasicLimitInformation.LimitFlags=0x2000 # KILL_ON_JOB_CLOSE
            if not k.SetInformationJobObject(job,9,ctypes.byref(info),ctypes.sizeof(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            # Start suspended: Chromium cannot create children before job assignment.
            hp,thread,pid,_=_winapi.CreateProcess(str(args[0]),subprocess.list2cmdline(args),None,None,False,4,None,None,subprocess.STARTUPINFO())
            self.process=hp;self.pid=pid
            if not k.AssignProcessToJobObject(job,hp):raise ctypes.WinError(ctypes.get_last_error())
            if k.ResumeThread(thread)==0xffffffff:raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            if self.process is not None:k.TerminateProcess(self.process,1)
            self.close_tree();raise
        finally:
            if thread is not None:k.CloseHandle(thread)
    def poll(self):
        if self.process is None:return self.returncode
        r=self.k.WaitForSingleObject(self.process,0)
        if r==258:return None
        if r!=0:raise ctypes.WinError(ctypes.get_last_error())
        code=w.DWORD()
        if not self.k.GetExitCodeProcess(self.process,ctypes.byref(code)):raise ctypes.WinError(ctypes.get_last_error())
        self.returncode=code.value;return self.returncode
    def close_tree(self):
        # Closing the last job handle kills every member even if root already exited.
        if self.job is not None:
            self.k.CloseHandle(self.job);self.job=None
        if self.process is not None:
            self.k.WaitForSingleObject(self.process,5000)
            self.k.CloseHandle(self.process);self.process=None
