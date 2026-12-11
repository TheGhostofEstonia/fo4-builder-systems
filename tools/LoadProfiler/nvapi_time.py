"""Time NVAPI start-up steps outside the game (read-only: nothing is saved to the driver profile database)."""
import ctypes, time
t = time.perf_counter()
nv = ctypes.WinDLL("nvapi64.dll")
print("load nvapi64.dll: %.3f s" % (time.perf_counter() - t))
qi = nv.nvapi_QueryInterface
qi.restype = ctypes.c_void_p
qi.argtypes = [ctypes.c_uint32]
def fn(id_, *args):
    return ctypes.WINFUNCTYPE(ctypes.c_int, *args)(qi(id_))
Initialize = fn(0x0150E828)
CreateSession = fn(0x0694D52E, ctypes.POINTER(ctypes.c_void_p))
LoadSettings = fn(0x375DBD6B, ctypes.c_void_p)
DestroySession = fn(0xDAD9CFF8, ctypes.c_void_p)
for step in range(2):
    t = time.perf_counter(); r = Initialize(); print("NvAPI_Initialize: %.3f s (status %d)" % (time.perf_counter() - t, r))
    s = ctypes.c_void_p()
    t = time.perf_counter(); r = CreateSession(ctypes.byref(s)); print("DRS_CreateSession: %.3f s (status %d)" % (time.perf_counter() - t, r))
    t = time.perf_counter(); r = LoadSettings(s); print("DRS_LoadSettings: %.3f s (status %d)" % (time.perf_counter() - t, r))
    t = time.perf_counter(); r = DestroySession(s); print("DRS_DestroySession: %.3f s (status %d)" % (time.perf_counter() - t, r))
