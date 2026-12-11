"""Read C++ exception messages from only the sandbox process we launch.

Uses the Windows debug API and attaches only to the process this class starts;
does not inject code, edit memory or change global crash-dump configuration.
"""
import ctypes,json,os,struct,subprocess,time
from ctypes import wintypes as W
from pathlib import Path

class DebugEvent(ctypes.Structure):
    _fields_=[('code',W.DWORD),('pid',W.DWORD),('tid',W.DWORD),('padding',W.DWORD),('data',ctypes.c_ubyte*160)]

class Process:
    def __init__(self,*args,log,attach_after=10,process_factory=None,**kwargs):
        if os.name!='nt':raise OSError('Windows debugger requires Windows')
        self.api=ctypes.WinDLL('kernel32',use_last_error=True)
        self.api.WaitForDebugEvent.argtypes=[ctypes.POINTER(DebugEvent),W.DWORD]
        self.api.ReadProcessMemory.argtypes=[W.HANDLE,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_size_t)]
        self.api.CloseHandle.argtypes=[W.HANDLE]
        self.api.DebugActiveProcess.argtypes=[W.DWORD];self.api.DebugActiveProcessStop.argtypes=[W.DWORD];self.api.DebugSetProcessKillOnExit.argtypes=[W.BOOL]
        self.api.GetFinalPathNameByHandleW.argtypes=[W.HANDLE,W.LPWSTR,W.DWORD,W.DWORD]
        self.process=(process_factory or subprocess.Popen)(*args,**kwargs)
        from owned_process import track
        self.process=track(self.process,kwargs.get('cwd',Path(args[0][0]).parent));self.pid=self.process.pid
        self.log=Path(log);self.modules={};self.module_sizes={};self.process_modules={};self.events=[];self.handles=[]
        self.attach_at=time.monotonic()+attach_after;self.attached=False;self.debug_handle=None;self.attach_failed=set();self.save()
    @property
    def returncode(self):return self.process.returncode
    def read(self,address,size):
        if not address:return b''
        data=ctypes.create_string_buffer(size);count=ctypes.c_size_t()
        self.api.ReadProcessMemory(int(self.debug_handle or self.process._handle),address,data,size,ctypes.byref(count))
        return data.raw[:count.value]
    def string(self,address):return self.read(address,512).split(b'\0')[0].decode('utf-8','replace')
    def filename(self,handle):
        if not handle:return ''
        buf=ctypes.create_unicode_buffer(32768)
        self.api.GetFinalPathNameByHandleW(handle,buf,len(buf),0);return buf.value
    def exception(self,raw):
        code,flags,record,address,count=struct.unpack_from('<IIQQI',raw)
        info=list(struct.unpack_from('<15Q',raw,32))[:count]
        result={'code':hex(code),'first_chance':bool(struct.unpack_from('<I',raw,152)[0]),'address':hex(address),'parameters':[hex(v) for v in info]}
        bases=[base for base in self.modules if base<=address<base+self.module_sizes.get(base,0)]
        if bases:result['fault_module']=self.modules[max(bases)];result['module_offset']=hex(address-max(bases))
        if code==0xe06d7363 and len(info)>=4:
            try:
                base=info[3];throw=self.read(info[2],16);array=base+struct.unpack_from('<I',throw,12)[0]
                header=self.read(array,8);kind=base+struct.unpack_from('<I',header,4)[0]
                type_info=base+struct.unpack_from('<I',self.read(kind,8),4)[0]
                result['cpp_type']=self.string(type_info+16)
                obj=self.read(info[1],24)
                result['what']=self.string(struct.unpack_from('<Q',obj,8)[0])
                result['module']=self.modules.get(base)
            except (ValueError,struct.error):result['decode']='Exception layout was not a supported MSVC x64 object'
        return result
    def save(self):
        self.log.parent.mkdir(parents=True,exist_ok=True)
        self.log.write_text(json.dumps({'pid':self.pid,'lifecycle':self.lifecycle_info(),'process_modules':getattr(self,'process_modules',{}),'modules':{hex(k):v for k,v in self.modules.items()},'events':self.events},indent=2),encoding='utf-8')
    def lifecycle_info(self):
        info=getattr(self.process,'lifecycle_info',None)
        return info() if callable(info) else {'pid':self.process.pid}
    def _detach(self):
        if self.attached and self.pid:
            self.api.DebugActiveProcessStop(self.pid)
        self.close_handles();self.attached=False;self.debug_handle=None
    def poll(self):
        # Drain the old debug connection before looking for a new launch-owned PID.
        event=DebugEvent();had_event=False
        if self.attached:
            while self.api.WaitForDebugEvent(ctypes.byref(event),0):
                had_event=True;raw=bytes(event.data);status=0x10002
                if event.code==1:
                    result=self.exception(raw);result['pid']=event.pid
                    if result['code'] not in ('0x80000003','0x80000004'):
                        if len(self.events)<256:self.events.append(result)
                        status=0x80010001
                elif event.code in (3,6):
                    handle,base=struct.unpack_from('<QQ',raw) if event.code==6 else (struct.unpack_from('<Q',raw)[0],struct.unpack_from('<Q',raw,24)[0])
                    self.modules[base]=self.filename(handle)
                    try:
                        pe=struct.unpack('<I',self.read(base+0x3c,4))[0]
                        if pe<4096:self.module_sizes[base]=struct.unpack('<I',self.read(base+pe+24+56,4))[0]
                    except struct.error:pass
                    if handle:self.api.CloseHandle(handle)
                    if event.code==3:self.handles.extend(struct.unpack_from('<QQ',raw,8))
                elif event.code==2:self.handles.append(struct.unpack_from('<Q',raw)[0])
                elif event.code==5:
                    self.events.append({'pid':event.pid,'process_exit':struct.unpack_from('<I',raw)[0]});self.attached=False
                elif event.code==8:
                    pointer,unicode,length=struct.unpack_from('<QHH',raw)
                    value=self.read(pointer,min(length*(2 if unicode else 1),4096)).decode('utf-16-le' if unicode else 'utf-8','replace').rstrip('\0')
                    if len(self.events)<256:self.events.append({'pid':event.pid,'debug_output':value})
                self.api.ContinueDebugEvent(event.pid,event.tid,status)
            if had_event:self.save()
        result=self.process.poll();pid=self.process.pid
        if pid!=self.pid:
            previous=self.pid
            if previous and self.modules:self.process_modules[str(previous)]={hex(k):v for k,v in self.modules.items()}
            self._detach();self.pid=pid
            if pid:self.modules={};self.module_sizes={}
            self.events.append({'process_handoff':{'from':previous,'to':pid}});self.save()
        if not self.attached and pid and result is None and time.monotonic()>=self.attach_at and pid not in self.attach_failed:
            if self.api.DebugActiveProcess(pid):
                self.attached=True;self.debug_handle=self.process._handle
                self.api.DebugSetProcessKillOnExit(False)
            else:
                # A disappearing startup process or denied debugger attachment must not release its profile early.
                self.attach_failed.add(pid);self.events.append({'pid':pid,'debug_attach_error':ctypes.get_last_error()});self.save()
        if result is not None:self._detach();self.save()
        return result
    def terminate(self):self.process.terminate()
    def close(self):
        self._detach()
        close=getattr(self.process,'close',None)
        if callable(close):close()
    def wait(self,timeout=None):
        deadline=time.monotonic()+timeout if timeout is not None else float('inf')
        while self.poll() is None:
            if time.monotonic()>deadline:raise subprocess.TimeoutExpired(self.process.args,timeout)
            time.sleep(.01)
        self.close_handles();self.save();return self.returncode
    def close_handles(self):
        for handle in set(self.handles):
            if handle not in (self.debug_handle,getattr(self.process,'_handle',None)):self.api.CloseHandle(handle)
        self.handles=[]
