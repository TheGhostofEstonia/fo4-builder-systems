"""Per-second category histogram for one thread (what it was doing each second of the data load).
usage: timeline_cats.py PROFILE_DIR F4SE_NAMES TID T_FROM T_TO"""
import collections, os, sys
args = sys.argv
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "symbolize.py"), encoding="utf-8").read()
ns = {"__name__": "lib"}; sys.argv = args[:6]
exec(compile(src[:src.index("WAIT = (")], "symbolize.py", "exec"), ns)
prof, tid, t0, t1 = args[1], int(args[3]), float(args[4]), float(args[5])
CATS = [("sleep", ("ZwDelayExecution",)), ("wait", ("ZwWaitFor",)), ("filemeta", ("ZwQueryInformationFile", "ZwQueryVolumeInformationFile")),
        ("read", ("ZwReadFile",)), ("d3dcompile", ("D3DCOMPILER",)), ("inflate", ("FastDecompress",)), ("ceremake", ("CERemake",)),
        ("hydra", ("Hydra",)), ("engine", ("Fallout4!",))]
def cat(s):
    for name, keys in CATS:
        if any(k in s for k in keys): return name
    return "other"
per = collections.defaultdict(collections.Counter)
for line in open(os.path.join(prof, "samples.tsv")):
    t, ti, fr = line.rstrip("\n").split("\t")
    t = float(t)
    if int(ti) != tid or not (t0 <= t < t1): continue
    per[int((t - t0) // 1000)][cat(ns["sym"](int(fr.split(",")[0], 16)))] += 1
names = [c for c, _ in CATS] + ["other"]
print("sec  " + " ".join("%10s" % n for n in names))
for s in sorted(per):
    tot = sum(per[s].values())
    print("%3d  " % s + " ".join("%9.0f%%" % (100 * per[s][n] / tot) for n in names))
