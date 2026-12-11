"""Samples (all sampled threads) with any of the given engine functions on the stack, per profile.
usage: func_share.py F4SE_NAMES FUNC[,FUNC...] PROFILE [PROFILE...]"""
import os, sys
here = os.path.dirname(os.path.abspath(__file__))
names, funcs, profs = sys.argv[1], sys.argv[2].split(","), sys.argv[3:]
src = open(os.path.join(here, "symbolize.py"), encoding="utf-8").read()
src = src[:src.index("WAIT = (")]
WAIT = ("ZwWaitFor", "NtWaitFor", "ZwDelayExecution", "ZwRemoveIoCompletion", "ZwWaitForAlertByThreadId")
for prof in profs:
    ns = {"__name__": "x"}
    sys.argv = ["x", prof, names, "0", "0", "1e9"]
    exec(compile(src, "symbolize.py", "exec"), ns)
    hit = running = 0
    times = []
    for line in open(os.path.join(prof, "samples.tsv")):
        t, ti, fr = line.rstrip("\n").split("\t")
        syms = [ns["sym"](int(x, 16)) for x in fr.split(",")]
        if any(w in syms[0] for w in WAIT):
            continue
        running += 1
        if any(f in syms for f in funcs):
            hit += 1
    print("%-28s running %6d  in %s: %5d (%.1f%%)" % (os.path.basename(prof), running, "+".join(funcs), hit, 100 * hit / max(1, running)))
