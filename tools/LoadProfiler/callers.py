"""Direct call/jmp sites (E8/E9 rel32) of each target RVA in Fallout4.exe, with the containing .pdata function.
usage: callers.py RVA [RVA...]"""
import struct, sys, bisect
EXE = r"D:\SteamLibrary\steamapps\common\Fallout 4\Fallout4.exe"
data = open(EXE, "rb").read()
pe = struct.unpack_from("<I", data, 0x3C)[0]
nsec = struct.unpack_from("<H", data, pe + 6)[0]
opt = pe + 24
optsize = struct.unpack_from("<H", data, pe + 20)[0]
dirs = opt + 112
exc_rva, exc_size = struct.unpack_from("<II", data, dirs + 3 * 8)
secs = []
for i in range(nsec):
    o = opt + optsize + i * 40
    name = data[o:o + 8].rstrip(b"\0").decode()
    vsize, va, rawsize, raw = struct.unpack_from("<IIII", data, o + 8)
    secs.append((name, va, vsize, raw, rawsize))
def off(rva):
    for n, va, vs, raw, rs in secs:
        if va <= rva < va + rs:
            return raw + rva - va
funcs = []
o = off(exc_rva)
for i in range(exc_size // 12):
    b, e, u = struct.unpack_from("<III", data, o + i * 12)
    funcs.append((b, e))
funcs.sort()
starts = [f[0] for f in funcs]
def func_of(rva):
    i = bisect.bisect_right(starts, rva) - 1
    return funcs[i] if i >= 0 and funcs[i][0] <= rva < funcs[i][1] else None
text = next(s for s in secs if s[0] == ".text")
_, va, vs, raw, rs = text
targets = {int(a, 16): [] for a in sys.argv[1:]}
blob = data[raw:raw + rs]
import re
for m in re.finditer(rb"[\xE8\xE9]", blob):
    i = m.start()
    if i + 5 > len(blob):
        break
    rel = struct.unpack_from("<i", blob, i + 1)[0]
    dst = va + i + 5 + rel
    if dst in targets:
        targets[dst].append(va + i)
for t, sites in targets.items():
    print("target %X: %d sites" % (t, len(sites)))
    for s in sites:
        f = func_of(s)
        print("   site %X in function %s" % (s, "%X..%X" % f if f else "?"))
# Pointers to each target in data sections (vtable slots).
for t in targets:
    needle = struct.pack("<Q", 0x140000000 + t)
    for n, va2, vs2, raw2, rs2 in secs:
        if n == ".text":
            continue
        sec = data[raw2:raw2 + rs2]
        i = sec.find(needle)
        while i >= 0:
            if i % 8 == 0:
                print("target %X: pointer at %s+%X (rva %X)" % (t, n, i, va2 + i))
            i = sec.find(needle, i + 1)
