"""Read-only snapshot of the engine's 64 KB archive read cache in a running Fallout4.exe (1.11.240).

usage: cache_stats.py [--wait] [--after-load] [--out FILE]
  --wait        wait for data ready (SPID's MAIN MENU DISTRIBUTION written after this script started)
  --after-load  also take a second snapshot once CERemake logs the next "after load" line
  --out FILE    append the JSON snapshots to FILE

The cache object is the static at +3422150 (returned by +1683580). Its slot table
(+1F8) has 16,384 entries probed from `block & 0x3FFF` with `i = 5i+1`; a slot is
empty (0), a tombstone (the value at +210) or an entry pointer (key: +48 file id,
+10 64 KB block). The lookup (+1682D90) stops only at an empty slot, so the probe
lengths below are what each hit and miss costs.
"""
import ctypes, ctypes.wintypes as wt, json, os, struct, sys, time

CACHE = 0x3422150
SLOTS, TOMB, HITS, MISSES = 0x1F8, 0x210, 0x1B8, 0x1C0
N = 0x4000
DOCS = os.path.join(os.environ["USERPROFILE"], "Documents", "My Games", "Fallout4")
SPID_LOG = os.path.join(DOCS, "F4SE", "po3_SpellPerkItemDistributorF4.log")
LOADS = r"D:\SteamLibrary\steamapps\common\Fallout 4\CERemake\loads.txt"

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]


def find_pid(name="Fallout4.exe"):
    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                    ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                    ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    snap = k32.CreateToolhelp32Snapshot(2, 0)
    entry = PE(dwSize=ctypes.sizeof(PE))
    ok = k32.Process32FirstW(snap, ctypes.byref(entry))
    pid = None
    while ok:
        if entry.szExeFile.lower() == name.lower():
            pid = entry.th32ProcessID
        ok = k32.Process32NextW(snap, ctypes.byref(entry))
    k32.CloseHandle(snap)
    return pid


class Proc:
    def __init__(self, pid):
        self.h = k32.OpenProcess(0x0410, False, pid)  # QUERY_INFORMATION | VM_READ
        if not self.h:
            raise OSError(ctypes.get_last_error(), "OpenProcess")
        mods = (ctypes.c_void_p * 1)()
        need = wt.DWORD()
        if not psapi.EnumProcessModulesEx(self.h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3):
            raise OSError(ctypes.get_last_error(), "EnumProcessModulesEx")
        self.base = mods[0]

    def read(self, addr, size):
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(got)) or got.value != size:
            raise OSError(ctypes.get_last_error(), f"ReadProcessMemory {addr:#x}")
        return buf.raw

    def q(self, addr):
        return struct.unpack("<Q", self.read(addr, 8))[0]


def probe_order(start):
    i = start & (N - 1)
    for _ in range(N):
        yield i
        i = (5 * i + 1) & (N - 1)


def snapshot(p):
    cache = p.base + CACHE
    table = p.q(cache + SLOTS)
    tomb = p.q(cache + TOMB)
    slots = struct.unpack(f"<{N}Q", p.read(table, N * 8))
    keys = {}
    for i, v in enumerate(slots):
        if v and v != tomb:
            raw = p.read(v, 0x50)
            keys[i] = (struct.unpack_from("<I", raw, 0x48)[0], struct.unpack_from("<Q", raw, 0x10)[0])
    empty = sum(1 for v in slots if v == 0)
    tombs = sum(1 for v in slots if v == tomb)
    # A miss for a key whose block starts at `start` scans until the first empty slot.
    def miss_cost(start):
        steps = live = 0
        for i in probe_order(start):
            steps += 1
            if slots[i] == 0:
                break
            if i in keys:
                live += 1
        return steps, live
    hit_steps = []
    for i, (fid, block) in keys.items():
        steps = 0
        for j in probe_order(block):
            steps += 1
            if j == i:
                break
        hit_steps.append(steps)
    blocks = [b for _, b in keys.values()]
    m0 = miss_cost(0)
    starts = sorted({b & (N - 1) for b in blocks} | {0, 1, 2, 7})
    miss_by_start = {s: miss_cost(s) for s in starts[:64]}
    return {
        "time": time.strftime("%H:%M:%S"),
        "hits": p.q(cache + HITS), "misses": p.q(cache + MISSES),
        "slots_live": len(keys), "slots_tomb": tombs, "slots_empty": empty,
        "live_block0": sum(1 for b in blocks if b == 0),
        "live_distinct_files": len({f for f, _ in keys.values()}),
        "hit_steps_mean": round(sum(hit_steps) / max(1, len(hit_steps)), 1), "hit_steps_max": max(hit_steps, default=0),
        "miss_block0_steps_live": m0,
        "miss_steps_mean_over_starts": round(sum(s for s, _ in miss_by_start.values()) / len(miss_by_start), 1),
    }


def wait_for(path, text, since, timeout=300):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if os.path.getmtime(path) >= since:
                with open(path, encoding="utf-8", errors="replace") as f:
                    if text in f.read():
                        return True
        except OSError:
            pass
        time.sleep(0.25)
    return False


def main():
    args = sys.argv[1:]
    out = args[args.index("--out") + 1] if "--out" in args else None
    started = time.time()
    if "--wait" in args and not wait_for(SPID_LOG, "MAIN MENU DISTRIBUTION", started):
        sys.exit("no data ready")
    pid = find_pid()
    if not pid:
        sys.exit("game not running")
    p = Proc(pid)
    loads_count = open(LOADS, encoding="utf-8", errors="replace").read().count("after load") if "--after-load" in args else 0
    snaps = [dict(snapshot(p), phase="data_ready")]
    print(json.dumps(snaps[-1]))
    if "--after-load" in args:
        end = time.time() + 180
        while time.time() < end:
            try:
                if open(LOADS, encoding="utf-8", errors="replace").read().count("after load") > loads_count:
                    break
            except OSError:
                pass
            time.sleep(0.25)
        snaps.append(dict(snapshot(p), phase="after_load"))
        print(json.dumps(snaps[-1]))
    if out:
        with open(out, "a", encoding="utf-8") as f:
            for s in snaps:
                f.write(json.dumps(s) + "\n")


if __name__ == "__main__":
    main()
