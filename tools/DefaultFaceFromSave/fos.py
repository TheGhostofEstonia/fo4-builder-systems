"""Minimal Fallout 4 .fos reader: header, plugins, form-id array, change forms."""
import struct, sys, zlib


class R:
    def __init__(s, b, p=0): s.b, s.p = b, p
    def u8(s): v = s.b[s.p]; s.p += 1; return v
    def u16(s): v, = struct.unpack_from('<H', s.b, s.p); s.p += 2; return v
    def u32(s): v, = struct.unpack_from('<I', s.b, s.p); s.p += 4; return v
    def f32(s): v, = struct.unpack_from('<f', s.b, s.p); s.p += 4; return v
    def ws(s): n = s.u16(); v = s.b[s.p:s.p + n].decode('utf-8', 'replace'); s.p += n; return v
    def raw(s, n): v = s.b[s.p:s.p + n]; s.p += n; return v


def load(path):
    b = open(path, 'rb').read()
    r = R(b)
    assert r.raw(12) == b'FO4_SAVEGAME'
    hsize = r.u32(); hstart = r.p
    h = dict(version=r.u32(), saveNumber=r.u32(), name=r.ws(), level=r.u32(), location=r.ws(),
             date=r.ws(), race=r.ws(), sex=r.u16(), xp=r.f32(), xpNext=r.f32(), ft=r.raw(8),
             sw=r.u32(), sh=r.u32())
    r.p = hstart + hsize
    r.p += h['sw'] * h['sh'] * 4
    formVersion = r.u8()
    gameVersion = r.ws()
    pisize = r.u32(); pistart = r.p
    plugins = [r.ws() for _ in range(r.u8())]
    light = [r.ws() for _ in range(r.u16())] if r.p < pistart + pisize else []
    r.p = pistart + pisize
    flt = [r.u32() for _ in range(10)]
    (formIDArrayCountOffset, unk3, g1o, g2o, cfo, g3o, g1c, g2c, g3c, cfc) = flt
    fr = R(b, formIDArrayCountOffset)
    formids = [fr.u32() for _ in range(fr.u32())]
    return dict(b=b, h=h, formVersion=formVersion, gameVersion=gameVersion, plugins=plugins,
                light=light, formids=formids, cfo=cfo, cfc=cfc)


def refid(s, raw3):
    v = (raw3[0] << 16) | (raw3[1] << 8) | raw3[2]
    t, val = v >> 22, v & 0x3FFFFF
    if t == 0:
        return s['formids'][val - 1] if val else 0
    if t == 1:
        return val
    if t == 2:
        return 0xFF000000 | val
    return None


def change_forms(s):
    b = s['b']; r = R(b, s['cfo'])
    for _ in range(s['cfc']):
        rid = r.raw(3); flags = r.u32(); t = r.u8(); ver = r.u8()
        ls = t >> 6
        rd = {0: r.u8, 1: r.u16, 2: r.u32}[ls]
        l1 = rd(); l2 = rd()
        data = r.raw(l1)
        if l2:
            data = zlib.decompress(data)
        yield rid, flags, t & 0x3F, ver, data


if __name__ == '__main__':
    s = load(sys.argv[1])
    print(s['h'], s['formVersion'], s['gameVersion'], len(s['plugins']), len(s['light']), len(s['formids']), s['cfc'])
    for rid, flags, t, ver, data in change_forms(s):
        if rid == b'\x40\x00\x07':
            print('player NPC_ change form type', t, 'ver', ver, 'flags %08X' % flags, 'len', len(data))
            open(sys.argv[2], 'wb').write(data)
