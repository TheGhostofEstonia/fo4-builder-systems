"""Class name (MSVC RTTI) of the vtable containing a slot, and the slot index. usage: rtti.py SLOT_RVA [SLOT_RVA...]"""
import struct, sys
EXE = r"D:\SteamLibrary\steamapps\common\Fallout 4\Fallout4.exe"
data = open(EXE, "rb").read()
pe = struct.unpack_from("<I", data, 0x3C)[0]
nsec = struct.unpack_from("<H", data, pe + 6)[0]
opt = pe + 24
optsize = struct.unpack_from("<H", data, pe + 20)[0]
secs = []
for i in range(nsec):
    o = opt + optsize + i * 40
    vsize, va, rawsize, raw = struct.unpack_from("<IIII", data, o + 8)
    secs.append((va, max(vsize, rawsize), raw, rawsize))
BASE = 0x140000000


def off(rva):
    for va, size, raw, rs in secs:
        if va <= rva < va + rs:
            return raw + rva - va
    return None


def q(rva):
    o = off(rva)
    return struct.unpack_from("<Q", data, o)[0] if o is not None else None


def col_name(col_rva):
    o = off(col_rva)
    if o is None:
        return None
    sig, offset, cd, td, hier, self_rva = struct.unpack_from("<IIIIII", data, o)
    if sig != 1 or self_rva != col_rva:
        return None
    to = off(td)
    if to is None:
        return None
    name = data[to + 16: to + 16 + 200].split(b"\0")[0].decode(errors="replace")
    return name, offset


for arg in sys.argv[1:]:
    slot = int(arg, 16)
    for k in range(0, 400):
        v = q(slot - 8 * (k + 1))
        if v and v > BASE:
            hit = col_name(v - BASE)
            if hit:
                print("%X: %s (subobject offset %d), slot %d, vtable at %X" % (slot, hit[0], hit[1], k, slot - 8 * k))
                break
    else:
        print("%X: no RTTI found" % slot)
