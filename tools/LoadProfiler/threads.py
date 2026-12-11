"""Per-thread running/waiting sample counts in phase windows, from the F4SE logs' wall-clock marks.
usage: threads.py PROFILE_DIR F4SE_NAMES F4SE_START MENU READY   (times HH:MM:SS.mmm, local, same day as the run)"""
import collections, datetime, json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
prof, names, marks = sys.argv[1], sys.argv[2], sys.argv[3:6]
meta = json.load(open(os.path.join(prof, "meta.json")))
day = datetime.datetime.fromtimestamp(meta["t0_wall"]).date()
def rel(hms):
    t = datetime.datetime.combine(day, datetime.time.fromisoformat(hms))
    return (t.timestamp() - meta["t0_wall"]) * 1000
start, menu, ready = (rel(m) for m in marks)
src = open(os.path.join(here, "symbolize.py"), encoding="utf-8").read()
src = src[:src.index("WAIT = (")]
ns = {"__name__": "x"}
sys.argv = ["x", prof, names, "0", "0", "1e9"]
exec(compile(src, "symbolize.py", "exec"), ns)
WAIT = ("ZwWaitFor", "NtWaitFor", "ZwDelayExecution", "NtDelayExecution", "ZwRemoveIoCompletion", "ZwWaitForAlertByThreadId",
        "NtWaitForAlertByThreadId", "ZwWaitForWorkViaWorkerFactory", "ZwSignalAndWaitForSingleObject", "NtUserMsgWait")
phases = [("launch->f4se", -1e9, start), ("f4se->menu", start, menu), ("menu->ready", menu, ready)]
stats = collections.defaultdict(lambda: collections.Counter())
first_mod = {}
for line in open(os.path.join(prof, "samples.tsv")):
    t, ti, fr = line.rstrip("\n").split("\t")
    t, ti = float(t), int(ti)
    leaf = ns["sym"](int(fr.split(",")[0], 16))
    waiting = any(w in leaf for w in WAIT)
    for name, a, b in phases:
        if a <= t < b:
            stats[(name, ti)]["wait" if waiting else "run"] += 1
print("marks (ms from profile start): f4se %.0f, menu %.0f, ready %.0f" % (start, menu, ready))
for name, a, b in phases:
    rows = [(ti, c) for (n, ti), c in stats.items() if n == name]
    rows.sort(key=lambda r: -r[1]["run"])
    print("%s (%.1f s): top running threads" % (name, (b - max(a, 0)) / 1000))
    for ti, c in rows[:6]:
        print("   tid %6d  run %5d  wait %5d" % (ti, c["run"], c["wait"]))
