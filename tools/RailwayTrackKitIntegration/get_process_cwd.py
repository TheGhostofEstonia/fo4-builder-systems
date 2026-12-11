"""Read a known 64-bit process's working directory for path diagnostics."""
import ctypes as c,struct,sys
from ctypes import wintypes as w
k=c.WinDLL('kernel32',use_last_error=True);nt=c.WinDLL('ntdll')
k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];k.OpenProcess.restype=w.HANDLE
k.ReadProcessMemory.argtypes=[w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t)]
h=k.OpenProcess(0x410,False,int(sys.argv[1]));assert h,c.get_last_error()
try:
 info=(c.c_byte*48)();size=w.ULONG()
 nt.NtQueryInformationProcess.argtypes=[w.HANDLE,c.c_uint,c.c_void_p,c.c_ulong,c.POINTER(w.ULONG)]
 assert nt.NtQueryInformationProcess(h,0,info,48,c.byref(size))==0
 peb=struct.unpack_from('<Q',bytes(info),8)[0]
 def read(addr,n):
  b=c.create_string_buffer(n);got=c.c_size_t();assert k.ReadProcessMemory(h,addr,b,n,c.byref(got));return b.raw
 pp=struct.unpack('<Q',read(peb+0x20,8))[0]
 s=read(pp+0x38,16);length=struct.unpack_from('<H',s)[0];buf=struct.unpack_from('<Q',s,8)[0]
 print(read(buf,length).decode('utf-16le'))
finally:k.CloseHandle(h)
