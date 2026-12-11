"""Sampling profiler for a running Windows x64 process (no admin, no symbols needed).

Every few ms it suspends the busiest threads of the target, walks their stacks with dbghelp's StackWalk64 (x64 unwind data
from each module's .pdata), and resumes them. Output: one line per sample, "t_ms<TAB>tid<TAB>hexaddr,hexaddr,..." (leaf
first) plus a modules.json written at the end. Optionally dumps the main image from memory for static analysis.

usage: stacksampler.py --out DIR (--pid N | --name Fallout4.exe [--launch EXE]) [--seconds S] [--stop-file F --stop-text T]
                       [--dump-image]
"""
import argparse, ctypes, ctypes.wintypes as wt, json, os, struct, subprocess, sys, time

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
dbg = ctypes.WinDLL(os.path.join(os.environ["SystemRoot"], "System32", "dbghelp.dll"), use_last_error=True)
winmm = ctypes.WinDLL("winmm")

PROCESS_ALL = 0x0400 | 0x0010 | 0x0008 | 0x0020  # QUERY_INFORMATION | VM_READ | VM_OPERATION | VM_WRITE (dbghelp wants read)
THREAD_ACCESS = 0x0002 | 0x0008 | 0x0040 | 0x0800  # SUSPEND_RESUME | GET_CONTEXT | QUERY_INFORMATION | QUERY_LIMITED
CONTEXT_FULL = 0x10000B
MACHINE_AMD64 = 0x8664


class ADDRESS64(ctypes.Structure):
    _fields_ = [("Offset", ctypes.c_uint64), ("Segment", ctypes.c_uint16), ("Mode", ctypes.c_int)]


class KDHELP64(ctypes.Structure):
    _fields_ = [("Thread", ctypes.c_uint64), ("ThCallbackStack", ctypes.c_uint32), ("ThCallbackBStore", ctypes.c_uint32),
                ("NextCallback", ctypes.c_uint32), ("FramePointer", ctypes.c_uint32), ("KiCallUserMode", ctypes.c_uint64),
                ("KeUserCallbackDispatcher", ctypes.c_uint64), ("SystemRangeStart", ctypes.c_uint64),
                ("KiUserExceptionDispatcher", ctypes.c_uint64), ("StackBase", ctypes.c_uint64), ("StackLimit", ctypes.c_uint64),
                ("BuildVersion", ctypes.c_uint32), ("RetpolineStubFunctionTableSize", ctypes.c_uint32),
                ("RetpolineStubFunctionTable", ctypes.c_uint64), ("RetpolineStubOffset", ctypes.c_uint32),
                ("RetpolineStubSize", ctypes.c_uint32), ("Reserved0", ctypes.c_uint64 * 2)]


class STACKFRAME64(ctypes.Structure):
    _fields_ = [("AddrPC", ADDRESS64), ("AddrReturn", ADDRESS64), ("AddrFrame", ADDRESS64), ("AddrStack", ADDRESS64),
                ("AddrBStore", ADDRESS64), ("FuncTableEntry", ctypes.c_void_p), ("Params", ctypes.c_uint64 * 4),
                ("Far", ctypes.c_int), ("Virtual", ctypes.c_int), ("Reserved", ctypes.c_uint64 * 3), ("KdHelp", KDHELP64)]


class THREADENTRY32(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ThreadID", wt.DWORD), ("th32OwnerProcessID", wt.DWORD),
                ("tpBasePri", wt.LONG), ("tpDeltaPri", wt.LONG), ("dwFlags", wt.DWORD)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD), ("szExeFile", wt.WCHAR * 260)]


class MODULEINFO(ctypes.Structure):
    _fields_ = [("lpBaseOfDll", ctypes.c_void_p), ("SizeOfImage", wt.DWORD), ("EntryPoint", ctypes.c_void_p)]


