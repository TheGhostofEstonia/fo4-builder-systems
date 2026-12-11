"""Summarize a CERemake folded-stack profile (profile_N_<label>.txt, `thread;outer;...;inner count`).
usage: folded_top.py PROFILE [THREADS] [TOP]
Per thread: running vs waiting samples; for the busiest threads, self time by leaf and inclusive
engine functions. Fallout4.exe frames are folded to their .pdata function (F4SE names where known)."""
import bisect, collections, os, re, struct, sys

here = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(here, "..", "..", "Fallout4.exe")
prof = sys.argv[1]
nthreads = int(sys.argv[2]) if len(sys.argv) > 2 else 3
top = int(sys.argv[3]) if len(sys.argv) > 3 else 25

data = open(EXE, "rb").read()
pe = struct.unpack_from("<I", data, 0x3C)[0]
nsec = struct.unpack_from("<H", data, pe + 6)[0]
opt = pe + 24
osz = struct.unpack_from("<H", data, pe + 20)[0]
secs = [struct.unpack_from("<IIII", data, opt + osz + i * 40 + 8) for i in range(nsec)]


def off(rva):
    for vs, va, rs, ra in secs:
        if va <= rva < va + max(vs, rs):
            return rva - va + ra


pva, psz = struct.unpack_from("<II", data, opt + 112 + 3 * 8)
p = off(pva)
fns = sorted(struct.unpack_from("<III", data, p + i * 12) for i in range(psz // 12))
starts = [f[0] for f in fns]


def root(rva):
    i = bisect.bisect_right(starts, rva) - 1
    if i < 0 or not fns[i][0] <= rva < fns[i][1]:
        return None
    b, e, u = fns[i]
    for _ in range(8):  # follow chained unwind info to the function's first fragment
        o = off(u)
        if not (data[o] >> 3) & 4:
            return b
        b, e, u = struct.unpack_from("<III", data, o + 4 + ((data[o + 2] + 1) & ~1) * 2)
    return b


names = {}
for line in open(os.path.join(here, "f4se_names.tsv"), encoding="utf-8"):
    o, n, _ = line.rstrip("\n").split("\t")
    names[int(o, 16)] = n

cache = {}


def name(frame):
    if frame in cache:
        return cache[frame]
    m = re.match(r"Fallout4\.exe\+([0-9A-Fa-f]+)$", frame)
    if m:
        r = root(int(m.group(1), 16))
        out = "Fallout4!%X%s" % (r, "=" + names[r] if r in names else "") if r is not None else frame
    else:
        out = re.sub(r"\+[0-9A-Fa-f]+$", "", frame)  # module!export+offset -> module!export
    cache[frame] = out
    return out


WAIT = ("ZwWaitFor", "NtWaitFor", "ZwDelayExecution", "ZwRemoveIoCompletion", "ZwWaitForAlertByThreadId",
        "ZwWaitForWorkViaWorkerFactory", "ZwSignalAndWaitForSingleObject", "NtUserMsgWait", "ZwYieldExecution")
threads = collections.defaultdict(list)
for line in open(prof, encoding="utf-8", errors="replace"):
    line = line.rstrip("\n")
    if not line:
        continue
    stack, count = line.rsplit(" ", 1)
    frames = stack.split(";")
    threads[frames[0]].append(([name(f) for f in frames[1:]], int(count)))

rows = []
for t, stacks in threads.items():
    run = sum(c for f, c in stacks if not any(w in f[-1] for w in WAIT))
    wait = sum(c for f, c in stacks) - run
    rows.append((run, wait, t))
rows.sort(reverse=True)
print("threads by running samples (run, wait):")
for run, wait, t in rows[:8]:
    print("  %-14s run %6d  wait %6d" % (t, run, wait))
for run, wait, t in rows[:nthreads]:
    stacks = threads[t]
    print("\n===== %s: run %d, wait %d" % (t, run, wait))
    waits = collections.Counter()
    for f, c in stacks:
        if any(w in f[-1] for w in WAIT):
            caller = next((x for x in reversed(f[:-1]) if x.startswith("Fallout4!") or "CERemake" in x), "?")
            waits[(f[-1], caller)] += c
    print("-- waiting: leaf <- innermost engine/CERemake frame")
    for (leaf, caller), c in waits.most_common(6):
        print("   %5d  %s <- %s" % (c, leaf, caller))
    leaves = collections.Counter()
    inclusive = collections.Counter()
    for f, c in stacks:
        if any(w in f[-1] for w in WAIT):
            continue
        leaves[f[-1]] += c
        for x in set(f):
            inclusive[x] += c
    print("-- running, self by leaf")
    for k, c in leaves.most_common(top):
        print("   %5d %5.1f%%  %s" % (c, 100 * c / max(run, 1), k))
    print("-- running, inclusive (engine functions and DLLs)")
    for k, c in inclusive.most_common(top + 15):
        if k.startswith(("ntdll", "KERNEL32")):
            continue
        print("   %5d %5.1f%%  %s" % (c, 100 * c / max(run, 1), k))
