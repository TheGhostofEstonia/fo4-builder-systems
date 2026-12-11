"""Leaf functions (and the first frames up to CALLER) of main-thread samples whose stack contains CALLER.
usage: leaves_under.py PROFILE_DIR F4SE_NAMES CALLER_SUBSTRING [DEPTH]"""
import collections, os, sys
here = os.path.dirname(os.path.abspath(__file__))
prof, names, caller = sys.argv[1], sys.argv[2], sys.argv[3]
depth = int(sys.argv[4]) if len(sys.argv) > 4 else 6
src = open(os.path.join(here, "symbolize.py"), encoding="utf-8").read()
src = src[:src.index("WAIT = (")]
ns = {"__name__": "symbolize_lib"}
sys.argv = [sys.argv[0], prof, names, "0", "0", "1e9"]
exec(compile(src, "symbolize.py", "exec"), ns)
sym = ns["sym"]
rows = [l.rstrip("\n").split("\t") for l in open(os.path.join(prof, "samples.tsv"))]
main = collections.Counter(int(r[1]) for r in rows).most_common(1)[0][0]
c = collections.Counter(); leaf = collections.Counter(); total = 0
for t, ti, fr in rows:
    if int(ti) != main:
        continue
    syms = [sym(int(x, 16)) for x in fr.split(",")]
    at = next((i for i, s in enumerate(syms) if caller in s), None)
    if at is None:
        continue
    total += 1
    leaf[syms[0]] += 1
    path = []
    for s in syms[:min(at, depth)]:
        if not path or path[-1] != s:
            path.append(s)
    c[" <- ".join(path)] += 1
print("%d samples under %s" % (total, caller))
print("leaves:")
for k, n in leaf.most_common(12):
    print("  %5d  %s" % (n, k))
print("paths:")
for k, n in c.most_common(12):
    print("  %5d  %s" % (n, k))
