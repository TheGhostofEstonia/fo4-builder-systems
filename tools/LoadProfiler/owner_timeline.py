"""Owner module per time slice for one thread (see owners.py). usage: owner_timeline.py PROFILE F4SE_NAMES TID T_FROM T_TO SLICE_MS"""
import collections, os, sys
here = os.path.dirname(os.path.abspath(__file__))
prof, names, tid, a, b, step = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5]), float(sys.argv[6])
src = open(os.path.join(here, "symbolize.py"), encoding="utf-8").read(); src = src[:src.index("WAIT = (")]
ns = {"__name__": "x"}; sys.argv = ["x", prof, names, str(tid), str(a), str(b)]
exec(compile(src, "symbolize.py", "exec"), ns)
SYSTEM = {"ntdll.dll", "kernelbase.dll", "kernel32.dll", "ucrtbase.dll", "vcruntime140.dll", "msvcp140.dll", "win32u.dll", "user32.dll", "gdi32.dll",
          "combase.dll", "rpcrt4.dll", "advapi32.dll", "sechost.dll", "bcryptprimitives.dll", "bcrypt.dll", "crypt32.dll", "wintrust.dll", "imagehlp.dll", "msvcrt.dll", "?"}
mod = lambda s: s.split("!")[0].split("+")[0].lower()
WAIT = ("ZwWaitFor", "NtWaitFor", "ZwDelayExecution", "ZwRemoveIoCompletion", "ZwWaitForAlertByThreadId")
slices = collections.defaultdict(collections.Counter)
for line in open(os.path.join(prof, "samples.tsv")):
    t, ti, fr = line.rstrip("\n").split("\t")
    if int(ti) != tid or not (a <= float(t) < b): continue
    syms = [ns["sym"](int(x, 16)) for x in fr.split(",")]
    owner = next((mod(s) for s in reversed(syms) if not (mod(s) in SYSTEM or mod(s).startswith("fallout4") or mod(s).startswith("f4se_"))), None)
    if owner is None:
        owner = "engine:" + next((s for s in syms if s.startswith("Fallout4!")), syms[0])
    if any(w in syms[0] for w in WAIT): owner += " (wait)"
    slices[int((float(t) - a) // step)][owner] += 1
for i in sorted(slices):
    c = slices[i]; n = sum(c.values())
    print("%6.1f s  %s" % ((a + i * step) / 1000, ", ".join("%s %d%%" % (k, 100 * v / n) for k, v in c.most_common(3))))
