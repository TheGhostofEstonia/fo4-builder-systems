"""Launch-owned Windows process lifetimes, including observed descendant handoffs.

Ownership requires an observed parent chain and creation/exit-time checks. A new
same-name process alone is never owned. Unattributed Fallout processes hold the
profile open for manual close but are never terminated or debugged by this tracker.
"""
import ctypes,os,subprocess,time
from ctypes import wintypes as W
from pathlib import Path

class Entry(ctypes.Structure):
    _fields_=[('dwSize',W.DWORD),('cntUsage',W.DWORD),('pid',W.DWORD),('heap',ctypes.c_size_t),('module',W.DWORD),('threads',W.DWORD),('parent',W.DWORD),('priority',W.LONG),('flags',W.DWORD),('name',W.WCHAR*260)]

class NativeProcess:
    def __init__(self,api,pid,handle,owns_handle,control=False):
        self.api=api;self.pid=pid;self._handle=handle;self.owns_handle=False;self.control=control;self.returncode=None
        text=ctypes.create_unicode_buffer(32768);size=W.DWORD(len(text))
        if not api.QueryFullProcessImageNameW(handle,0,text,ctypes.byref(size)):raise ctypes.WinError(ctypes.get_last_error())
        self.path=Path(text.value).resolve();self.created,self.exited=self.times();self.owns_handle=owns_handle
    def times(self):
        fields=[W.FILETIME() for _ in range(4)]
        if not self.api.GetProcessTimes(self._handle,*(ctypes.byref(v) for v in fields)):raise ctypes.WinError(ctypes.get_last_error())
        return tuple((int(v.dwHighDateTime)<<32)|int(v.dwLowDateTime) for v in fields[:2])
    def exit_time(self):return self.times()[1]
    def poll(self):
        if self.returncode is None:
            status=self.api.WaitForSingleObject(self._handle,0)
            if status==0:
                code=W.DWORD()
                if not self.api.GetExitCodeProcess(self._handle,ctypes.byref(code)):raise ctypes.WinError(ctypes.get_last_error())
                self.returncode=code.value
            elif status!=258:raise ctypes.WinError(ctypes.get_last_error())
        return self.returncode
    def terminate(self):
        if not self.control:raise RuntimeError('This handle was not opened for owned-process control')
        if self.poll() is None and not self.api.TerminateProcess(self._handle,1):raise ctypes.WinError(ctypes.get_last_error())
    def close(self):
        if self.owns_handle and self._handle:self.api.CloseHandle(self._handle);self._handle=None
    def __del__(self):
        if getattr(self,'owns_handle',False) and getattr(self,'_handle',None):self.api.CloseHandle(self._handle)

class Windows:
    def __init__(self):
        if os.name!='nt':raise OSError('Windows process identity is required')
        self.api=ctypes.WinDLL('kernel32',use_last_error=True);a=self.api
        a.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];a.OpenProcess.restype=W.HANDLE
        a.QueryFullProcessImageNameW.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,ctypes.POINTER(W.DWORD)]
        a.GetProcessTimes.argtypes=[W.HANDLE]+[ctypes.POINTER(W.FILETIME)]*4
        a.GetExitCodeProcess.argtypes=[W.HANDLE,ctypes.POINTER(W.DWORD)]
        a.WaitForSingleObject.argtypes=[W.HANDLE,W.DWORD];a.WaitForSingleObject.restype=W.DWORD
        a.TerminateProcess.argtypes=[W.HANDLE,W.UINT];a.CloseHandle.argtypes=[W.HANDLE]
        a.CreateToolhelp32Snapshot.argtypes=[W.DWORD,W.DWORD];a.CreateToolhelp32Snapshot.restype=W.HANDLE
        a.Process32FirstW.argtypes=[W.HANDLE,ctypes.POINTER(Entry)];a.Process32NextW.argtypes=[W.HANDLE,ctypes.POINTER(Entry)]
    def wrap(self,process):return NativeProcess(self.api,process.pid,int(process._handle),False,True)
    def open(self,pid,control=False):
        handle=self.api.OpenProcess(0x1000|0x100000|(0x10|1 if control else 0),False,pid)
        if not handle:raise ctypes.WinError(ctypes.get_last_error())
        try:return NativeProcess(self.api,pid,handle,True,control)
        except BaseException:self.api.CloseHandle(handle);raise
    def snapshot(self):
        handle=self.api.CreateToolhelp32Snapshot(2,0)
        if handle==ctypes.c_void_p(-1).value:raise ctypes.WinError(ctypes.get_last_error())
        result=[];entry=Entry();entry.dwSize=ctypes.sizeof(entry)
        try:
            exists=self.api.Process32FirstW(handle,ctypes.byref(entry))
            while exists:
                result.append({'pid':int(entry.pid),'parent':int(entry.parent),'name':entry.name})
                exists=self.api.Process32NextW(handle,ctypes.byref(entry))
        finally:self.api.CloseHandle(handle)
        return result

