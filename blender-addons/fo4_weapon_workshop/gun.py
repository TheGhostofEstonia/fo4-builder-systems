"""Ballistic rifle profile.

Each weapon part (receiver, barrel, stock, magazine, sights) is a Blender
collection modelled in assembled weapon space: grip at the origin, muzzle
along +Y, Z up, scene metres. Each part is written into a copy of the
matching base-game Combat Rifle part NIF, which keeps the connect points,
animated nodes (bolt, magazine) and drop collision the animations expect.

Records written (one standalone plugin, master Fallout4.esm):
  WEAP  weapon, cloned from CombatRifle (animations, aim model, sounds)
  AMMO  ammunition, cloned from .45 rounds, firing our projectile
  PROJ  projectile, cloned from the fast plasma bolt (visible missile)
  LIGH  projectile light,  EXPL  impact splash (cloned from the molotov)
  KYWD  mod association keyword, so only our parts show at the bench
  OMOD + MISC + COBJ per part option (workbench mod, loose mod, recipe)
  COBJ  weapon and ammo recipes at the chemistry station
"""
import hashlib
import io
import json
import msvcrt
import os
import re
import struct
import sys
import tempfile
from pathlib import Path

import bpy

from . import publish, slag_fx

# Base-game donors (Fallout4.esm FormIDs).
WEAPON = 0xDF42E        # CombatRifle
AMMO = 0x1F66A          # Ammo45Caliber
PROJECTILE = 0x127793   # PlasmaProjectileSmallFast
LIGHT = 0x125C9C        # WeapLightPlasma
EXPLOSION = 0x1D412E    # ExplosionMolotovCocktail
MA_COMBAT_RIFLE = 0x1790F7
MA_MATERIAL_SWAPS = 0x24A0D7
DT_FIRE = 0x60A82
MUZZLE_FLASH = ('Effects\\MuzBigGun.nif', 0x4B29)   # model and light used by the Junk Jet fire round
CHEM_BENCH, CHEM_UTILITY = 0x102158, 0x6980C
STEEL, OIL, ADHESIVE, SCREWS = 0x1FABD, 0x1FAB4, 0x1FAA5, 0x3D294

# slot: (label, donor OMOD, base-game part NIF, connect point on the receiver)
SLOTS = {
    'RECEIVER': ('Receiver', 0xA7679, 'weapons/combatshotgun/combatrifle.nif', None),
    'BARREL': ('Barrel', 0xA7684, 'weapons/combatshotgun/combatriflebarrelshort.nif', 'P-Barrel'),
    'STOCK': ('Stock and grip', 0xA767E, 'weapons/combatshotgun/stockshort.nif', 'P-Grip'),
    'MAGAZINE': ('Magazine', 0x1483D6, 'weapons/combatshotgun/combatriflemagmedium.nif', 'P-Mag'),
    'SIGHTS': ('Sights', 0xDF42F, 'weapons/combatshotgun/combatriflesightsiron.nif', 'P-Scope'),
}
RECEIVER_NODE, BOLT_NODE = 'CombatShotgunReceiver', 'WeaponBolt'

# Local FormIDs. Keep part options in the same order once a weapon is released.
UNITS_PER_METRE = 69.99125   # workshop mesh writer scale (PyNifly FO4 Havok factor)

ID = dict(weapon=0x800, ammo=0x801, projectile=0x802, light=0x803, explosion=0x804,
          keyword=0x805, weapon_recipe=0x806, ammo_recipe=0x807)
MOD_ID, LOOSE_ID, MOD_RECIPE_ID = 0x900, 0xA00, 0xB00

u32 = lambda v: struct.pack('<I', v)


# ---------- geometry ----------

def _world(doc):
    """World translation of every named node (rotations are checked to be identity)."""
    parent = {}
    for b in doc.blocks:
        for c in getattr(b, 'children', []) or []:
            if c is not None:
                parent[id(c)] = b
    def pos(node):
        t = [0.0, 0.0, 0.0]
        while node is not None:
            r = node.rotation
            if abs(r.m_11 - 1) + abs(r.m_22 - 1) + abs(r.m_33 - 1) > 1e-4:
                raise ValueError('Rotated part node: ' + node.name)
            t = [t[0] + node.translation.x, t[1] + node.translation.y, t[2] + node.translation.z]
            node = parent.get(id(node))
        return t
    return {b.name: pos(b) for b in doc.blocks if type(b).__name__ == 'NiNode'}


