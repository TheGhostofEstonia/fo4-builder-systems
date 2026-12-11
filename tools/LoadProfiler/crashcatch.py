"""Crash catcher for Fallout4.exe: attaches as a debugger (no admin, no install) and records what kills the game.

Plugins here install unhandled-exception filters that end the process without a Windows Error Reporting event, and no
crash logger supports this runtime. A debugger sees the exception before any of them.

It waits for the process (optionally launching f4se_loader), attaches once a log line shows the main menu, then:
- first-chance access violations and other fatal codes: one report each (registers, stack walk, stack scan), passed on
  to the game, which may handle them (capped);
- second-chance (unhandled) exceptions: full report plus a minidump, then the game is let die;
- OutputDebugString text goes to debug_output.txt.
Detaching never kills the game (DebugSetProcessKillOnExit FALSE).

usage: crashcatch.py --out DIR [--launch EXE | --pid N] [--name Fallout4.exe] [--attach-file F --attach-text T] [--seconds S]
                     [--wait-start S]
Normal launch (Vortex/F4SE) with the catcher waiting: --wait-start 3600 --attach-file "<F4SE logs>/po3_SpellPerkItemDistributorF4.log"
--attach-text "MAIN MENU DISTRIBUTION"
"""
import argparse, ctypes, ctypes.wintypes as wt, datetime, os, struct, subprocess, sys, time

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
dbg = ctypes.WinDLL(os.path.join(os.environ["SystemRoot"], "System32", "dbghelp.dll"), use_last_error=True)

GAME = r"D:\SteamLibrary\steamapps\common\Fallout 4"
FATAL = {0xC0000005: "ACCESS_VIOLATION", 0xC000001D: "ILLEGAL_INSTRUCTION", 0xC0000094: "INT_DIVIDE_BY_ZERO",
         0xC00000FD: "STACK_OVERFLOW", 0xC0000409: "STACK_BUFFER_OVERRUN/FAST_FAIL", 0xC0000374: "HEAP_CORRUPTION",
         0xC0000096: "PRIVILEGED_INSTRUCTION", 0xC0000006: "IN_PAGE_ERROR", 0x80000002: "DATATYPE_MISALIGNMENT",
         0xC0000025: "NONCONTINUABLE", 0xC0000026: "INVALID_DISPOSITION", 0xC000008C: "ARRAY_BOUNDS",
         0xC0000420: "ASSERTION_FAILURE", 0xE06D7363: "C++ exception"}
DBG_CONTINUE, DBG_NOT_HANDLED = 0x00010002, 0x80010001
CONTEXT_ALL = 0x10001F
MACHINE_AMD64 = 0x8664
REGS = ["rax", "rcx", "rdx", "rbx", "rsp", "rbp", "rsi", "rdi", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15"]


class ADDRESS64(ctypes.Structure):
    _fields_ = [("Offset", ctypes.c_uint64), ("Segment", ctypes.c_uint16), ("Mode", ctypes.c_int)]


class STACKFRAME64(ctypes.Structure):
    _fields_ = [("AddrPC", ADDRESS64), ("AddrReturn", ADDRESS64), ("AddrFrame", ADDRESS64), ("AddrStack", ADDRESS64),
                ("AddrBStore", ADDRESS64), ("FuncTableEntry", ctypes.c_void_p), ("Params", ctypes.c_uint64 * 4),
                ("Far", ctypes.c_int), ("Virtual", ctypes.c_int), ("Reserved", ctypes.c_uint64 * 3),
                ("KdHelp", ctypes.c_byte * 160)]


class SYMBOL_INFOW(ctypes.Structure):
    _fields_ = [("SizeOfStruct", wt.ULONG), ("TypeIndex", wt.ULONG), ("Reserved", ctypes.c_uint64 * 2), ("Index", wt.ULONG),
                ("Size", wt.ULONG), ("ModBase", ctypes.c_uint64), ("Flags", wt.ULONG), ("Value", ctypes.c_uint64),
                ("Address", ctypes.c_uint64), ("Register", wt.ULONG), ("Scope", wt.ULONG), ("Tag", wt.ULONG),
                ("NameLen", wt.ULONG), ("MaxNameLen", wt.ULONG), ("Name", wt.WCHAR * 512)]


class IMAGEHLP_LINEW64(ctypes.Structure):
    _fields_ = [("SizeOfStruct", wt.DWORD), ("Key", ctypes.c_void_p), ("LineNumber", wt.DWORD),
                ("FileName", ctypes.c_wchar_p), ("Address", ctypes.c_uint64)]


class MODULEINFO(ctypes.Structure):
    _fields_ = [("lpBaseOfDll", ctypes.c_void_p), ("SizeOfImage", wt.DWORD), ("EntryPoint", ctypes.c_void_p)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD), ("szExeFile", wt.WCHAR * 260)]


