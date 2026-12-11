"""For one thread of a CERemake folded profile, what runs below each frame of a module:
samples whose innermost frame of that module is followed by only system/driver code (the module's
own work, including calls it makes into D3D/drivers) versus samples where it has called back
into the game (it wraps engine work).
usage: folded_under.py PROFILE THREAD MODULE [MODULE...]"""
import collections, os, sys

here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "folded_top.py"), encoding="utf-8").read()
src = src[:src.index("WAIT = (")]
prof, thread, modules = sys.argv[1], sys.argv[2], [m.lower() for m in sys.argv[3:]]
sys.argv = ["x", prof]
ns = {"__name__": "x", "__file__": os.path.join(here, "folded_top.py")}
exec(compile(src, "folded_top.py", "exec"), ns)
WAIT = ("ZwWaitFor", "ZwDelayExecution", "ZwRemoveIoCompletion", "ZwWaitForAlertByThreadId", "ZwWaitForWorkViaWorkerFactory")
total = 0
stats = {m: collections.Counter() for m in modules}
below = {m: collections.Counter() for m in modules}
for line in open(prof, encoding="utf-8", errors="replace"):
    line = line.rstrip("\n")
    if not line:
        continue
    stack, count = line.rsplit(" ", 1)
    frames = stack.split(";")
    if frames[0] != thread:
        continue
    names = [ns["name"](f) for f in frames[1:]]
    if any(w in names[-1] for w in WAIT):
        continue
    count = int(count)
    total += count
    for m in modules:
        idx = [i for i, n in enumerate(names) if n.lower().startswith(m)]
        if not idx:
            continue
        inner = idx[-1]
        rest = names[inner + 1:]
        if any(n.startswith("Fallout4!") for n in rest):
            stats[m]["wraps game code"] += count
        else:
            stats[m]["own work (incl. D3D/driver calls)"] += count
            below[m][rest[0] if rest else "(self)"] += count
print("%s: %d running samples" % (thread, total))
for m in modules:
    print("\n%s" % m)
    for k, c in stats[m].most_common():
        print("   %6d %5.1f%%  %s" % (c, 100 * c / max(total, 1), k))
    for k, c in below[m].most_common(8):
        print("        %6d  first call below: %s" % (c, k))
