"""Bake the player's face from a Fallout 4 save into MQ101PlayerSpouseFemale (Fallout4.esm 000A7D35),
the NPC the game copies when you pick the female body at the Vault 111 mirror.

usage: python build_face_plugin.py <save.fos> <out.esp>
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import esp, fos

DATA = r'D:\SteamLibrary\steamapps\common\Fallout 4\Data'
SPOUSE_F = 0x0A7D35
HUMAN_RACE = 0x013746


def vsval(r):
    b0 = r.b[r.p]
    n = (b0 & 3) + 1
    v = int.from_bytes(r.b[r.p:r.p + n], 'little') >> 2
    r.p += n
    return v


def parse_face(s):
    """Player NPC_ change form -> dict. Layout verified against vanilla Nora's ESM record."""
    flags, d = next((fl, data) for rid, fl, t, v, data in fos.change_forms(s) if rid == b'\x40\x00\x07')
    assert flags & 0x800, 'player change form has no face data'
    r = fos.R(d)
    n = vsval(r)
    r.p += 4 * n                              # factions: refID + rank
    name = r.ws()
    rid = lambda: fos.refid(s, r.raw(3))
    f = {'name': name}
    assert r.u8() == 1 and r.u8() == 1, 'unexpected face flags'
    f['hair_color'] = rid()
    f['face_texture'] = rid()
    f['tex_light'] = r.raw(4)
    f['unknown_ref'] = rid()
    f['parts'] = [rid() for _ in range(vsval(r))]
    assert r.u8() == 1
    f['morphs'] = [(r.u32(), r.f32()) for _ in range(r.u32())]
    f['regions'] = [(r.u32(), r.raw(36)) for _ in range(r.u32())]
    f['tints'] = [(r.u16(), r.raw(4), r.f32()) for _ in range(r.u32())]
    f['mrsv'] = [r.f32() for _ in range(r.u32())]
    f['weight'] = [r.f32() for _ in range(3)]
    assert r.p == len(d), 'face block not fully consumed (%d of %d)' % (r.p, len(d))
    assert f['face_texture'] == 0 and f['unknown_ref'] == 0, 'face texture set / extra ref not handled'
    return f


def plugin_of(s, fid):
    hi = fid >> 24
    if hi == 0xFE:
        return s['light'][(fid >> 12) & 0xFFF], fid & 0xFFF
    assert hi != 0xFF, 'created form in face data'
    return s['plugins'][hi], fid & 0xFFFFFF


def find_record(path, rtype, fid_local, master='Fallout4.esm'):
    b = open(path, 'rb').read()
    ms = esp.masters(b)
    want_hi = ms.index(master) if master in ms else (0 if os.path.basename(path) == master else None)
    if want_hi is None:
        return None
    found = None
    for t, fid, fl, off, raw in esp.walk(b):
        if t == rtype and fid == (want_hi << 24 | fid_local):
            found = (b[off:off + 24], fl, esp.data(fl, raw))
    return found


def tint_options(race_data, fo4_hi, clfm_colors):
    """Female tint options: index -> (type, [(rgb, template_index)]).
    type 1 = has template colors (TEND = value, RGBA, template index); type 2 = value only."""
    subs = list(esp.subs(race_data))
    fem_start = max(i for i, (st, v) in enumerate(subs) if st == b'FNAM' and not v)
    opts, cur = {}, None
    for st, v in subs[fem_start:]:
        if st == b'TETI':
            cur = int.from_bytes(v[2:4], 'little'); opts[cur] = (2, [])
        elif cur is not None and st == b'TTEC':
            tmpl = []
            for o in range(0, len(v) - 13, 14):
                fid, alpha, ti = struct.unpack_from('<IfH', v, o)
                if fid >> 24 == fo4_hi and fid & 0xFFFFFF in clfm_colors:
                    tmpl.append((clfm_colors[fid & 0xFFFFFF][:3], ti))
            opts[cur] = (1, tmpl)
        elif st not in (b'TTGP', b'TTEF', b'TTET', b'TTED', b'TTEB', b'TTGE'):
            cur = None
    return opts


def sub(t, v):
    return t + struct.pack('<H', len(v)) + v