def attach_offsets(codec, receiver_raw):
    """Weapon-space origin of each part: receiver connect points (parent node + point offset)."""
    doc = codec.from_stream(io.BytesIO(receiver_raw))
    nodes = _world(doc)
    cpa, = [b for b in doc.blocks if type(b).__name__ == 'BSConnectPoint::Parents']
    points = {}
    for c in cpa.connect_points:
        base = nodes[str(c.parent)]
        points[str(c.name)] = [base[0] + c.translation.x, base[1] + c.translation.y, base[2] + c.translation.z]
    offsets = {s: points[cp] for s, (_, _, _, cp) in SLOTS.items() if cp}
    offsets['RECEIVER'] = nodes[RECEIVER_NODE]
    offsets['BOLT'] = nodes[BOLT_NODE]
    return offsets


def part_top(codec, raw, skip=None):
    """Highest vertex height (game units, part space) of a NIF, ignoring the subtree under node `skip`."""
    doc = codec.from_stream(io.BytesIO(raw))
    parent = {}
    for b in doc.blocks:
        for c in getattr(b, 'children', []) or []:
            if c is not None:
                parent[id(c)] = b
    top = None
    for shape in doc.blocks:
        if type(shape).__name__ != 'BSTriShape':
            continue
        z, node = 0.0, shape
        while node is not None and node.name != skip:
            z += node.translation.z
            node = parent.get(id(node))
        if node is not None:   # inside the skipped subtree
            continue
        high = max(float(v.vertex.z) for v in shape.vertex_data) + z
        top = high if top is None else max(top, high)
    if top is None:
        raise ValueError('Part has no geometry to measure.')
    return top


def art(context, collection, game, work):
    """Write one collection with the workshop mesh writer. Returns (NIF bytes, min xyz, max xyz) in game units."""
    path = Path(work) / 'Art.nif'
    bounds, count = publish.build_art(context, collection, path, game)
    box = struct.unpack('<6h', bounds)
    return path.read_bytes(), count, box[:3], box[3:]


def splice(codec, donor_raw, placements, muzzle_y=None):
    """Replace all display geometry of a base-game part NIF.

    placements: [(node name or None for root, art NIF bytes, shape count, weapon-space origin of that node)].
    muzzle_y: for barrels, move the projectile and muzzle connect points to the barrel end.
    """
    doc = codec.from_stream(io.BytesIO(donor_raw))
    root = doc.roots[0]
    named = {b.name: b for b in doc.blocks if type(b).__name__ == 'NiNode'}
    added = {}
    for node, raw, count, origin in placements:
        artwork = codec.from_stream(io.BytesIO(raw))
        for block in artwork.blocks:
            block._context = doc   # nifgen resolves links through the owning document
        shapes = list(artwork.roots[0].children)
        if len(shapes) != count:
            raise ValueError('Mesh writer lost part of the artwork.')
        for s in shapes:   # vertices are in weapon space; move them into the node's space
            s.translation.x -= origin[0]; s.translation.y -= origin[1]; s.translation.z -= origin[2]
        added.setdefault(id(named[node]) if node else id(root), []).extend(shapes)
    for b in doc.blocks:
        kids = getattr(b, 'children', None)
        if kids is None or type(b).__name__ not in ('NiNode', 'BSFadeNode'):
            continue
        keep = [c for c in kids if c is not None and type(c).__name__ != 'BSTriShape'] + added.pop(id(b), [])
        if len(keep) != len(kids) or keep != list(kids):
            b.num_children = len(keep)
            b.reset_field('children')
            b.children[:] = keep
    if added:
        raise ValueError('Artwork target node missing in the base part.')
    if muzzle_y is not None:
        cpa, = [b for b in doc.blocks if type(b).__name__ == 'BSConnectPoint::Parents']
        for c in cpa.connect_points:
            if str(c.name) in ('P-ProjectileNode', 'P-Muzzle'):
                c.translation.y = muzzle_y
    out = io.BytesIO()
    codec.to_stream(doc, out)
    data = out.getvalue()
    codec.from_stream(io.BytesIO(data))   # must parse back
    return data