class MINIDUMP_EXCEPTION_INFORMATION(ctypes.Structure):
    _pack_ = 4  # dbghelp.h declares the minidump structs under pshpack4
    _fields_ = [("ThreadId", wt.DWORD), ("ExceptionPointers", ctypes.c_void_p), ("ClientPointers", wt.BOOL)]


k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.OpenThread.restype = wt.HANDLE
k32.CreateFileW.restype = wt.HANDLE
k32.CreateFileW.argtypes = [ctypes.c_wchar_p, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
k32.WaitForDebugEvent.argtypes = [ctypes.c_void_p, wt.DWORD]
k32.ContinueDebugEvent.argtypes = [wt.DWORD, wt.DWORD, wt.DWORD]
k32.GetThreadContext.argtypes = [wt.HANDLE, ctypes.c_void_p]
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.CloseHandle.argtypes = [wt.HANDLE]
dbg.SymInitializeW.argtypes = [wt.HANDLE, ctypes.c_wchar_p, wt.BOOL]
dbg.SymRefreshModuleList.argtypes = [wt.HANDLE]
dbg.SymSetOptions.argtypes = [wt.DWORD]
dbg.SymFromAddrW.argtypes = [wt.HANDLE, ctypes.c_uint64, ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(SYMBOL_INFOW)]
dbg.SymGetLineFromAddrW64.argtypes = [wt.HANDLE, ctypes.c_uint64, ctypes.POINTER(wt.DWORD), ctypes.POINTER(IMAGEHLP_LINEW64)]
dbg.StackWalk64.argtypes = [wt.DWORD, wt.HANDLE, wt.HANDLE, ctypes.POINTER(STACKFRAME64), ctypes.c_void_p,
                            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
dbg.MiniDumpWriteDump.argtypes = [wt.HANDLE, wt.DWORD, wt.HANDLE, wt.DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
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


class Target:
    def __init__(self, hproc, pid, out):
        self.h, self.pid, self.out = hproc, pid, out
        self.threads, self.mods, self.mods_dirty = {}, [], True
        dbg.SymSetOptions(0x2 | 0x4 | 0x10 | 0x200)  # UNDNAME | DEFERRED_LOADS | LOAD_LINES | FAIL_CRITICAL_ERRORS
        plugins = os.path.join(GAME, r"Data\F4SE\Plugins")
        dbg.SymInitializeW(hproc, "%s;%s" % (plugins, GAME), False)

    def read(self, addr, n):
        buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)):
            return buf.raw[:got.value] if got.value else None
        return buf.raw[:got.value]

    def modules(self):
        if self.mods_dirty:
            arr = (ctypes.c_void_p * 4096)(); need = wt.DWORD()
            psapi.EnumProcessModulesEx(self.h, arr, ctypes.sizeof(arr), ctypes.byref(need), 3)
            mods = []
            for i in range(min(need.value // 8, 4096)):
                mi = MODULEINFO(); name = ctypes.create_unicode_buffer(520)
                psapi.GetModuleInformation(self.h, ctypes.c_void_p(arr[i]), ctypes.byref(mi), ctypes.sizeof(mi))
                psapi.GetModuleFileNameExW(self.h, ctypes.c_void_p(arr[i]), name, 520)
                mods.append((mi.lpBaseOfDll or 0, mi.SizeOfImage, name.value))
            self.mods = sorted(mods)
            dbg.SymRefreshModuleList(self.h)
            self.mods_dirty = False
        return self.mods

    def where(self, addr):
        for base, size, path in self.modules():
            if base <= addr < base + size:
                return os.path.basename(path), addr - base
        return None, None

    def name(self, addr):
        mod, rva = self.where(addr)
        if mod is None:
            return "%016X" % addr
        s = "%s+%X" % (mod, rva)
        if mod.lower() != "fallout4.exe":  # the exe has no symbols; exports would mislabel it
            si = SYMBOL_INFOW(); si.SizeOfStruct = 88; si.MaxNameLen = 511; disp = ctypes.c_uint64()
            if dbg.SymFromAddrW(self.h, addr, ctypes.byref(disp), ctypes.byref(si)):
                s += "  %s+0x%X" % (si.Name, disp.value)
                ln = IMAGEHLP_LINEW64(); ln.SizeOfStruct = ctypes.sizeof(ln); d2 = wt.DWORD()
                if dbg.SymGetLineFromAddrW64(self.h, addr, ctypes.byref(d2), ctypes.byref(ln)):
                    s += "  [%s:%d]" % (ln.FileName, ln.LineNumber)
        return s

    def context(self, tid):
        h = self.threads.get(tid) or k32.OpenThread(0x1FFFFF, False, tid)
        buf = ctypes.create_string_buffer(1232 + 16)
        addr = (ctypes.addressof(buf) + 15) & ~15
        struct.pack_into("<I", (ctypes.c_char * 1232).from_address(addr), 0x30, CONTEXT_ALL)
        if not h or not k32.GetThreadContext(h, ctypes.c_void_p(addr)):
            return None, None, None
        raw = bytes((ctypes.c_char * 1232).from_address(addr))
        return h, (buf, addr), raw

    def report(self, f, tid, code, flags, ex_addr, params, first):
        kind = FATAL.get(code, "exception")
        f.write("=" * 100 + "\n%s  thread %d  %s chance  code %08X %s  flags %X\n" % (
            datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3], tid, "first" if first else "SECOND",
            code, kind, flags))
        f.write("at %s\n" % self.name(ex_addr))
        if code == 0xC0000005 and len(params) >= 2:
            f.write("  %s address %016X\n" % ({0: "read", 1: "write", 8: "execute (DEP)"}.get(params[0], "op %d" % params[0]), params[1]))
        elif params:
            f.write("  params %s\n" % " ".join("%X" % p for p in params))
        h, ctxbuf, raw = self.context(tid)
        if raw is None:
            f.write("  (no thread context)\n"); return None
        regs = struct.unpack_from("<16Q", raw, 0x78); rip = struct.unpack_from("<Q", raw, 0xF8)[0]
        for i in range(0, 16, 4):
            f.write("  " + "  ".join("%-3s %016X" % (REGS[j], regs[j]) for j in range(i, i + 4)) + "\n")
        f.write("  rip %016X\n" % rip)
        f.write("registers that point into modules:\n")
        for nm, v in zip(REGS, regs):
            mod, _ = self.where(v)
            if mod:
                f.write("  %-3s %s\n" % (nm, self.name(v)))
        code_bytes = self.read(rip - 16, 48)
        if code_bytes:
            f.write("bytes at rip-16: %s\n" % code_bytes.hex(" "))
        f.write("stack walk (leaf first):\n")
        sf = STACKFRAME64()
        sf.AddrPC.Offset, sf.AddrPC.Mode = rip, 3
        sf.AddrStack.Offset, sf.AddrStack.Mode = regs[4], 3
        sf.AddrFrame.Offset, sf.AddrFrame.Mode = regs[5], 3
        walk = bytearray(raw)  # StackWalk64 rewrites the context; keep the original for the dump
        wbuf = ctypes.create_string_buffer(len(walk) + 16); waddr = (ctypes.addressof(wbuf) + 15) & ~15
        ctypes.memmove(waddr, bytes(walk), len(walk))
        for i in range(64):
            if not dbg.StackWalk64(MACHINE_AMD64, self.h, h, ctypes.byref(sf), ctypes.c_void_p(waddr), None,
                                   ctypes.c_void_p(FTA), ctypes.c_void_p(GMB), None) or sf.AddrPC.Offset == 0:
                break
            f.write("  %2d %s\n" % (i, self.name(sf.AddrPC.Offset)))
        f.write("stack scan (module addresses on the stack, rsp upward, first 96):\n")
        stack = self.read(regs[4], 0x2000) or b""
        hits = 0
        for off in range(0, len(stack) - 7, 8):
            v = struct.unpack_from("<Q", stack, off)[0]
            mod, _ = self.where(v)
            if mod:
                f.write("  [rsp+%04X] %s\n" % (off, self.name(v))); hits += 1
                if hits >= 96: break
        f.flush()
        return ctxbuf

    def minidump(self, tid, code, flags, ex_addr, params, ctxbuf, path):
        rec = ctypes.create_string_buffer(152)
        struct.pack_into("<IIQQI", rec, 0, code, flags, 0, ex_addr, len(params))
        for i, p in enumerate(params[:15]):
            struct.pack_into("<Q", rec, 32 + 8 * i, p)
        ptrs = (ctypes.c_void_p * 2)(ctypes.addressof(rec), ctxbuf[1] if ctxbuf else None)
        mei = MINIDUMP_EXCEPTION_INFORMATION(tid, ctypes.addressof(ptrs), False)
        # Richest first: DataSegs | IndirectlyReferencedMemory | ProcessThreadData | ThreadInfo | UnloadedModules | HandleData.
        # Some of those fail with ERROR_PARTIAL_COPY on a process stopped at an exception; fall back to smaller dumps.
        for kind, info in ((0x1 | 0x40 | 0x100 | 0x1000 | 0x20 | 0x4, True), (0x40 | 0x20, True), (0, True), (0, False)):
            hf = k32.CreateFileW(path, 0x40000000, 0, None, 2, 0x80, None)
            ok = dbg.MiniDumpWriteDump(self.h, self.pid, hf, kind, ctypes.byref(mei) if info else None, None, None)
            err = ctypes.get_last_error()
            k32.CloseHandle(hf)
            if ok:
                return True, "type %X%s" % (kind, "" if info else ", no exception record")
        return False, "error %X" % (err & 0xFFFFFFFF)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True); ap.add_argument("--name", default="Fallout4.exe"); ap.add_argument("--launch")
    ap.add_argument("--attach-file"); ap.add_argument("--attach-text"); ap.add_argument("--seconds", type=float, default=7200)
    ap.add_argument("--max-first", type=int, default=40); ap.add_argument("--pid", type=int)
    ap.add_argument("--wait-start", type=float, default=180, help="seconds to wait for the game to start")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    log = open(os.path.join(a.out, "crashcatch.txt"), "a", encoding="utf-8")
    def say(msg):
        line = "%s %s" % (datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3], msg)
        print(line, flush=True); log.write(line + "\n"); log.flush()
    t0 = time.time()
    if a.launch:
        subprocess.Popen([a.launch], cwd=os.path.dirname(a.launch))
    pid = a.pid
    while pid is None:
        pid = find_pid(a.name)
        if pid is None:
            if time.time() - t0 > a.wait_start: sys.exit("target never started")
            time.sleep(0.2)
    say("found %s pid %d" % (a.name, pid))
    if a.attach_file:
        while True:
            if (os.path.exists(a.attach_file) and os.path.getmtime(a.attach_file) > t0 - 5
                    and a.attach_text in open(a.attach_file, encoding="utf-8", errors="replace").read()):
                break
            if find_pid(a.name) != pid: sys.exit("target exited before attach")
            time.sleep(0.5)
    if not k32.DebugActiveProcess(pid):
        sys.exit("DebugActiveProcess failed: %d" % ctypes.get_last_error())
    k32.DebugSetProcessKillOnExit(False)
    say("attached")
    ev = ctypes.create_string_buffer(256)
    tgt = None; first_count = 0; counts = {}; attach_bp = True
    dbgout = open(os.path.join(a.out, "debug_output.txt"), "a", encoding="utf-8", errors="replace")
    reports = open(os.path.join(a.out, "exceptions.txt"), "a", encoding="utf-8")
    deadline = time.time() + a.seconds
    while time.time() < deadline:
        if not k32.WaitForDebugEvent(ev, 1000):
            continue
        code, epid, tid = struct.unpack_from("<III", ev, 0)
        cont = DBG_CONTINUE
        if code == 3:  # CREATE_PROCESS
            hfile, hproc, hthread = struct.unpack_from("<QQQ", ev, 16)
            if hfile: k32.CloseHandle(hfile)
            tgt = Target(hproc, pid, a.out); tgt.threads[tid] = hthread
        elif code == 2:  # CREATE_THREAD
            if tgt: tgt.threads[tid] = struct.unpack_from("<Q", ev, 16)[0]
        elif code == 4:  # EXIT_THREAD
            if tgt: tgt.threads.pop(tid, None)
        elif code == 6:  # LOAD_DLL
            hfile = struct.unpack_from("<Q", ev, 16)[0]
            if hfile: k32.CloseHandle(hfile)
            if tgt: tgt.mods_dirty = True
        elif code == 7:
            if tgt: tgt.mods_dirty = True
        elif code == 8:  # OUTPUT_DEBUG_STRING
            ptr, uni, n = struct.unpack_from("<QHH", ev, 16)
            raw = tgt.read(ptr, n * (2 if uni else 1)) if tgt else None
            if raw:
                txt = raw.decode("utf-16-le" if uni else "mbcs", "replace").rstrip("\0")
                dbgout.write("%s [%d] %s\n" % (datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3], tid, txt.rstrip()))
                dbgout.flush()
        elif code == 5:  # EXIT_PROCESS
            say("process exited, code %08X" % (struct.unpack_from("<I", ev, 16)[0]))
            k32.ContinueDebugEvent(epid, tid, DBG_CONTINUE)
            break
        elif code == 1:  # EXCEPTION
            ecode, eflags, _, eaddr, nparams = struct.unpack_from("<IIQQI", ev, 16)
            params = list(struct.unpack_from("<%dQ" % min(nparams, 15), ev, 48)) if nparams else []
            first = struct.unpack_from("<I", ev, 168)[0] != 0
            if attach_bp and ecode == 0x80000003:
                attach_bp = False  # the breakpoint the system raises on attach
            elif ecode == 0x406D1388:
                counts[ecode] = counts.get(ecode, 0) + 1  # SetThreadName: raised for debuggers, which must swallow it
            elif first:
                counts[ecode] = counts.get(ecode, 0) + 1
                cont = DBG_NOT_HANDLED
                if ecode in FATAL and ecode != 0xE06D7363:
                    first_count += 1
                    if first_count <= a.max_first:
                        tgt.modules()
                        tgt.report(reports, tid, ecode, eflags, eaddr, params, True)
                        say("first-chance %08X at %s (report %d)" % (ecode, tgt.name(eaddr), first_count))
                elif ecode == 0xE06D7363 and counts[ecode] <= 20:
                    say("first-chance C++ exception at %s" % tgt.name(eaddr))
            else:
                cont = DBG_NOT_HANDLED
                tgt.modules(); tgt.mods_dirty = True; tgt.modules()
                ctxbuf = tgt.report(reports, tid, ecode, eflags, eaddr, params, False)
                path = os.path.join(a.out, "crash_%s.dmp" % datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
                ok, err = tgt.minidump(tid, ecode, eflags, eaddr, params, ctxbuf, path)
                say("SECOND-CHANCE %08X at %s; minidump %s (%s %s)" % (ecode, tgt.name(eaddr), path, "ok" if ok else "failed", err))
                reports.write("modules:\n" + "".join("  %016X %08X %s\n" % m for m in tgt.modules()))
                reports.flush()
        k32.ContinueDebugEvent(epid, tid, cont)
    else:
        k32.DebugActiveProcessStop(pid)
        say("time limit reached; detached")
    say("exception counts: %s" % ", ".join("%08X=%d" % kv for kv in sorted(counts.items())))


if __name__ == "__main__":
    main()
