"""Attribute one thread's samples in a window to the module that "owns" them: the outermost
non-system, non-engine, non-F4SE module on the stack (for F4SE plugin loads, the plugin).
usage: owners.py PROFILE_DIR F4SE_NAMES TID T_FROM T_TO [MODULE_FOR_DETAIL]"""
import collections, os, sys
here = os.path.dirname(os.path.abspath(__file__))
prof, names, tid, a, b = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
detail = sys.argv[6].lower() if len(sys.argv) > 6 else None
src = open(os.path.join(here, "symbolize.py"), encoding="utf-8").read()
src = src[:src.index("WAIT = (")]
ns = {"__name__": "x"}
sys.argv = ["x", prof, names, str(tid), str(a), str(b)]
exec(compile(src, "symbolize.py", "exec"), ns)
SYSTEM = {"ntdll.dll", "kernelbase.dll", "kernel32.dll", "ucrtbase.dll", "vcruntime140.dll", "msvcp140.dll", "win32u.dll",
          "user32.dll", "gdi32.dll", "combase.dll", "rpcrt4.dll", "advapi32.dll", "sechost.dll", "bcryptprimitives.dll",
          "bcrypt.dll", "crypt32.dll", "wintrust.dll", "imagehlp.dll", "msvcrt.dll", "shell32.dll", "ole32.dll", "?"}
def mod(s):
    return s.split("!")[0].split("+")[0].lower()
WAIT = ("ZwWaitFor", "NtWaitFor", "ZwDelayExecution", "ZwRemoveIoCompletion", "ZwWaitForAlertByThreadId")
owners = collections.Counter(); total = 0; chains = collections.Counter()
for line in open(os.path.join(prof, "samples.tsv")):
    t, ti, fr = line.rstrip("\n").split("\t")
    if int(ti) != tid or not (a <= float(t) < b):
        continue
    syms = [ns["sym"](int(x, 16)) for x in fr.split(",")]
    total += 1
    owner = None
    for s in reversed(syms):  # outermost first
        m = mod(s)
        if m in SYSTEM or m.startswith("fallout4") or m.startswith("f4se_"):
            continue
        owner = m
        break
    waiting = any(w in syms[0] for w in WAIT)
    owners[(owner or "(engine/system)", "wait" if waiting else "run")] += 1
    if detail and (owner or "(engine/system)") == detail and not waiting:
        path = []
        for s in syms[:14]:
            if not path or path[-1] != s:
                path.append(s)
        chains[" <- ".join(path)] += 1
print("tid %d, %d samples" % (tid, total))
byowner = collections.defaultdict(collections.Counter)
for (o, k), n in owners.items():
    byowner[o][k] += n
for o, c in sorted(byowner.items(), key=lambda kv: -sum(kv[1].values()))[:25]:
    print("  %5.1f%%  run %4d  wait %4d  %s" % (100 * sum(c.values()) / total, c["run"], c["wait"], o))
if detail:
    print("detail for", detail)
    for k, n in chains.most_common(12):
        print("  %4d  %s" % (n, k))