def main(save, out):
    s = fos.load(save)
    f = parse_face(s)
    assert s['h']['sex'] == 1, 'latest save character is not female'

    # Masters: Fallout4.esm first, then every other plugin the face references, in save load order.
    refs = [f['hair_color']] + f['parts']
    names = ['Fallout4.esm']
    order = s['plugins'] + s['light']
    for fid in refs:
        n, _ = plugin_of(s, fid)
        if n not in names:
            names.append(n)
    names = ['Fallout4.esm'] + sorted(names[1:], key=order.index)
    def local(fid):
        n, low = plugin_of(s, fid)
        return struct.pack('<I', names.index(n) << 24 | low)

    hdr, fl, npc = find_record(os.path.join(DATA, 'Fallout4.esm'), b'NPC_', SPOUSE_F)
    fo4 = open(os.path.join(DATA, 'Fallout4.esm'), 'rb').read()
    clfm = {}
    for t, fid, rfl, off, raw in esp.walk(fo4):
        if t == b'CLFM':
            c = dict(esp.subs(esp.data(rfl, raw))).get(b'CNAM')
            if c:
                clfm[fid] = c
    # The winning HumanRace (last in load order) defines the tint options.
    race = None
    for n in s['plugins']:
        p = os.path.join(DATA, n)
        if os.path.exists(p):
            r = find_record(p, b'RACE', HUMAN_RACE)
            if r:
                race = (n, r[2], esp.masters(open(p, 'rb').read()) if n != 'Fallout4.esm' else [])
    fo4_hi = race[2].index('Fallout4.esm') if race[2] else 0
    opts = tint_options(race[1], fo4_hi, clfm)

    tints = []
    for idx, col, val in f['tints']:
        if val <= 0 and idx != 0x490:
            continue
        assert idx in opts, 'tint %X not in %s HumanRace' % (idx, race[0])
        t, tmpl = opts[idx]
        pct = max(0, min(100, round(val * 100)))
        tints.append(sub(b'TETI', struct.pack('<HH', t, idx)))
        if t == 1:
            # The save keeps only the resolved colour; recover the swatch it came from when one matches.
            ti = next((i for rgb, i in tmpl if rgb == col[:3]), 0xFFFF)
            tints.append(sub(b'TEND', bytes([pct]) + col + struct.pack('<H', ti)))
        else:
            tints.append(sub(b'TEND', bytes([pct])))

    orig = dict(esp.subs(npc))
    qnam = orig.get(b'QNAM')
    if not (qnam and bytes(round(x * 255) for x in struct.unpack('<4f', qnam)) == f['tex_light']):
        qnam = struct.pack('<4f', *(c / 255 for c in f['tex_light']))

    new = {
        b'PNAM': [sub(b'PNAM', local(p)) for p in f['parts']],
        b'HCLF': [sub(b'HCLF', local(f['hair_color']))],
        b'MWGT': [sub(b'MWGT', struct.pack('<3f', *f['weight']))],
        b'QNAM': [sub(b'QNAM', qnam)],
        b'MSDK': [sub(b'MSDK', b''.join(struct.pack('<I', k) for k, v in f['morphs'])),
                  sub(b'MSDV', b''.join(struct.pack('<f', v) for k, v in f['morphs']))],
        b'TETI': tints,
        b'MRSV': [sub(b'MRSV', struct.pack('<%df' % len(f['mrsv']), *f['mrsv']))],
        b'FMRI': [x for i, v in f['regions'] for x in (sub(b'FMRI', struct.pack('<I', i)), sub(b'FMRS', v))],
    }
    groups = {b'PNAM': b'PNAM', b'HCLF': b'HCLF', b'MWGT': b'MWGT', b'QNAM': b'QNAM', b'MSDK': b'MSDK',
              b'MSDV': b'MSDK', b'TETI': b'TETI', b'TEND': b'TETI', b'MRSV': b'MRSV', b'FMRI': b'FMRI', b'FMRS': b'FMRI'}
    body, done = b'', set()
    for st, v in esp.subs(npc):
        g = groups.get(st)
        if g is None:
            body += sub(st, v)
        elif g not in done:
            body += b''.join(new[g]); done.add(g)
    assert done == set(new), 'record layout changed: %s' % (set(new) - done)

    # Record header: keep vanilla's, drop compression flag, point at master 0.
    rflags = fl & ~0x40000
    rec = b'NPC_' + struct.pack('<II', len(body), rflags) + hdr[12:] + body
    grup = b'GRUP' + struct.pack('<I', 24 + len(rec)) + b'NPC_' + struct.pack('<IHHI', 0, 0, 0, 0) + rec
    th = sub(b'HEDR', struct.pack('<fII', 1.0, 1, 0x800)) + sub(b'CNAM', b'Claude\0')
    th += sub(b'SNAM', ('Default female face at the Vault 111 mirror, baked from save character "%s".\0' % f['name']).encode())
    for n in names:
        th += sub(b'MAST', n.encode() + b'\0') + sub(b'DATA', b'\0' * 8)
    tes4 = b'TES4' + struct.pack('<IIIIHH', len(th), 0x200, 0, 0, 131, 0) + th
    open(out, 'wb').write(tes4 + grup)
    print('wrote', out, 'masters', names, 'race tints from', race[0])
    print('parts', len(f['parts']), 'morphs', len(f['morphs']), 'regions', len(f['regions']),
          'tints', len(tints) // 2, 'weight', [round(w, 3) for w in f['weight']])


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