# ---------- records ----------

def zstr(text):
    return text.encode('utf-8') + b'\0'


def sub(tag, data):
    from game_test.plugin_records import sub as _sub
    return _sub(tag, data)


def clone(record, changes, drop=()):
    """Donor subrecords with replacements; MODT/texture hashes are dropped because models change."""
    out = []
    for tag, value in record.subs():
        if tag in drop or tag in (b'MODT', b'NAM2'):
            continue
        out.append(sub(tag, changes.get(tag, value)))
    return b''.join(out)


def prop_float(prop, value, func=1):
    """OMOD property on a float (func 0 = set, 1 = multiply-add)."""
    return struct.pack('<IIIfII', 1, func, prop, value, 0, 0)


def prop_int(prop, value):
    return struct.pack('<IIIIIf', 0, 0, prop, value, 0, 0.0)


def part_props(part):
    """Plain stat settings of a part option -> OMOD properties (xEdit property numbers)."""
    props = []
    if part.damage_pct: props.append(prop_float(28, part.damage_pct / 100))       # AttackDamage
    if part.range_pct:
        props += [prop_float(2, part.range_pct / 100), prop_float(3, part.range_pct / 100)]  # Min/MaxRange
    if part.weight_pct: props.append(prop_float(30, part.weight_pct / 100))        # Weight
    if part.capacity: props.append(prop_int(12, part.capacity))                    # AmmoCapacity
    if part.rpm: props.append(prop_float(4, 60.0 / part.rpm, func=0))              # AttackDelaySec
    return props


