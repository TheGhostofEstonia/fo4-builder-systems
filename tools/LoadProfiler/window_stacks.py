"""Most common stacks (outermost known frames shown) for one thread in a window, optionally filtered by a substring anywhere in the stack.
usage: window_stacks.py PROFILE F4SE_NAMES TID T_FROM T_TO [FILTER] [N]"""
import collections, os, sys
here = os.path.dirname(os.path.abspath(__file__))
prof, names, tid, a, b = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
flt = sys.argv[6] if len(sys.argv) > 6 and sys.argv[6] else None
top = int(sys.argv[7]) if len(sys.argv) > 7 else 8
src = open(os.path.join(here, "symbolize.py"), encoding="utf-8").read(); src = src[:src.index("WAIT = (")]
ns = {"__name__": "x"}; sys.argv = ["x", prof, names, str(tid), str(a), str(b)]
exec(compile(src, "symbolize.py", "exec"), ns)
c = collections.Counter(); n = 0
for line in open(os.path.join(prof, "samples.tsv")):
    t, ti, fr = line.rstrip("\n").split("\t")
    if int(ti) != tid or not (a <= float(t) < b): continue
    syms = [ns["sym"](int(x, 16)) for x in fr.split(",")]
    if flt and not any(flt.lower() in s.lower() for s in syms): continue
    n += 1
    path = []
    for s in syms:
        if not path or path[-1] != s: path.append(s)
    c[" <- ".join(path)] += 1
print("%d samples" % n)
for k, v in c.most_common(top): print("%4d  %s\n" % (v, k))
