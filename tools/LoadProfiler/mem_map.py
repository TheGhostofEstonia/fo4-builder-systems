"""Read-only map of Fallout4.exe's committed memory: by type, by size class, and the largest private
allocations, with how much of each is resident in the working set.

usage: mem_map.py [--wait-loaded] [--out FILE.json] [--name EXE]
  --wait-loaded  wait for CERemake's next "after load" line in loads.txt before taking the snapshot
Allocations are grouped by allocation base (one VirtualAlloc/MapViewOfFile each). Image regions are
named by module. Residency comes from QueryWorkingSetEx, one call per page batch.
"""
import ctypes, ctypes.wintypes as wt, json, os, sys, time, collections

LOADS = r"D:\SteamLibrary\steamapps\common\Fallout 4\CERemake\loads.txt"
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
k32.VirtualQueryEx.restype = ctypes.c_size_t
psapi.GetMappedFileNameW.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.LPWSTR, wt.DWORD]
psapi.QueryWorkingSetEx.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD]

MEM_COMMIT, MEM_PRIVATE, MEM_MAPPED, MEM_IMAGE = 0x1000, 0x20000, 0x40000, 0x1000000
PAGE = 4096


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p), ("AllocationProtect", wt.DWORD),
                ("PartitionId", wt.WORD), ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]


class WSEX(ctypes.Structure):
    _fields_ = [("VirtualAddress", ctypes.c_void_p), ("VirtualAttributes", ctypes.c_size_t)]


def find_pid(name="fallout4.exe"):
    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                    ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    snap = k32.CreateToolhelp32Snapshot(2, 0)
    e = PE(dwSize=ctypes.sizeof(PE))
    ok, pid = k32.Process32FirstW(snap, ctypes.byref(e)), None
    while ok:
        if e.szExeFile.lower() == name:
            pid = e.th32ProcessID
        ok = k32.Process32NextW(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    return pid


def resident_bytes(h, base, size):
    """Bytes of [base, base+size) in the working set."""
    pages = size // PAGE
    total = 0
    for start in range(0, pages, 65536):
        n = min(65536, pages - start)
        arr = (WSEX * n)()
        for i in range(n):
            arr[i].VirtualAddress = base + (start + i) * PAGE
        if psapi.QueryWorkingSetEx(h, arr, ctypes.sizeof(arr)):
            total += sum(1 for a in arr if a.VirtualAttributes & 1) * PAGE
    return total


def snapshot(pid):
    h = k32.OpenProcess(0x0410, False, pid)
    if not h:
        raise OSError(ctypes.get_last_error(), "OpenProcess")
    allocs = collections.OrderedDict()   # allocation base -> info
    addr, mbi = 0, MBI()
    while k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        size = mbi.RegionSize
        if mbi.State == MEM_COMMIT:
            base = mbi.AllocationBase or 0
            a = allocs.setdefault(base, {"base": base, "type": mbi.Type, "committed": 0, "regions": [], "name": ""})
            a["committed"] += size
            a["regions"].append((mbi.BaseAddress or 0, size, mbi.Protect))
        addr = (mbi.BaseAddress or 0) + size
        if addr >= 0x7FFFFFFF0000:
            break
    buf = ctypes.create_unicode_buffer(520)
    for a in allocs.values():
        if a["type"] in (MEM_IMAGE, MEM_MAPPED) and psapi.GetMappedFileNameW(h, ctypes.c_void_p(a["base"]), buf, 520):
            a["name"] = os.path.basename(buf.value)
        a["resident"] = sum(resident_bytes(h, b, s) for b, s, _ in a["regions"])
    k32.CloseHandle(h)
    return list(allocs.values())


def summarize(allocs):
    mb = lambda b: round(b / 2**20)
    kinds = {MEM_PRIVATE: "private", MEM_MAPPED: "mapped", MEM_IMAGE: "image"}
    by_type = collections.defaultdict(lambda: [0, 0, 0])
    for a in allocs:
        t = by_type[kinds.get(a["type"], hex(a["type"]))]
        t[0] += a["committed"]; t[1] += a["resident"]; t[2] += 1
    classes = [(0, 1 << 20), (1 << 20, 16 << 20), (16 << 20, 128 << 20), (128 << 20, 1 << 40)]
    by_class = []
    priv = [a for a in allocs if a["type"] == MEM_PRIVATE]
    for lo, hi in classes:
        sel = [a for a in priv if lo <= a["committed"] < hi]
        by_class.append({"size": f"{mb(lo)}-{mb(hi)} MB", "count": len(sel), "committed_mb": mb(sum(a["committed"] for a in sel)),
                         "resident_mb": mb(sum(a["resident"] for a in sel))})
    top = sorted(priv, key=lambda a: -a["committed"])[:25]
    mapped = sorted([a for a in allocs if a["type"] == MEM_MAPPED], key=lambda a: -a["committed"])[:10]
    images = sorted([a for a in allocs if a["type"] == MEM_IMAGE], key=lambda a: -a["committed"])[:12]
    row = lambda a: {"base": hex(a["base"]), "name": a["name"], "committed_mb": mb(a["committed"]), "resident_mb": mb(a["resident"]),
                     "regions": len(a["regions"]), "protect": sorted({hex(p) for _, _, p in a["regions"]})[:3]}
    return {"time": time.strftime("%H:%M:%S"),
            "by_type": {k: {"committed_mb": mb(v[0]), "resident_mb": mb(v[1]), "allocations": v[2]} for k, v in by_type.items()},
            "private_by_size": by_class, "largest_private": [row(a) for a in top],
            "largest_mapped": [row(a) for a in mapped], "largest_images": [row(a) for a in images]}


def main():
    args = sys.argv[1:]
    if "--wait-loaded" in args:
        start_count = None
        end = time.time() + 300
        while time.time() < end:
            try:
                n = open(LOADS, encoding="utf-8", errors="replace").read().count("after load")
            except OSError:
                n = 0
            if start_count is None:
                start_count = n
            elif n > start_count:
                break
            time.sleep(0.5)
    pid = find_pid(args[args.index("--name") + 1].lower() if "--name" in args else "fallout4.exe")
    if not pid:
        sys.exit("process not running")
    result = summarize(snapshot(pid))
    text = json.dumps(result, indent=1)
    if "--out" in args:
        open(args[args.index("--out") + 1], "w", encoding="utf-8").write(text)
    print(text)


if __name__ == "__main__":
    main()