def build_records(cfg, donors, stem, paths, parts):
    """Return the plugin bytes. donors: {FormID: Record}; parts: [(part, slot index)]."""
    from game_test.plugin_records import Record, packed, group
    tail = donors[WEAPON].tail
    # Local IDs live in this plugin's own index (01, after its single master); TES4 keeps 0.
    rec = lambda tag, fid, payload, flags=0: packed(Record(tag, (0x01000000 | fid) if fid else 0, flags, payload, tail))
    local = lambda fid: 0x01000000 | fid
    ma = local(ID['keyword'])
    groups = {}
    add = lambda tag, data: groups.setdefault(tag, []).append(data)

    add(b'KYWD', rec(b'KYWD', ID['keyword'], sub('EDID', zstr('ma_' + stem)) + sub('CNAM', bytes.fromhex('ffffff00')) + sub('TNAM', u32(5))))

    # Light: orange-white glow travelling with the round.
    light = donors[LIGHT]
    data = bytearray(dict(light.subs())[b'DATA'])
    data[8:12] = bytes(round(c * 255) for c in cfg.glow_color) + b'\0'
    add(b'LIGH', rec(b'LIGH', ID['light'], clone(light, {b'EDID': zstr(stem + '_Light'), b'DATA': bytes(data)}), light.flags))

    # Impact splash.
    expl = donors[EXPLOSION]
    data = bytearray(dict(expl.subs())[b'DATA'])
    struct.pack_into('<I', data, 0, local(ID['light']))
    if not cfg.burning_pool:
        struct.pack_into('<I', data, 16, 0)                                  # placed object (fire hazard)
    struct.pack_into('<5f', data, 24, 0.0, cfg.splash_damage, 16.0, 64.0, 0.0)   # force, damage, inner, outer, IS radius
    add(b'EXPL', rec(b'EXPL', ID['explosion'], clone(expl, {b'EDID': zstr(stem + '_Splash'), b'MODL': zstr(paths['splash'])}, drop=(b'MNAM',)), expl.flags))

    # Projectile.
    proj = donors[PROJECTILE]
    data = bytearray(dict(proj.subs())[b'DNAM'])
    flags, = struct.unpack_from('<H', data, 0)
    struct.pack_into('<H', data, 0, flags | 0x2)                             # Explosion on impact
    struct.pack_into('<3f', data, 4, cfg.gravity, cfg.speed, 15000.0)       # gravity, speed, range
    struct.pack_into('<II', data, 16, local(ID['light']), MUZZLE_FLASH[1])
    struct.pack_into('<I', data, 32, local(ID['explosion']))
    add(b'PROJ', rec(b'PROJ', ID['projectile'], clone(proj, {b'EDID': zstr(stem + '_Projectile'), b'MODL': zstr(paths['projectile']),
                                                             b'NAM1': zstr(MUZZLE_FLASH[0])}), proj.flags))

    # Ammunition (no casing: slag leaves none).
    ammo = donors[AMMO]
    dnam = struct.pack('<IB3sfI', local(ID['projectile']), 0, b'\0\0\0', 0.0, 0)
    add(b'AMMO', rec(b'AMMO', ID['ammo'], clone(ammo, {b'EDID': zstr(stem + '_Ammo'), b'FULL': zstr(cfg.ammo_name.strip()),
                                                       b'ONAM': zstr(cfg.ammo_name.strip()), b'DNAM': dnam},
                                                drop=(b'DESC', b'NAM1')), ammo.flags))

    # Parts: OMOD + loose MISC + recipe for every option, default options form the weapon template.
    ingredients = struct.pack('<8I', STEEL, 2, SCREWS, 1, ADHESIVE, 1, OIL, 1)
    template = []
    for i, (part, slot) in enumerate(parts):
        donor = donors[SLOTS[part.slot][1]]
        head, ops = publish.mod_operations(donor)
        loose = donors[struct.unpack('<I', dict(donor.subs())[b'LNAM'])[0]]
        editor = f'{stem}_{part.slot.title()}{i:02}'
        name = part.name.strip()
        add(b'OMOD', rec(b'OMOD', MOD_ID + i, clone(donor, {
            b'EDID': zstr(editor), b'FULL': zstr(name), b'DESC': zstr(part.description.strip() or name),
            b'MODL': zstr(paths['parts'][i]), b'MNAM': u32(ma), b'LNAM': u32(local(LOOSE_ID + i)),
            b'DATA': publish.encode_operations(head, ops + part_props(part))}), donor.flags))
        add(b'MISC', rec(b'MISC', LOOSE_ID + i, clone(loose, {b'EDID': zstr('miscmod_' + editor),
                                                             b'FULL': zstr(cfg.title.strip() + ' - ' + name)}), loose.flags))
        add(b'COBJ', rec(b'COBJ', MOD_RECIPE_ID + i, sub('EDID', zstr('co_' + editor)) + sub('FVPA', ingredients) +
                         sub('CNAM', u32(local(MOD_ID + i))) + sub('INTV', struct.pack('<H', 1))))
        if slot == 0:
            template.append(struct.pack('<IBBB', local(MOD_ID + i), 0, 0, 1))

    # Weapon.
    weapon = donors[WEAPON]
    obts = struct.pack('<IIBBBBhBBBB', len(template), 0, 0, 0, 0, 0, -1, 1, 0, 0, 0) + b''.join(template)
    donor_fields = dict(weapon.subs())
    kws = [k for k in struct.unpack(f'<{len(donor_fields[b"KWDA"]) // 4}I', donor_fields[b'KWDA']) if k != MA_MATERIAL_SWAPS]
    kws = [ma if k == MA_COMBAT_RIFLE else k for k in kws]
    fields, skipping = [], False
    for tag, value in weapon.subs():
        if tag == b'OBTE':
            fields += [sub('OBTE', u32(1)), sub('OBTF', b''), sub('FULL', zstr(cfg.title.strip())), sub('OBTS', obts), sub('STOP', b'')]
            skipping = True
        if skipping:
            skipping = tag != b'STOP'
            continue
        if tag in (b'MODT', b'INRD', b'DESC'):
            continue
        if tag == b'EDID': value = zstr(stem)
        elif tag == b'FULL': value = zstr(cfg.title.strip())
        elif tag == b'KWDA': value = b''.join(map(u32, kws))
        elif tag == b'KSIZ': value = u32(len(kws))
        elif tag == b'DNAM':
            d = bytearray(value)
            struct.pack_into('<I', d, 0, local(ID['ammo']))
            struct.pack_into('<f', d, 24, 60.0 / cfg.rpm)                     # attack delay
            struct.pack_into('<I', d, 48, struct.unpack_from('<I', d, 48)[0] | 0x01000000)   # disable shells
            struct.pack_into('<H', d, 52, cfg.capacity)
            struct.pack_into('<fIH', d, 59, cfg.weight, cfg.value, cfg.damage)
            value = bytes(d)
        fields.append(sub(tag, value))
    if cfg.fire_damage:
        fields.append(sub('DAMA', struct.pack('<II', DT_FIRE, cfg.fire_damage)))
    add(b'WEAP', rec(b'WEAP', ID['weapon'], b''.join(fields), weapon.flags))

    # Weapon and ammo recipes at the chemistry station (Utility).
    bench = sub('BNAM', u32(CHEM_BENCH)) + sub('FNAM', u32(CHEM_UTILITY))
    add(b'COBJ', rec(b'COBJ', ID['weapon_recipe'], sub('EDID', zstr('co_' + stem)) +
                     sub('FVPA', struct.pack('<8I', STEEL, 10, SCREWS, 4, ADHESIVE, 3, OIL, 2)) +
                     sub('CNAM', u32(local(ID['weapon']))) + bench + sub('INTV', struct.pack('<H', 1))))
    add(b'COBJ', rec(b'COBJ', ID['ammo_recipe'], sub('EDID', zstr('co_' + stem + '_Ammo')) +
                     sub('FVPA', struct.pack('<4I', STEEL, 1, OIL, 1)) +
                     sub('CNAM', u32(local(ID['ammo']))) + bench + sub('INTV', struct.pack('<H', cfg.ammo_per_craft))))

    order = [b'KYWD', b'LIGH', b'MISC', b'WEAP', b'AMMO', b'PROJ', b'EXPL', b'COBJ', b'OMOD']
    count = sum(len(groups[t]) for t in order)
    header = (sub('HEDR', struct.pack('<fII', 1.0, count, MOD_RECIPE_ID + len(parts))) +
              sub('CNAM', zstr('Fallout Weapon Workshop')) + sub('MAST', zstr('Fallout4.esm')) + sub('DATA', bytes(8)))
    return rec(b'TES4', 0, header) + b''.join(group(t, 0, b''.join(groups[t])) for t in order)


