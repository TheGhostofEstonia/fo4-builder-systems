"""Aggregate stacksampler output into per-phase hot-function tables for Fallout4.exe.

Functions come from the exe's .pdata (RUNTIME_FUNCTION ranges); names from F4SE 0.7.9's hardcoded 1.11.240 offsets.
usage: analyze_profile.py PROFILE_DIR EXE F4SE_NAMES_TSV [phase boundaries as name=wallclock HH:MM:SS.mmm ...]
"""
import bisect, collections, datetime, json, os, struct, sys

prof, exe, names_tsv = sys.argv[1:4]
marks = [m.split("=", 1) for m in sys.argv[4:]]
meta = json.load(open(os.path.join(prof, "meta.json")))
mods = sorted(meta["modules"], key=lambda m: m["base"])
bases = [m["base"] for m in mods]
main = next(m for m in mods if m["path"].lower().endswith("fallout4.exe"))

# .pdata -> function start/end RVAs
b = open(exe, "rb").read()
pe = struct.unpack_from("<I", b, 0x3C)[0]
nsec = struct.unpack_from("<H", b, pe + 6)[0]; optsz = struct.unpack_from("<H", b, pe + 20)[0]
opt = pe + 24; sec = opt + optsz
exc_rva, exc_size = struct.unpack_from("<II", b, opt + 112 + 3 * 8)
def rva2off(r):
    for i in range(nsec):
        o = sec + 40 * i; va, vs, raw = struct.unpack_from("<I", b, o + 12)[0], struct.unpack_from("<I", b, o + 8)[0], struct.unpack_from("<I", b, o + 20)[0]
        if va <= r < va + vs: return raw + r - va
starts, ends = [], []
o = rva2off(exc_rva)
for i in range(exc_size // 12):
    s, e, u = struct.unpack_from("<III", b, o + 12 * i)
    starts.append(s); ends.append(e)
order = sorted(range(len(starts)), key=lambda i: starts[i]); starts = [starts[i] for i in order]; ends = [ends[i] for i in order]
names = {}
for line in open(names_tsv, encoding="utf-8"):
    off, name, src = line.rstrip("\n").split("\t")
    names[int(off, 16)] = "%s (%s)" % (name, src)
names.setdefault(0x01657DE0, "MemoryManager::Allocate (F4SE GameAPI.h)")
names.setdefault(0x01658240, "MemoryManager::Free (F4SE GameAPI.h)")

def func(addr):
    i = bisect.bisect_right(bases, addr) - 1
    if i < 0 or addr >= mods[i]["base"] + mods[i]["size"]: return "?"
    m = mods[i]; mod = os.path.basename(m["path"])
    if m is not main: return mod
    rva = addr - m["base"]
    j = bisect.bisect_right(starts, rva) - 1
    if j >= 0 and rva < ends[j]:
        return "Fallout4+%X%s" % (starts[j], (" " + names[starts[j]]) if starts[j] in names else "")
    return "Fallout4+%X(nofunc)" % rva

t0 = meta["t0_wall"]
def wall_ms(hms):
    d = datetime.datetime.fromtimestamp(t0)
    h, m, s = hms.split(":"); t = d.replace(hour=int(h), minute=int(m), second=0, microsecond=0) + datetime.timedelta(seconds=float(s))
    return (t.timestamp() - t0) * 1000
bounds = [(n, wall_ms(t)) for n, t in marks]
def phase(t):
    p = "before-" + bounds[0][0] if bounds else "all"
    for n, bt in bounds:
        if t >= bt: p = n
    return p

samples = collections.defaultdict(list)
thread_samples = collections.Counter()
for line in open(os.path.join(prof, "samples.tsv")):
    t, tid, frames = line.rstrip("\n").split("\t")
    fr = [int(x, 16) for x in frames.split(",")]
    samples[phase(float(t))].append((int(tid), fr))
for ph, ss in samples.items():
    tids = collections.Counter(t for t, _ in ss)
    print("\n================ phase %s: %d samples, threads %s" % (ph, len(ss), tids.most_common(4)))
    for tid, _ in tids.most_common(2):
        rows = [fr for t, fr in ss if t == tid]
        excl = collections.Counter(func(fr[0]) for fr in rows)
        incl = collections.Counter()
        for fr in rows:
            for f in set(func(a) for a in fr): incl[f] += 1
        mod_excl = collections.Counter(func(fr[0]).split("+")[0].split(" ")[0] for fr in rows)
        n = len(rows)
        print("--- thread %d (%d samples) leaf modules: %s" % (tid, n, ", ".join("%s %.0f%%" % (k, 100 * v / n) for k, v in mod_excl.most_common(6))))
        print("    top exclusive (self time):")
        for f, c in excl.most_common(18): print("      %5.1f%%  %s" % (100 * c / n, f))
        print("    top inclusive (time in function + callees):")
        for f, c in incl.most_common(30):
            if not f.startswith("Fallout4"): continue
            print("      %5.1f%%  %s" % (100 * c / n, f))
json.dump({"starts": len(starts)}, open(os.path.join(prof, "analysis_meta.json"), "w"))
