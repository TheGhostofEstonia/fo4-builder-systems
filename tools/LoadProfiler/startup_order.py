"""When the renderer/upscaler setup and the data loader run during startup, from a stacksampler run.

usage: startup_order.py RUN_DIR
Per second of the run: samples of the thread that ran D3D/NVAPI/Streamline code (device setup), and
samples of the data loader thread (stacks through InitGameDataThread +C41840), with how many of the
loader's samples were running rather than waiting.
"""
import bisect, collections, json, os, sys

run = sys.argv[1]
meta = json.load(open(os.path.join(run, "meta.json")))
mods = sorted((m["base"], m["base"] + m["size"], os.path.basename(m["path"]).lower()) for m in meta["modules"])
bases = [m[0] for m in mods]
exe = meta["image_base"]
LOADER = (exe + 0x2E8000, exe + 0x2F0000)   # TESDataHandler plugin loading (+2E8020 and the functions it calls)
DEVICE = ("d3d11.dll", "d3d12.dll", "d3d12core.dll", "nvapi64.dll", "sl.interposer.dll", "sl.common.dll", "_nvngx.dll", "nvwgf2umx.dll", "upscaling.dll")
WAITS = ("ZwWait", "ZwDelay")


def module(addr):
    i = bisect.bisect_right(bases, addr) - 1
    return mods[i][2] if i >= 0 and addr < mods[i][1] else "?"


ntdll = next(m for m in mods if m[2] == "ntdll.dll")
per_sec = collections.defaultdict(lambda: collections.Counter())
hits = collections.Counter()
rows = []
with open(os.path.join(run, "samples.tsv")) as f:
    for line in f:
        t, tid, stack = line.rstrip("\n").split("\t")
        addrs = [int(a, 16) for a in stack.split(",") if a]
        rows.append((float(t), int(tid), addrs))
        if any(LOADER[0] <= a < LOADER[1] for a in addrs):
            hits[int(tid)] += 1
loader_tid = hits.most_common(1)[0][0] if hits else None
for t, tid, addrs in rows:
    sec = int(t // 1000)
    names = {module(a) for a in addrs}
    if tid == loader_tid:
        per_sec[sec]["loader"] += 1
        # A leaf in ntdll with a wait/delay syscall stub: approximated as ntdll leaf.
        if module(addrs[0]) != "ntdll.dll":
            per_sec[sec]["loader_running"] += 1
    elif names & set(DEVICE):
        per_sec[sec]["device_setup"] += 1
print(f"loader thread {loader_tid}; launch at {meta['launch_wall'] - meta['t0_wall']:+.1f} s; stop {meta['stop_t']:.1f} s ({meta['stopped_by']})")
print("sec  device_setup  loader  loader_running")
for sec in sorted(per_sec):
    c = per_sec[sec]
    print(f"{sec:3d}  {c['device_setup']:12d}  {c['loader']:6d}  {c['loader_running']:14d}")
