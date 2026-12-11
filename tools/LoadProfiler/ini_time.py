"""Main-thread time inside the game's INI reads, for one profile.
usage: ini_time.py PROFILE_DIR F4SE_NAMES
Before the cache, those samples have GetPrivateProfile* frames; their nearest Fallout4.exe
caller functions are printed. With the cache, samples are counted that have one of
CALLERS (the same game functions) directly under a CERemake frame."""
import collections, os, sys
here = os.path.dirname(os.path.abspath(__file__))
prof = sys.argv[1]
src = open(os.path.join(here, "symbolize.py"), encoding="utf-8").read()
src = src[:src.index("WAIT = (")]
ns = {"__name__": "symbolize_lib"}
argv = sys.argv
sys.argv = [argv[0], prof, argv[2], "0", "0", "1e9"]
exec(compile(src, "symbolize.py", "exec"), ns)
sym = ns["sym"]
rows = []
per_tid = collections.Counter()
for line in open(os.path.join(prof, "samples.tsv")):
    t, ti, fr = line.rstrip("\n").split("\t")
    per_tid[int(ti)] += 1
    rows.append((float(t), int(ti), fr))
main = per_tid.most_common(1)[0][0]
interval = None
times = [t for t, ti, _ in rows if ti == main]
if len(times) > 1:
    interval = (times[-1] - times[0]) / (len(times) - 1)
win = collections.Counter(); callers = collections.Counter(); hooked = collections.Counter()
first = last = None
for t, ti, fr in rows:
    if ti != main:
        continue
    syms = [sym(int(x, 16)) for x in fr.split(",")]
    hit = next((i for i, s in enumerate(syms) if "PrivateProfile" in s), None)
    if hit is not None:
        win["windows"] += 1
        first = t if first is None else first
        last = t
        caller = next((s for s in syms[hit + 1:] if s.lower().startswith("fallout4")), "?")
        callers[caller] += 1
        continue
    for i, s in enumerate(syms[:-1]):
        if s.lower().startswith("ceremake") and syms[i + 1].lower().startswith("fallout4"):
            hooked[syms[i + 1]] += 1
print("main tid %d, %d samples, interval %.2f ms" % (main, len(times), (interval or 0) * 1000))
print("inside GetPrivateProfile*: %d samples (%.2f s), t=%s..%s" % (win["windows"], win["windows"] * (interval or 0), first, last))
for k, n in callers.most_common(5):
    print("   caller %5d  %s" % (n, k))
print("CERemake frames called from the game (top):")
for k, n in hooked.most_common(8):
    print("   %5d (%.2f s)  %s" % (n, n * (interval or 0), k))
