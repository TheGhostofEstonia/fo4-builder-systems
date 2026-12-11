"""Per-thread running/waiting samples for a game_run.ps1 session, split into load screen and play.
usage: play_phase.py PROFILE_DIR F4SE_NAMES LOADED_HMS LOAD_SECONDS PLAY_SECONDS
LOADED_HMS is game_run's "loaded" mark (HH:MM:SS.mmm, local); the load screen is the LOAD_SECONDS before it."""
import collections, datetime, json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
prof, names, loaded, load_s, play_s = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]), float(sys.argv[5])
meta = json.load(open(os.path.join(prof, "meta.json")))
day = datetime.datetime.fromtimestamp(meta["t0_wall"]).date()
t = datetime.datetime.combine(day, datetime.time.fromisoformat(loaded))
end_load = (t.timestamp() - meta["t0_wall"]) * 1000
# game_run polls loads.txt every 0.5 s, so the load ended up to 0.5 s before the mark.
phases = [("load screen", end_load - 500 - load_s * 1000, end_load), ("play", end_load + 2000, end_load + play_s * 1000 - 500)]
src = open(os.path.join(here, "symbolize.py"), encoding="utf-8").read()
src = src[:src.index("WAIT = (")]
ns = {"__name__": "x"}
sys.argv = ["x", prof, names, "0", "0", "1e9"]
exec(compile(src, "symbolize.py", "exec"), ns)
WAIT = ("ZwWaitFor", "NtWaitFor", "ZwDelayExecution", "NtDelayExecution", "ZwRemoveIoCompletion", "ZwWaitForAlertByThreadId",
        "NtWaitForAlertByThreadId", "ZwWaitForWorkViaWorkerFactory", "ZwSignalAndWaitForSingleObject", "NtUserMsgWait")
stats = collections.defaultdict(collections.Counter)
for line in open(os.path.join(prof, "samples.tsv")):
    tt, ti, fr = line.rstrip("\n").split("\t")
    tt, ti = float(tt), int(ti)
    for name, a, b in phases:
        if a <= tt < b:
            leaf = ns["sym"](int(fr.split(",")[0], 16))
            stats[(name, ti)]["wait" if any(w in leaf for w in WAIT) else "run"] += 1
for name, a, b in phases:
    print("%s: %.0f..%.0f ms (%.1f s)" % (name, a, b, (b - a) / 1000))
    rows = sorted(((ti, c) for (n, ti), c in stats.items() if n == name), key=lambda r: -r[1]["run"])
    for ti, c in rows[:10]:
        print("   tid %6d  run %5d  wait %5d" % (ti, c["run"], c["wait"]))