# ---------- export ----------

def publish_gun(context):
    from fo4_effect_workshop import native
    cfg = context.scene.fo4_gun
    game = Path(bpy.path.abspath(cfg.game)).resolve()
    pipeline = str(game / 'Tools/FalloutAnimationPipeline')
    if pipeline not in sys.path:
        sys.path.insert(0, pipeline)
    from ba2_assets import read_asset
    from game_test.plugin_records import records
    from installation import transact, digest, enabled_lists

    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,40}', cfg.asset_id) or not cfg.title.strip() or not cfg.ammo_name.strip():
        raise ValueError('Use a letter-led Asset ID (letters, digits, underscores), a weapon name and an ammo name.')
    parts, seen = [], {}
    for part in cfg.parts:
        if not part.art or not part.name.strip():
            raise ValueError('Every part option needs a name and an artwork collection.')
        parts.append((part, seen.get(part.slot, 0)))
        seen[part.slot] = seen.get(part.slot, 0) + 1
    missing = [SLOTS[s][0] for s in SLOTS if s not in seen]
    if missing:
        raise ValueError('Add a part option for: ' + ', '.join(missing))

    data = Path(bpy.path.abspath(cfg.output)).resolve() if cfg.output else game / 'Data'
    stem = 'UPTW_' + cfg.asset_id
    target = data / (stem + '.esp')
    meshes = game / 'Data/Fallout4 - Meshes.ba2'
    folder = 'Weapons\\' + stem
    paths = {'parts': [f'{folder}\\{p.slot.title()}{i:02}.nif' for i, (p, _) in enumerate(parts)],
             'projectile': f'Effects\\{stem}\\SlagProjectile.nif', 'splash': f'Effects\\{stem}\\SlagSplash.nif'}
    hist = game / 'Tools/BlenderWeaponWorkshop/exports' / hashlib.sha256(str(data).casefold().encode()).hexdigest()[:16]
    hist.mkdir(parents=True, exist_ok=True)
    manifest = hist / (stem + '.json')
    codec = native.dependencies(game)
    changes = {}
    with (hist / 'publish.lock').open('a+b') as lock:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        wanted = {WEAPON, AMMO, PROJECTILE, LIGHT, EXPLOSION, *(s[1] for s in SLOTS.values())}
        donors = {r.form_id: r for r in records(game / 'Data/Fallout4.esm', {b'WEAP', b'AMMO', b'PROJ', b'LIGH', b'EXPL', b'OMOD'})
                  if r.form_id in wanted}
        loose_ids = {struct.unpack('<I', dict(donors[s[1]].subs())[b'LNAM'])[0] for s in SLOTS.values()}
        donors.update({r.form_id: r for r in records(game / 'Data/Fallout4.esm', {b'MISC'}) if r.form_id in loose_ids})
        donor_nifs = {s: read_asset(meshes, 'meshes/' + v[2]) for s, v in SLOTS.items()}
        offsets = attach_offsets(codec, donor_nifs['RECEIVER'])

        sight_shift = 0.0
        with tempfile.TemporaryDirectory() as work:
            for i, (part, _) in enumerate(parts):
                raw, count, lo, hi = art(context, part.art, game, work)
                origin = list(offsets[part.slot])
                if part.slot == 'SIGHTS' and cfg.align_sights:
                    # The Combat Rifle aim animation looks over the top of its rear sight. Move the
                    # sights so their highest point matches it (the base front sight is excluded).
                    aim = part_top(codec, donor_nifs['SIGHTS'], skip='CFrontSight') + origin[2]
                    shift = aim - part_top(codec, raw)
                    origin[2] -= shift
                    sight_shift = round(shift / UNITS_PER_METRE * 1000, 1)
                placements = [(RECEIVER_NODE if part.slot == 'RECEIVER' else None, raw, count, origin)]
                if part.slot == 'RECEIVER' and part.bolt:
                    braw, bcount, _, _ = art(context, part.bolt, game, work)
                    placements.append((BOLT_NODE, braw, bcount, offsets['BOLT']))
                muzzle = hi[1] - offsets['BARREL'][1] if part.slot == 'BARREL' else None
                changes[data / 'Meshes' / paths['parts'][i]] = splice(codec, donor_nifs[part.slot], placements, muzzle)

        texconv = game / 'Tools/Elric/texconv.exe'
        for rel, dds in slag_fx.textures(texconv, f'Effects\\{stem}').items():
            changes[data / rel] = dds
        changes[data / 'Meshes' / paths['projectile']] = slag_fx.projectile(
            codec, read_asset(meshes, slag_fx.PROJECTILE_NIF), f'Effects\\{stem}', list(cfg.glow_color))
        changes[data / 'Meshes' / paths['splash']] = slag_fx.splash(codec, read_asset(meshes, slag_fx.SPLASH_NIF), cfg.splash_scale)
        changes[target] = build_records(cfg, donors, stem, paths, parts)

        # Read the plugin back before installing anything.
        with tempfile.TemporaryDirectory() as work:
            probe = Path(work) / target.name
            probe.write_bytes(changes[target])
            got = {}
            for r in records(probe):
                got.setdefault(r.signature, []).append(r)
            weap, = got[b'WEAP']
            if weap.editor_id != stem or len(got[b'OMOD']) != len(parts) or len(got[b'COBJ']) != len(parts) + 2:
                raise ValueError('Plugin read-back failed.')

        previous = json.loads(manifest.read_text()) if manifest.exists() else {}
        for path, raw in changes.items():
            if not path.resolve().is_relative_to(data):
                raise ValueError('Output escapes Data.')
            if path.exists() and path.read_bytes() != raw and previous.get(str(path)) != digest(path):
                raise ValueError('Existing file was edited outside this exporter: ' + str(path))
        changes[manifest] = json.dumps({str(p): hashlib.sha256(b).hexdigest() for p, b in changes.items()}, indent=2).encode()
        if cfg.enable and data == (game / 'Data').resolve():
            local_app = Path(os.environ['LOCALAPPDATA']) / 'Fallout4'
            for path, raw in enabled_lists(local_app, target.name).items():
                lines = path.read_text(encoding='utf-8-sig').casefold().splitlines() if path.exists() else []
                entry = ('*' if path.name.lower() == 'plugins.txt' else '') + target.name.casefold()
                if entry not in lines:
                    changes[path] = raw
        changes = {p: b for p, b in changes.items() if not p.exists() or p.read_bytes() != b}
        receipt = transact(changes, history=hist / stem, label='Publish ' + stem)['receipt'] if changes else None
    return {'plugin': str(target), 'files': len(changes), 'receipt': receipt, 'sight_shift_mm': sight_shift}
