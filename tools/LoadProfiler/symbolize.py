"""Symbolize sampler frames: DLLs by nearest export, Fallout4.exe by .pdata function (chained fragments folded into the
primary function) plus F4SE names.  Then break one thread's samples into wait vs CPU, leaf symbols, and the first
engine/plugin frame responsible for each leaf category.
usage: symbolize.py PROFILE_DIR F4SE_NAMES_TSV TID T_FROM_MS T_TO_MS
"""
import bisect, collections, json, os, struct, sys

prof, names_tsv, tid, t_from, t_to = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
meta = json.load(open(os.path.join(prof, "meta.json")))
mods = sorted(meta["modules"], key=lambda m: m["base"]); bases = [m["base"] for m in mods]

def pe_info(path):
    b = open(path, "rb").read()
    pe = struct.unpack_from("<I", b, 0x3C)[0]
    nsec, optsz = struct.unpack_from("<H", b, pe + 6)[0], struct.unpack_from("<H", b, pe + 20)[0]
    opt = pe + 24; sec = opt + optsz
    secs = [(struct.unpack_from("<I", b, sec + 40 * i + 12)[0], struct.unpack_from("<I", b, sec + 40 * i + 8)[0],
             struct.unpack_from("<I", b, sec + 40 * i + 20)[0]) for i in range(nsec)]
    def off(r):
        for va, vs, raw in secs:
            if va <= r < va + max(vs, 1): return raw + r - va
        return None
    exports = []
    erva, esz = struct.unpack_from("<II", b, opt + 112)
    if erva and off(erva) is not None:
        e = off(erva)
        nfun, nnames, afun, anames, aord = struct.unpack_from("<IIIII", b, e + 20)
        funcs = [struct.unpack_from("<I", b, off(afun) + 4 * i)[0] for i in range(nfun)]
        for i in range(nnames):
            nrva = struct.unpack_from("<I", b, off(anames) + 4 * i)[0]
            ordi = struct.unpack_from("<H", b, off(aord) + 2 * i)[0]
            no = off(nrva); name = b[no:b.index(b"\0", no)].decode("ascii", "replace")
            if not (erva <= funcs[ordi] < erva + esz): exports.append((funcs[ordi], name))
    pdata = []
    prva, psz = struct.unpack_from("<II", b, opt + 112 + 3 * 8)
    if prva and off(prva) is not None:
        o = off(prva); ents = [struct.unpack_from("<III", b, o + 12 * i) for i in range(psz // 12)]
        prim = {}
        def primary(s, u, depth=0):
            uo = off(u & ~1) if u else None
            if uo is None or depth > 8: return s
            flags = b[uo] >> 3; count = b[uo + 2]
            if flags & 4:  # UNW_FLAG_CHAININFO: parent RUNTIME_FUNCTION follows the unwind codes
                co = uo + 4 + ((count + 1) & ~1) * 2
                ps, pe_, pu = struct.unpack_from("<III", b, co)
                return primary(ps, pu, depth + 1)
            return s
        pdata = sorted((s, e_, primary(s, u)) for s, e_, u in ents)
    return sorted(exports), pdata

infos = {}
def info(m):
    if m["path"] not in infos:
        try: infos[m["path"]] = pe_info(m["path"])
        except Exception: infos[m["path"]] = ([], [])
    return infos[m["path"]]
names = {}
for line in open(names_tsv, encoding="utf-8"):
    o, n, s = line.rstrip("\n").split("\t"); names[int(o, 16)] = n
names.update({0x01657DE0: "MemoryManager::Allocate", 0x01658240: "MemoryManager::Free"})

def sym(addr):
    i = bisect.bisect_right(bases, addr) - 1
    if i < 0 or addr >= mods[i]["base"] + mods[i]["size"]: return "?"
    m = mods[i]; mod = os.path.basename(m["path"]); rva = addr - m["base"]
    exports, pdata = info(m)
    if mod.lower() == "fallout4.exe":
        j = bisect.bisect_right(pdata, (rva, 1 << 40, 0)) - 1
        if j >= 0 and pdata[j][0] <= rva < pdata[j][1]:
            p = pdata[j][2]; return "Fallout4!%X%s" % (p, ("=" + names[p]) if p in names else "")
        return "Fallout4!?%X" % rva
    if exports:
        k = bisect.bisect_right(exports, (rva, "~")) - 1
        if k >= 0 and rva - exports[k][0] < 0x4000: return "%s!%s" % (mod, exports[k][1])
    return mod

WAIT = ("ZwWaitFor", "NtWaitFor", "ZwDelayExecution", "NtDelayExecution", "ZwRemoveIoCompletion", "ZwWaitForAlertByThreadId",
        "NtWaitForAlertByThreadId", "ZwWaitForWorkViaWorkerFactory", "ZwSignalAndWaitForSingleObject", "NtUserMsgWait")
rows = []
for line in open(os.path.join(prof, "samples.tsv")):
    t, ti, fr = line.rstrip("\n").split("\t")
    if int(ti) == tid and t_from <= float(t) < t_to:
        rows.append([sym(int(x, 16)) for x in fr.split(",")])
n = len(rows)
print("thread %d: %d samples in %.1f s (%.0f/s)" % (tid, n, (t_to - t_from) / 1000, n / max(1e-9, (t_to - t_from) / 1000)))
waiting = [r for r in rows if any(r[0].endswith(w) or ("!" + w) in r[0] for w in WAIT)]
cpu = [r for r in rows if r not in waiting]
print("waiting (blocked in a wait syscall): %.1f%%   running: %.1f%%" % (100 * len(waiting) / n, 100 * len(cpu) / n))

def first_engine(r):
    for f in r:
        if f.startswith("Fallout4!"): return f
    return "(no engine frame)"
def first_nonsys(r):
    for f in r:
        if not f.split("!")[0].lower() in ("ntdll.dll", "kernelbase.dll", "kernel32.dll", "ucrtbase.dll", "vcruntime140.dll", "msvcp140.dll"):
            return f
    return r[-1]

print("\n-- what the thread WAITS on (wait leaf <- first non-system frame), share of all samples")
for k, c in collections.Counter((r[0], first_nonsys(r)) for r in waiting).most_common(10):
    print("  %5.1f%%  %s  <-  %s" % (100 * c / n, k[0], k[1]))
print("\n-- RUNNING: self time by leaf symbol")
for k, c in collections.Counter(r[0] for r in cpu).most_common(25):
    print("  %5.1f%%  %s" % (100 * c / n, k))
print("\n-- RUNNING: by module of the leaf")
for k, c in collections.Counter(r[0].split("!")[0] for r in cpu).most_common(12):
    print("  %5.1f%%  %s" % (100 * c / n, k))
print("\n-- RUNNING in non-engine code: leaf <- first engine caller")
for k, c in collections.Counter((r[0].split("!")[0], first_engine(r)) for r in cpu if not r[0].startswith("Fallout4")).most_common(16):
    print("  %5.1f%%  %s  <-  %s" % (100 * c / n, k[0], k[1]))
print("\n-- inclusive engine functions (RUNNING samples, function anywhere on stack)")
inc = collections.Counter()
for r in cpu:
    for f in set(x for x in r if x.startswith("Fallout4!")): inc[f] += 1
for k, c in inc.most_common(30):
    print("  %5.1f%%  %s" % (100 * c / n, k))
print("\n-- inclusive plugin DLLs (RUNNING samples)")
inc = collections.Counter()
for r in cpu:
    for f in set(x.split("!")[0] for x in r if x.lower().endswith(".dll") or ".dll!" in x.lower()):
        inc[f] += 1
for k, c in inc.most_common(16):
    print("  %5.1f%%  %s" % (100 * c / n, k))