k32.OpenProcess.restype = wt.HANDLE
k32.OpenThread.restype = wt.HANDLE
k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.SuspendThread.argtypes = [wt.HANDLE]; k32.ResumeThread.argtypes = [wt.HANDLE]
k32.GetThreadContext.argtypes = [wt.HANDLE, ctypes.c_void_p]
k32.GetThreadTimes.argtypes = [wt.HANDLE] + [ctypes.POINTER(ctypes.c_uint64)] * 4
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
dbg.SymInitialize.argtypes = [wt.HANDLE, ctypes.c_wchar_p, wt.BOOL]
dbg.SymRefreshModuleList.argtypes = [wt.HANDLE]
dbg.SymSetOptions.argtypes = [wt.DWORD]
dbg.StackWalk64.argtypes = [wt.DWORD, wt.HANDLE, wt.HANDLE, ctypes.POINTER(STACKFRAME64), ctypes.c_void_p,
                            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
FTA = ctypes.cast(dbg.SymFunctionTableAccess64, ctypes.c_void_p).value
GMB = ctypes.cast(dbg.SymGetModuleBase64, ctypes.c_void_p).value


def find_pid(name):
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    e = PROCESSENTRY32W(); e.dwSize = ctypes.sizeof(e)
    ok = k32.Process32FirstW(snap, ctypes.byref(e)); pid = None
    while ok:
        if e.szExeFile.lower() == name.lower():
            pid = e.th32ProcessID
        ok = k32.Process32NextW(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    return pid


def thread_ids(pid):
    snap = k32.CreateToolhelp32Snapshot(0x4, 0)
    e = THREADENTRY32(); e.dwSize = ctypes.sizeof(e); out = []
    ok = k32.Thread32First(snap, ctypes.byref(e))
    while ok:
        if e.th32OwnerProcessID == pid:
            out.append(e.th32ThreadID)
        ok = k32.Thread32Next(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    return out


def modules(hproc):
    arr = (ctypes.c_void_p * 2048)(); need = wt.DWORD()
    psapi.EnumProcessModulesEx(hproc, arr, ctypes.sizeof(arr), ctypes.byref(need), 3)
    out = []
    for i in range(min(need.value // 8, 2048)):
        mi = MODULEINFO(); name = ctypes.create_unicode_buffer(260)
        psapi.GetModuleInformation(hproc, ctypes.c_void_p(arr[i]), ctypes.byref(mi), ctypes.sizeof(mi))
        psapi.GetModuleFileNameExW(hproc, ctypes.c_void_p(arr[i]), name, 260)
        out.append({"base": mi.lpBaseOfDll, "size": mi.SizeOfImage, "path": name.value})
    return out


def dump_image(hproc, base, path):
    """Write the in-memory image of a module as a PE whose file layout equals its memory layout (loads in Ghidra)."""
    def read(addr, n):
        buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
        if not k32.ReadProcessMemory(hproc, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)):
            return b"\0" * n
        return buf.raw[:got.value] + b"\0" * (n - got.value)
    hdr = bytearray(read(base, 0x1000))
    pe = struct.unpack_from("<I", hdr, 0x3C)[0]
    nsec = struct.unpack_from("<H", hdr, pe + 6)[0]; optsz = struct.unpack_from("<H", hdr, pe + 20)[0]
    opt = pe + 24; size_image = struct.unpack_from("<I", hdr, opt + 56)[0]
    salign = struct.unpack_from("<I", hdr, opt + 32)[0]
    struct.pack_into("<I", hdr, opt + 36, salign)            # FileAlignment = SectionAlignment
    struct.pack_into("<Q", hdr, opt + 24, base)              # ImageBase = runtime base, so addresses match the samples
    sec = opt + optsz
    for i in range(nsec):
        o = sec + 40 * i
        va, vs = struct.unpack_from("<I", hdr, o + 12)[0], struct.unpack_from("<I", hdr, o + 8)[0]
        struct.pack_into("<I", hdr, o + 16, (vs + salign - 1) // salign * salign)  # SizeOfRawData
        struct.pack_into("<I", hdr, o + 20, va)                                     # PointerToRawData = VirtualAddress
    with open(path, "wb") as fh:
        fh.write(bytes(hdr))
        for off in range(0x1000, size_image, 0x10000):
            fh.write(read(base + off, min(0x10000, size_image - off)))
    return size_image


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True); ap.add_argument("--pid", type=int); ap.add_argument("--name")
    ap.add_argument("--launch"); ap.add_argument("--seconds", type=float, default=150)
    ap.add_argument("--stop-file"); ap.add_argument("--stop-text"); ap.add_argument("--dump-image", action="store_true")
    ap.add_argument("--max-depth", type=int, default=48); ap.add_argument("--threads", type=int, default=3)
    ap.add_argument("--min-busy", type=float, default=0.2, help="fraction of one core a thread must use to be sampled")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    t_launch = time.time()
    if a.launch:
        subprocess.Popen([a.launch], cwd=os.path.dirname(a.launch))
    pid = a.pid
    while pid is None:
        pid = find_pid(a.name)
        if pid is None:
            if time.time() - t_launch > 60: sys.exit("target never started")
            time.sleep(0.05)
    hproc = k32.OpenProcess(PROCESS_ALL, False, pid)
    if not hproc: sys.exit("OpenProcess failed %d" % ctypes.get_last_error())
    winmm.timeBeginPeriod(1)
    dbg.SymSetOptions(0x00000002 | 0x00000004)  # deferred loads, no prompts
    dbg.SymInitialize(hproc, None, True)
    stop_size = os.path.getsize(a.stop_file) if a.stop_file and os.path.exists(a.stop_file) else 0
    handles, cpu_prev, busy = {}, {}, []
    ctx_buf = ctypes.create_string_buffer(1232 + 16)
    ctx_addr = (ctypes.addressof(ctx_buf) + 15) & ~15
    out = open(os.path.join(a.out, "samples.tsv"), "w")
    meta = {"pid": pid, "t0_wall": time.time(), "launch_wall": t_launch}
    t0 = time.perf_counter(); last_pick = last_refresh = -1.0; n = 0; stopped_by = "timeout"
    dumped = False
    while True:
        now = time.perf_counter() - t0
        if now > a.seconds: break
        if k32.WaitForSingleObject(hproc, 0) == 0: stopped_by = "process exited"; break
        if now - last_refresh > 2.0:
            dbg.SymRefreshModuleList(hproc); last_refresh = now
            for tid in thread_ids(pid):
                if tid not in handles:
                    h = k32.OpenThread(THREAD_ACCESS, False, tid)
                    if h: handles[tid] = h
            # the game recreates its logs at launch: only a file written after we started counts, read from the top
            if a.stop_file and os.path.exists(a.stop_file) and os.path.getmtime(a.stop_file) > t_launch:
                with open(a.stop_file, encoding="utf-8", errors="replace") as fh:
                    tail = fh.read()
                if a.stop_text in tail:
                    stopped_by = "stop text seen at %.1fs" % now; meta["stop_t"] = now
                    if a.dump_image and not dumped:
                        main_mod = modules(hproc)[0]
                        meta["image_size"] = dump_image(hproc, main_mod["base"], os.path.join(a.out, "image_dump.bin"))
                        meta["image_base"] = main_mod["base"]; dumped = True
                    break
        if now - last_pick > 0.25:
            deltas = []
            for tid, h in list(handles.items()):
                c, e, kt, ut = (ctypes.c_uint64(), ctypes.c_uint64(), ctypes.c_uint64(), ctypes.c_uint64())
                if not k32.GetThreadTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
                    continue
                tot = kt.value + ut.value
                deltas.append((tot - cpu_prev.get(tid, tot), tid)); cpu_prev[tid] = tot
            span = (now - last_pick) * 1e7 if last_pick >= 0 else 1
            busy = [tid for d, tid in sorted(deltas, reverse=True)[:a.threads] if d >= a.min_busy * span]
            last_pick = now
        for tid in busy:
            h = handles.get(tid)
            if not h or k32.SuspendThread(h) == 0xFFFFFFFF: continue
            try:
                struct.pack_into("<I", (ctypes.c_char * 1248).from_address(ctx_addr), 0x30, CONTEXT_FULL)
                if not k32.GetThreadContext(h, ctypes.c_void_p(ctx_addr)): continue
                rip, rsp, rbp = struct.unpack_from("<QQQ", (ctypes.c_char * 1248).from_address(ctx_addr), 0xF8)[0], \
                    struct.unpack_from("<Q", (ctypes.c_char * 1248).from_address(ctx_addr), 0x98)[0], \
                    struct.unpack_from("<Q", (ctypes.c_char * 1248).from_address(ctx_addr), 0xA0)[0]
                sf = STACKFRAME64()
                sf.AddrPC.Offset, sf.AddrPC.Mode = rip, 3
                sf.AddrStack.Offset, sf.AddrStack.Mode = rsp, 3
                sf.AddrFrame.Offset, sf.AddrFrame.Mode = rbp, 3
                frames = []
                for _ in range(a.max_depth):
                    if not dbg.StackWalk64(MACHINE_AMD64, hproc, h, ctypes.byref(sf), ctypes.c_void_p(ctx_addr), None,
                                           ctypes.c_void_p(FTA), ctypes.c_void_p(GMB), None):
                        break
                    if sf.AddrPC.Offset == 0: break
                    frames.append(sf.AddrPC.Offset)
            finally:
                k32.ResumeThread(h)
            if frames:
                out.write("%.1f\t%d\t%s\n" % (now * 1000, tid, ",".join("%x" % f for f in frames))); n += 1
        time.sleep(0.002)
    meta["samples"] = n; meta["stopped_by"] = stopped_by; meta["modules"] = modules(hproc)
    out.close()
    json.dump(meta, open(os.path.join(a.out, "meta.json"), "w"), indent=1)
    winmm.timeEndPeriod(1)
    print("samples=%d stopped_by=%s modules=%d dumped=%s" % (n, stopped_by, len(meta["modules"]), dumped))


if __name__ == "__main__":
    main()
