"""Print the most common symbolized stack prefixes for samples whose leaf matches a pattern.
usage: stacks_for.py PROFILE_DIR F4SE_NAMES TID T_FROM T_TO LEAF_SUBSTRING [DEPTH]"""
import collections, os, sys
sys.argv, args = sys.argv[:6], sys.argv
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib.util
spec = importlib.util.spec_from_file_location("symbolize_lib", os.path.join(os.path.dirname(os.path.abspath(__file__)), "symbolize.py"))
src = open(spec.origin, encoding="utf-8").read()
src = src[:src.index("WAIT = (")]          # reuse only the symbolizer part
ns = {"__name__": "symbolize_lib"}
sys.argv = args[:6]
exec(compile(src, spec.origin, "exec"), ns)
prof, tid, t_from, t_to, pat = args[1], int(args[3]), float(args[4]), float(args[5]), args[6]
depth = int(args[7]) if len(args) > 7 else 10
c = collections.Counter(); total = 0
for line in open(os.path.join(prof, "samples.tsv")):
    t, ti, fr = line.rstrip("\n").split("\t")
    if int(ti) != tid or not (t_from <= float(t) < t_to): continue
    syms = [ns["sym"](int(x, 16)) for x in fr.split(",")]
    if pat.lower() not in syms[0].lower(): continue
    total += 1
    # collapse runs of the same module so hook stubs and long system chains stay readable
    out = []
    for s in syms[:depth]:
        if not out or out[-1] != s: out.append(s)
    c[" <- ".join(out)] += 1
print("%d samples with leaf ~ %r" % (total, pat))
for k, n in c.most_common(8):
    print("%5d  %s" % (n, k))
