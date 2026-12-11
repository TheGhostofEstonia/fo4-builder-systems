"""Per-second share of one thread's samples whose stack contains a substring.
usage: timeline_filter.py PROFILE F4SE_NAMES TID T_FROM T_TO SUBSTRING [BUCKET_MS]"""
import collections, os, sys
here = os.path.dirname(os.path.abspath(__file__))
prof, names, tid, a, b, needle = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5]), sys.argv[6].lower()
bucket = float(sys.argv[7]) if len(sys.argv) > 7 else 1000
src = open(os.path.join(here, "symbolize.py"), encoding="utf-8").read()
src = src[:src.index("WAIT = (")]
ns = {"__name__": "x"}
sys.argv = ["x", prof, names, str(tid), str(a), str(b)]
exec(compile(src, "symbolize.py", "exec"), ns)
total, hit = collections.Counter(), collections.Counter()
for line in open(os.path.join(prof, "samples.tsv")):
    t, ti, fr = line.rstrip("\n").split("\t")
    t = float(t)
    if int(ti) != tid or not (a <= t < b):
        continue
    k = int((t - a) // bucket)
    total[k] += 1
    if any(needle in ns["sym"](int(x, 16)).lower() for x in fr.split(",")):
        hit[k] += 1
for k in sorted(total):
    share = hit[k] / total[k]
    print("%7.1f s  %4d/%4d  %5.1f%%  %s" % (a / 1000 + k * bucket / 1000, hit[k], total[k], 100 * share, "#" * int(share * 50)))