class Process:
    """Popen-compatible view of all proven game descendants of one launched process."""
    def __init__(self,root,target,backend=None,clock=time.monotonic,grace=2.0,launch_timeout=30.0):
        self.root=root;self.args=root.args;self.target=Path(target).resolve();self.backend=backend or Windows();self.clock=clock;self.grace=grace;self.launch_timeout=launch_timeout
        first=self.backend.wrap(root);self.known={root.pid:first};self.parents={root.pid:None};self.current=first if first.path==self.target else None
        self.returncode=None;self.last_code=None;self.unattributed_pids=[];self.started=clock();self.last_scan=-float('inf');self.empty_since=None
        self.stop_requested=False;self.stop_handles=set()
        self.owned_live=[];self.seen_game=self.current is not None;self.state='running' if self.seen_game else 'waiting-for-game';self.history=[];self._remember()
    @property
    def pid(self):return self.current.pid if self.current is not None else None
    @property
    def _handle(self):return self.current._handle if self.current is not None else None
    def _remember(self):
        state={'pid':self.pid,'state':self.state,'unattributed_pids':list(self.unattributed_pids)}
        if not self.history or self.history[-1]!=state:self.history.append(state)
    def _discover(self):
        rows=self.backend.snapshot();pending=[r for r in rows if r['pid'] not in self.known];changed=True
        while changed:
            changed=False
            for row in list(pending):
                parent=self.known.get(row['parent'])
                if parent is None:continue
                try:child=self.backend.open(row['pid'],False)
                except OSError:continue
                end=parent.exit_time()
                if child.created<parent.created or (end and child.created>end):child.close();pending.remove(row);continue
                if child.path==self.target:
                    identity=child.created;child.close()
                    try:child=self.backend.open(row['pid'],True)
                    except OSError:continue
                    if child.created!=identity or child.path!=self.target:child.close();pending.remove(row);continue
                self.known[row['pid']]=child;self.parents[row['pid']]=row['parent'];pending.remove(row);changed=True
                if len(self.known)>256:raise RuntimeError('Too many launch descendants; profile retained for recovery')
        targets=[p for p in self.known.values() if p.path==self.target]
        observed_owned={p.pid for p in targets if p.poll() is None}
        # A relaunch may become observable after Stop. Control only its retained,
        # proven identity handle; never terminate a process selected by name/PID.
        if self.stop_requested:
            for p in targets:
                identity=(p.pid,p.created)
                if identity not in self.stop_handles and p.poll() is None:
                    p.terminate();self.stop_handles.add(identity)
        live=[p for p in targets if p.poll() is None];self.owned_live=[p.pid for p in live]
        latest=max(targets,key=lambda p:p.created) if targets else None
        if latest is not None:
            self.seen_game=True
            if latest.poll() is None:self.current=latest
            else:self.last_code=latest.poll();self.current=None
        if live:self.empty_since=None
        self.unattributed_pids=sorted(r['pid'] for r in rows if Path(r['name']).name.lower()=='fallout4.exe' and r['pid'] not in observed_owned)
    def poll(self):
        if self.returncode is not None:return self.returncode
        now=self.clock();root_code=self.root.poll()
        if now-self.last_scan>=.2:
            self._discover();self.last_scan=now
        if self.current is not None:
            code=self.current.poll()
            if code is not None:self.last_code=code;self.current=None
        if self.current is not None:self.state='running';self.empty_since=None
        elif self.owned_live:self.state='waiting-for-owned-exit';self.empty_since=None
        elif self.unattributed_pids:self.state='waiting-unattributed-game';self.empty_since=None
        elif root_code is None:self.state='waiting-for-game';self.empty_since=None
        elif not self.seen_game and now-self.started<self.launch_timeout:self.state='waiting-for-game'
        else:
            if self.empty_since is None:self.empty_since=now
            self.state='waiting-for-handoff'
            if now-self.empty_since>=self.grace:
                self.returncode=self.last_code if self.last_code is not None else root_code;self.state='exited'
        self._remember();return self.returncode
    def lifecycle_info(self):
        return {'launcher_pid':self.root.pid,'pid':self.pid,'state':self.state,'unattributed_game_pids':list(self.unattributed_pids),'process_handoffs':copy_list(self.history),
                'owned_processes':[{'pid':p.pid,'parent_pid':self.parents[p.pid],'created_filetime':p.created,'executable':str(p.path),'game':p.path==self.target,'exit_code':p.poll()} for p in self.known.values()]}
    def terminate(self):
        self.stop_requested=True
        for p in self.known.values():
            if p.path==self.target and p.poll() is None:
                p.terminate();self.stop_handles.add((p.pid,p.created))
        root=self.known[self.root.pid]
        if root.path!=self.target and self.root.poll() is None:self.root.terminate()
    def wait(self,timeout=None):
        deadline=self.clock()+timeout if timeout is not None else float('inf')
        while self.poll() is None:
            if self.clock()>=deadline:raise subprocess.TimeoutExpired(self.args,timeout)
            time.sleep(.02)
        return self.returncode
    def close(self):
        for p in self.known.values():p.close()

def copy_list(values):return [dict(v,unattributed_pids=list(v['unattributed_pids'])) for v in values]

def track(process,game):
    if callable(getattr(process,'lifecycle_info',None)):return process
    # Injected fake Popen objects and non-Windows test hosts have no native identity handle.
    # The independent restore guard still refuses all live Fallout processes.
    if os.name!='nt' or not hasattr(process,'_handle'):return process
    return Process(process,Path(game)/'Fallout4.exe')
