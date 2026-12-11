"""Clothing Studio data layer: fit a clothing NIF to the body, generate its records, give it to NPCs.

A clothing item is one Fallout 4 NIF. Fitting it to the BodySlide-built body (the one LooksMenu morphs):
  * an unskinned mesh gets the body's bones and skin weights (nearest body vertices), moved into skin space
    when it was modelled in game space (feet at 0);
  * every shape gets the body's LooksMenu morphs (nearest-vertex conform, or the mesh's own BODYTRI .tri when
    it has one), written as a BodySlide .tri next to the NIF and linked by a BODYTRI string on the NIF root,
    which is how LooksMenu morphs worn clothing along with each NPC's BodyGen body.
Outputs:
  Data/Meshes/ClothingStudio/<Item>/<Item>.nif + .tri
  Data/ClothingStudio.esp           light plugin: one ARMA + ARMO per item, one OTFT per dressed NPC
  Data/ClothingStudio_DISTR.ini     SPID gives each NPC its outfit; no NPC record is edited
  Data/Meshes/ClothingStudio/clothing_studio.json   items, NPC outfits and stable form IDs
"""
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
import json, math, os, struct, sys
import body_data as bd

PLUGIN = 'ClothingStudio.esp'
DISTR = 'ClothingStudio_DISTR.ini'
FOLDER = 'ClothingStudio'
HUMAN_RACE = 0x013746
EXTRA_RACES = (0x0EAFB6, 0x10BD65, 0x0E8D09)  # GhoulRace, SynthGen2Race, SynthGen1Race, as on vanilla clothing addons
ADDON_DNAM = bytes.fromhex('000000000200001700000000')  # vanilla clothing addon priorities/flags (AAClothesCasual)
FIRST_ID = 0x800
SLOT_NAMES = {30: 'Hair Top', 31: 'Hair Long', 32: 'Head', 33: 'Body', 34: 'Left Hand', 35: 'Right Hand',
              36: '[U] Torso', 37: '[U] Left Arm', 38: '[U] Right Arm', 39: '[U] Left Leg', 40: '[U] Right Leg',
              41: '[A] Torso', 42: '[A] Left Arm', 43: '[A] Right Arm', 44: '[A] Left Leg', 45: '[A] Right Leg',
              46: 'Headband', 47: 'Eyes', 48: 'Beard', 49: 'Mouth', 50: 'Neck', 51: 'Ring', 52: 'Scalp',
              53: 'Decapitation', 59: 'Shield', 60: 'Pip-Boy', 61: 'FX'}
STYLES = {
    'clothing': 'Clothing: the body shows under it, armor fits over it',
    'outfit': 'Full outfit: hides the body (mesh includes skin), no armor over it',
    'hat': 'Hat: hides the top of the hair',
    'custom': 'Custom biped slots',
}
REGIONS = ('Torso', 'Left Arm', 'Right Arm', 'Left Leg', 'Right Leg')  # [U] slots 36..40 in this order


def slots_text(slots):
    return ', '.join(str(s) for s in sorted(slots))


def parse_slots(text):
    """'33, 36-40' -> [33, 36, 37, 38, 39, 40]; raises ValueError outside 30..61."""
    slots = set()
    for part in text.replace(';', ',').split(','):
        part = part.strip()
        if not part: continue
        low, _, high = part.partition('-')
        for s in range(int(low), int(high or low) + 1):
            if not 30 <= s <= 61: raise ValueError(f'Biped slots are 30-61, not {s}.')
            slots.add(s)
    if not slots: raise ValueError('Give at least one biped slot.')
    return sorted(slots)


def mask(slots):
    return sum(1 << (s - 30) for s in set(slots))


def style_slots(style, covered=(), custom=()):
    """(item ARMO slots, addon ARMA slots). Vanilla patterns: fatigues 33+36-40/33+36-40, casual dress
    33+41-45/33+36-40, baseball hat 30+46/30. 'clothing' leaves slot 33 alone so the body keeps rendering."""
    if style == 'outfit': return [33, 41, 42, 43, 44, 45], [33, 36, 37, 38, 39, 40]
    if style == 'hat': return [30, 46], [30]
    if style == 'custom': return sorted(custom), sorted(custom)
    under = sorted({36 + REGIONS.index(r) for r in covered}) or [36]
    return under, under


# ---------------------------------------------------------------- transforms
def _apply(xf, p, translate=True):
    r, s = xf.rotation, xf.scale
    x = (r[0][0] * p[0] + r[0][1] * p[1] + r[0][2] * p[2]) * s
    y = (r[1][0] * p[0] + r[1][1] * p[1] + r[1][2] * p[2]) * s
    z = (r[2][0] * p[0] + r[2][1] * p[1] + r[2][2] * p[2]) * s
    if translate: t = xf.translation; x, y, z = x + t[0], y + t[1], z + t[2]
    return (x, y, z)


def _unapply(xf, p):
    """Inverse of a rigid scaled transform: R^T (p - t) / s."""
    r, t, s = xf.rotation, xf.translation, xf.scale
    q = (p[0] - t[0], p[1] - t[1], p[2] - t[2])
    return tuple((r[0][i] * q[0] + r[1][i] * q[1] + r[2][i] * q[2]) / s for i in range(3))


def _bbox(points):
    xs, ys, zs = zip(*points)
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def _overlap(a, b):
    v = 1.0
    for i in range(3):
        d = min(a[1][i], b[1][i]) - max(a[0][i], b[0][i])
        if d <= 0: return 0.0
        v *= d
    return v


class Grid:
    """Uniform hash grid over points for k-nearest queries."""

    def __init__(self, points, cell=3.0):
        self.points, self.cell, self.cells = points, cell, defaultdict(list)
        for i, (x, y, z) in enumerate(points): self.cells[(int(math.floor(x / cell)), int(math.floor(y / cell)), int(math.floor(z / cell)))].append(i)

    def nearest(self, p, k=4, limit=80):
        c = self.cell; cx, cy, cz = int(math.floor(p[0] / c)), int(math.floor(p[1] / c)), int(math.floor(p[2] / c))
        best = []
        for r in range(limit):
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    edge = abs(dx) == r or abs(dy) == r
                    for dz in ((range(-r, r + 1)) if edge else (-r, r) if r else (0,)):
                        for i in self.cells.get((cx + dx, cy + dy, cz + dz), ()):
                            q = self.points[i]
                            best.append(((q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 + (q[2] - p[2]) ** 2, i))
            if len(best) >= k:
                best.sort()
                if best[k - 1][0] <= (r * c) ** 2: break
        best.sort()
        return [(math.sqrt(d), i) for d, i in best[:k]]


# ---------------------------------------------------------------- reference body
def _nifly():
    if str(bd.PYNIFLY) not in sys.path: sys.path.insert(0, str(bd.PYNIFLY))
    from pyn import pynifly
    return pynifly


class Reference:
    """The BodySlide-built body: skin-space vertices, skin weights, bone binds and LooksMenu morphs."""

    def __init__(self, gender, data=bd.DATA):
        folder = data / 'Meshes/Actors/Character/CharacterAssets'
        self.nif = _nifly().NifFile(str(folder / (bd.BODY_MESH[gender] + '.nif')))
        tri = bd.read_tri(folder / (bd.BODY_MESH[gender] + '.tri'))
        candidates = [s for s in self.nif.shapes if s.name in tri and s.has_skin_instance]
        if not candidates: raise ValueError('The body mesh has no skinned shape with LooksMenu morphs.')
        shape = max(candidates, key=lambda s: len(s.verts))
        self.gender, self.verts = gender, [tuple(v) for v in shape.verts]
        self.g2s = shape.global_to_skin
        self.bones = list(shape.bone_names)
        self.bind = {b: self.nif.nodes[b].global_transform for b in self.bones if b in self.nif.nodes}
        self.stb = {b: shape.get_shape_skin_to_bone(b) for b in self.bones}
        self.weights = [[] for _ in self.verts]
        for bone, pairs in shape.bone_weights.items():
            for v, w in pairs:
                if v < len(self.weights) and w > 0: self.weights[v].append((bone, w))
        self.morph_names = sorted(tri[shape.name])
        self.vertex_morphs = [[] for _ in self.verts]
        for name, deltas in tri[shape.name].items():
            for v, dx, dy, dz in deltas:
                if v < len(self.verts): self.vertex_morphs[v].append((name, dx, dy, dz))
        self.grid = Grid(self.verts)
        self.skin_box = _bbox(self.verts)
        self.world_box = _bbox([self.to_world(v) for v in (self.skin_box[0], self.skin_box[1])])
        self.top = self.skin_box[1][2]

    def to_skin(self, p):
        return _apply(self.g2s, p)

    def to_world(self, p):
        return _unapply(self.g2s, p)

    def region(self, v):
        bone = max(self.weights[v], key=lambda bw: bw[1])[0] if self.weights[v] else ''
        for prefix, name in (('LArm', 'Left Arm'), ('RArm', 'Right Arm'), ('LLeg', 'Left Leg'), ('RLeg', 'Right Leg')):
            if bone.startswith(prefix): return name
        return 'Torso'


# ---------------------------------------------------------------- fitting
@dataclass
class FitShape:
    name: str
    verts: list
    tris: list
    uvs: list
    normals: list
    source: object            # pynifly shape (shader/alpha/property copy)
    g2s: object
    bones: list
    bind: dict
    stb: dict
    weights: dict             # bone -> [(vertex, weight)]
    partitions: list = None
    partition_tris: list = None
    morphs: dict = field(default_factory=dict)  # morph -> [(vertex, dx, dy, dz)]


@dataclass
class Fitted:
    gender: int
    shapes: list
    covered: list             # body regions the clothing sits on
    above: float              # share of vertices above the neck (hats)
    skin_material: bool       # the mesh brings its own skin (full outfit)
    notes: list
    source_nif: object = None

    def suggested_style(self):
        if self.skin_material: return 'outfit'
        if self.above > 0.5: return 'hat'
        return 'clothing'

    def preview_shapes(self):
        return [(s.verts, s.tris, s.morphs) for s in self.shapes]


def _skin_material(shape):
    text = (shape.shader.name or '').lower() + ' ' + ' '.join(str(v).lower() for v in shape.textures.values())
    return 'skin' in text and ('basehuman' in text or 'skintemplate' in text or 'character' in text)


def _source_tri(nif, data):
    """Morphs from the mesh's own BODYTRI .tri (BodySlide-built outfits), if present."""
    try:
        for extra in nif.rootNode.extra_data():
            if extra.name == 'BODYTRI' and extra.string_data:
                path = data / 'Meshes' / extra.string_data
                return bd.read_tri(path) if path.is_file() else {}
    except Exception: return {}
    return {}


def fit(path, reference, data=bd.DATA, k=4):
    """Fit a Fallout 4 clothing NIF to the reference body. Raises ValueError for unusable meshes."""
    nif = _nifly().NifFile(str(path))
    if nif.game != 'FO4': raise ValueError(f'{Path(path).name} is a {nif.game} mesh; Clothing Studio needs a Fallout 4 NIF.')
    shapes = [s for s in nif.shapes if s.tris and s.verts]
    if not shapes: raise ValueError(f'{Path(path).name} has no triangle shapes.')
    own_tri, notes = _source_tri(nif, data), []
    # Unskinned shapes: their game-space position decides whether they are already in skin space.
    loose = [_apply(s.transform, v) for s in shapes if not s.has_skin_instance for v in s.verts]
    to_skin = False
    if loose:
        box = _bbox(loose)
        in_skin, in_world = _overlap(box, reference.skin_box), _overlap(box, reference.world_box)
        if max(in_skin, in_world) <= 0: raise ValueError('The unskinned mesh does not overlap the body. Model it around the BodySlide-built body.')
        to_skin = in_world > in_skin
        notes.append('unskinned shapes moved from game space to skin space' if to_skin else 'unskinned shapes already sit in skin space')
    fitted, regions, above, total = [], defaultdict(int), 0, 0
    for s in shapes:
        skinned = s.has_skin_instance
        if skinned:
            verts = [tuple(v) for v in s.verts]; normals = [tuple(n) for n in s.normals] if s.normals else []
        else:
            verts = [_apply(s.transform, v) for v in s.verts]
            normals = [_apply(s.transform, n, False) for n in s.normals] if s.normals else []
            if to_skin:
                verts = [reference.to_skin(v) for v in verts]
                normals = [_apply(reference.g2s, n, False) for n in normals]
        accumulated = [defaultdict(lambda: [0.0, 0.0, 0.0]) for _ in verts]
        weights = defaultdict(list)
        # skinned meshes may use another skin frame than the body: compare positions in the body's skin space
        query = [reference.to_skin(_unapply(s.global_to_skin, v)) for v in verts] if skinned else verts
        for vi, p in enumerate(query):
            near = reference.grid.nearest(p, k)
            w = [1.0 / (d + 0.5) ** 2 for d, _ in near]; total_w = sum(w)
            regions[reference.region(near[0][1])] += 1
            above += p[2] > reference.top; total += 1  # the body mesh ends at the neck: anything higher is on the head
            acc = accumulated[vi]
            for (d, bi), wi in zip(near, w):
                f = wi / total_w
                for name, dx, dy, dz in reference.vertex_morphs[bi]:
                    a = acc[name]; a[0] += dx * f; a[1] += dy * f; a[2] += dz * f
            if not skinned:
                bones = defaultdict(float)
                for (d, bi), wi in zip(near, w):
                    for bone, bw in reference.weights[bi]: bones[bone] += bw * wi / total_w
                top = sorted(bones.items(), key=lambda kv: -kv[1])[:4]
                norm = sum(bw for _, bw in top) or 1.0
                for bone, bw in top: weights[bone].append((vi, bw / norm))
        morphs = defaultdict(list)
        for vi, acc in enumerate(accumulated):
            for name, (dx, dy, dz) in acc.items():
                if abs(dx) > 1e-4 or abs(dy) > 1e-4 or abs(dz) > 1e-4: morphs[name].append((vi, dx, dy, dz))
        # the mesh's own BodySlide morphs win; body morphs it lacks are conformed so every slider moves the clothing
        morphs = {**morphs, **own_tri.get(s.name, {})}
        if skinned:
            bones = list(s.bone_names)
            item = FitShape(s.name, verts, [tuple(t) for t in s.tris], list(s.uvs), normals, s, s.global_to_skin, bones,
                            {b: nif.nodes[b].global_transform for b in bones if b in nif.nodes},
                            {b: s.get_shape_skin_to_bone(b) for b in bones}, dict(s.bone_weights),
                            list(s.partitions) or None, list(s.partition_tris) or None, morphs)
        else:
            bones = [b for b in reference.bones if b in weights]
            item = FitShape(s.name, verts, [tuple(t) for t in s.tris], list(s.uvs), normals, s, reference.g2s, bones,
                            {b: reference.bind[b] for b in bones}, {b: reference.stb[b] for b in bones}, dict(weights), morphs=morphs)
        fitted.append(item)
    if own_tri: notes.append('the mesh\'s own BODYTRI morphs kept; body morphs it lacks were added')
    if any(not s.has_skin_instance for s in shapes): notes.append('skin weights copied from the nearest body vertices')
    covered = [r for r in REGIONS if regions[r] > 0.05 * total]
    return Fitted(reference.gender, fitted, covered, above / max(total, 1), any(_skin_material(s) for s in shapes), notes, nif)


# ---------------------------------------------------------------- outputs
def write_tri(path, shapes):
    """BodySlide TRIP file: [(shape name, {morph: [(vertex, dx, dy, dz)]})], then no UV morphs."""
    out = bytearray(b'PIRT' + struct.pack('<H', len(shapes)))
    for name, morphs in shapes:
        raw = name.encode('latin1'); out += bytes([len(raw)]) + raw + struct.pack('<H', len(morphs))
        for morph, deltas in sorted(morphs.items()):
            if len(deltas) > 0xFFFF: raise ValueError(f'{name} has too many vertices for a BodySlide tri file.')
            big = max((max(abs(dx), abs(dy), abs(dz)) for _, dx, dy, dz in deltas), default=0.0)
            mult = big / 32767 if big > 0 else 1.0
            raw = morph.encode('latin1'); out += bytes([len(raw)]) + raw + struct.pack('<fH', mult, len(deltas))
            for v, dx, dy, dz in deltas: out += struct.pack('<H3h', v, round(dx / mult), round(dy / mult), round(dz / mult))
    out += struct.pack('<H', 0)  # UV morph shape count: BodySlide always writes it and LooksMenu reads it
    Path(path).write_bytes(bytes(out))


def write_nif(fitted, path, tri_relative):
    """Skinned FO4 NIF with every fitted shape and a BODYTRI string pointing at tri_relative (from Meshes)."""
    pn = _nifly()
    from pyn.nifdefs import PynBufferTypes, NODEID_NONE
    nif = pn.NifFile(); nif.initialize('FO4', str(path), 'NiNode', 'Scene Root')
    for s in fitted.shapes:
        src = s.source
        if src.has_skin_instance:
            props = src.properties.copy()
            for f in ('nameID', 'controllerID', 'collisionID', 'skinInstanceID', 'shaderPropertyID', 'alphaPropertyID'):
                if hasattr(props, f): setattr(props, f, NODEID_NONE)
            new = nif.createShapeFromData(s.name, s.verts, s.tris, s.uvs, s.normals, props=props, use_type=src.properties.bufType)
        else:
            new = nif.createShapeFromData(s.name, s.verts, s.tris, s.uvs, s.normals, use_type=PynBufferTypes.BSSubIndexTriShapeBufType)
        new.shader.name = src.shader.name or ''
        new.shader._properties = src.shader.properties.copy(); new.save_shader_attributes()
        if src.has_alpha_property:
            new.has_alpha_property = True
            new.alpha_property.properties.flags = src.alpha_property.properties.flags
            new.alpha_property.properties.threshold = src.alpha_property.properties.threshold
            new.save_alpha_property()
        new.skin(); new.set_global_to_skin(s.g2s)
        for bone in s.bones: new.add_bone(bone, s.bind.get(bone))
        for bone in s.bones:
            new.set_skin_to_bone_xform(bone, s.stb[bone]); new.setShapeWeights(bone, s.weights.get(bone, []))
        if s.partitions: new.set_partitions(s.partitions, s.partition_tris)
        else: new.set_partitions([pn.FO4Segment(part_id=0, index=0)], [0] * len(s.tris))
    pn.NiStringExtraData.New(nif, name='BODYTRI', string_value=tri_relative, parent=nif.rootNode)
    nif.save()


def load_output(nif_path, tri_path):
    """Preview shapes [(verts, tris, morphs)] of a written item."""
    nif = _nifly().NifFile(str(nif_path)); tri = bd.read_tri(tri_path) if Path(tri_path).is_file() else {}
    return [([tuple(v) for v in s.verts], [tuple(t) for t in s.tris], tri.get(s.name, {})) for s in nif.shapes if s.tris]


# ---------------------------------------------------------------- outfits in the load order
def outfit_index(plugins, data=bd.DATA):
    """(ARMO slot masks, OTFT item lists, LVLI entry lists) keyed by (plugin.lower(), local id); later plugins win."""
    armor, outfits, lists = {}, {}, {}
    for plugin in plugins:
        path = data / plugin
        if not path.is_file(): continue
        try: masters, _, records = bd.plugin_records(path, {b'ARMO', b'OTFT', b'LVLI'})
        except Exception: continue
        key = lambda fid: (lambda o: (o[0].lower(), o[1]))(bd.owner_key(fid, masters, plugin))
        for rtype, formid, subs in records:
            if rtype == b'ARMO':
                bod2 = next((v for s, v in subs if s == b'BOD2'), b'')
                if len(bod2) >= 4: armor[key(formid)] = struct.unpack_from('<I', bod2)[0]
            elif rtype == b'OTFT':
                inam = next((v for s, v in subs if s == b'INAM'), b'')
                outfits[key(formid)] = [key(f) for f in struct.unpack('<%dI' % (len(inam) // 4), inam)]
            elif rtype == b'LVLI':
                lists[key(formid)] = [key(struct.unpack_from('<I', v, 4)[0]) for s, v in subs if s == b'LVLO' and len(v) >= 8]
    return armor, outfits, lists


def _slot_mask(key, index, depth=0):
    armor, _, lists = index
    if key in armor: return armor[key]
    result = 0
    if depth < 6:
        for k in lists.get(key, ()): result |= _slot_mask(k, index, depth + 1)
    return result


def kept_outfit_items(npc, new_mask, index):
    """Items of the NPC's default outfit that do not share a biped slot with the new clothing."""
    if not npc or not npc.outfit: return []
    return [k for k in index[1].get(npc.outfit, []) if not (_slot_mask(k, index) & new_mask)]


# ---------------------------------------------------------------- plugin
def _sub(sig, data):
    if len(data) > 0xFFFF: return b'XXXX' + struct.pack('<HI', 4, len(data)) + sig + struct.pack('<H', 0) + data
    return sig + struct.pack('<H', len(data)) + data


def _z(text):
    return text.encode('cp1252', errors='replace') + b'\0'


def _record(sig, formid, subs, flags=0):
    body = b''.join(_sub(s, v) for s, v in subs)
    return sig + struct.pack('<IIIIHH', len(body), flags, formid, 0, 131, 0) + body


def _group(label, records):
    body = b''.join(records)
    return b'GRUP' + struct.pack('<I', 24 + len(body)) + label + struct.pack('<IHHHH', 0, 0, 0, 0, 0) + body


@dataclass
class Item:
    name: str
    gender: int
    source: str
    style: str
    armo_slots: list
    arma_slots: list
    label: str = ''
    bounds: tuple = (-10, -10, 0, 10, 10, 120)

    @property
    def mesh(self):
        return f'{FOLDER}\\{self.name}\\{self.name}.nif'


@dataclass
class Outfit:
    plugin: str
    formid: int
    editor_id: str
    items: list


def build_plugin(items, outfits, ids, kept, load_order):
    """Light plugin bytes. ids: stable local form IDs; kept: {(plugin, id) of an outfit: [(plugin.lower(), local)]}."""
    masters = ['Fallout4.esm']
    order = {p.lower(): p for p in load_order}
    for keys in kept.values():
        for plugin, _ in keys:
            name = order.get(plugin, plugin)
            if name.lower() not in (m.lower() for m in masters) and name.lower() != PLUGIN.lower(): masters.append(name)
    rank = {p.lower(): i for i, p in enumerate(load_order)}
    masters = [masters[0]] + sorted(masters[1:], key=lambda m: rank.get(m.lower(), 1 << 20))
    index = {m.lower(): i for i, m in enumerate(masters)}
    own = lambda local: (len(masters) << 24) | local
    ref = lambda plugin, local: (index[plugin] << 24) | local
    addons, armor, sets = [], [], []
    for item in items.values():
        aa = ids[f'ARMA:{item.name}']; ar = ids[f'ARMO:{item.name}']
        addons.append(_record(b'ARMA', own(aa), [(b'EDID', _z(f'CS_{item.name}_AA')), (b'BOD2', struct.pack('<I', mask(item.arma_slots))),
            (b'RNAM', struct.pack('<I', HUMAN_RACE)), (b'DNAM', ADDON_DNAM), (b'MOD2', _z(item.mesh)), (b'MOD3', _z(item.mesh))]
            + [(b'MODL', struct.pack('<I', r)) for r in EXTRA_RACES]))
        armor.append(_record(b'ARMO', own(ar), [(b'EDID', _z(f'CS_{item.name}')), (b'OBND', struct.pack('<6h', *item.bounds)),
            (b'FULL', _z(item.label or item.name.replace('_', ' '))), (b'MOD2', _z(item.mesh)), (b'BOD2', struct.pack('<I', mask(item.armo_slots))),
            (b'RNAM', struct.pack('<I', HUMAN_RACE)), (b'INDX', struct.pack('<H', 0)), (b'MODL', struct.pack('<I', own(aa))),
            (b'DATA', struct.pack('<IfI', 10, 1.0, 0)), (b'FNAM', bytes(8))]))
    for o in outfits:
        key = f'OTFT:{o.plugin.lower()}|{o.formid:06X}'
        entries = [own(ids[f'ARMO:{n}']) for n in o.items if n in items]
        entries += [ref(p, local) for p, local in kept.get((o.plugin.lower(), o.formid), []) if p in index]
        sets.append(_record(b'OTFT', own(ids[key]), [(b'EDID', _z(f'CS_Outfit_{o.editor_id or f"{o.formid:06X}"}')), (b'INAM', struct.pack('<%dI' % len(entries), *entries))]))
    count = len(addons) + len(armor) + len(sets)
    header = [(b'HEDR', struct.pack('<fII', 1.0, count, max(ids.values(), default=FIRST_ID - 1) + 1)), (b'CNAM', _z('CK World Tools Clothing Studio'))]
    for m in masters: header += [(b'MAST', _z(m)), (b'DATA', bytes(8))]
    groups = [_group(label, recs) for label, recs in ((b'ARMO', armor), (b'ARMA', addons), (b'OTFT', sets)) if recs]
    return _record(b'TES4', 0, header, flags=0x200) + b''.join(groups)


def distr_lines(outfits, ids):
    lines = ['; Clothing Studio (CK World Tools > Body Studio > Clothing). SPID gives each NPC its Clothing Studio outfit.']
    for o in sorted(outfits, key=lambda o: (o.plugin.lower(), o.formid)):
        local = ids[f'OTFT:{o.plugin.lower()}|{o.formid:06X}']
        lines += [f'; {o.editor_id}', f'Outfit = 0x{local:X}~{PLUGIN}||0x{o.formid:X}~{o.plugin}||||']
    return lines


def _atomic(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_bytes(data); os.replace(temporary, path)


def activate(plugin=PLUGIN, local=None, vortex=None):
    """Add *plugin to the game's plugins.txt and to the Vortex profile it was deployed from (the profile whose
    plugins.txt is identical), so Vortex keeps it enabled on its next deploy. Returns the changed files."""
    local = Path(local) if local else Path(os.environ.get('LOCALAPPDATA', '')) / 'Fallout4'
    vortex = Path(vortex) if vortex else Path(os.environ.get('APPDATA', '')) / 'Vortex/fallout4/profiles'
    files = [local / 'plugins.txt']
    if files[0].is_file() and vortex.is_dir():
        current = files[0].read_bytes()
        files += [p for p in sorted(vortex.glob('*/plugins.txt')) if p.read_bytes() == current]
    changed = []
    for path in files:
        if not path.is_file(): continue
        text = path.read_bytes().decode('utf-8', errors='replace')
        names = [l.strip().lstrip('*').lower() for l in text.splitlines()]
        if plugin.lower() in names: continue
        path.write_bytes((text.rstrip('\r\n') + '\r\n*' + plugin + '\r\n').encode('utf-8')); changed.append(path)
        order = path.with_name('loadorder.txt')
        if path.parent.parent == vortex and order.is_file():
            lo = order.read_bytes().decode('utf-8', errors='replace')
            if plugin.lower() not in (l.strip().lower() for l in lo.splitlines()):
                order.write_bytes((lo.rstrip('\r\n') + '\r\n' + plugin + '\r\n').encode('utf-8')); changed.append(order)
    return changed


# ---------------------------------------------------------------- store
class ClothingStore:
    """Clothing items, NPC outfits and stable form IDs (clothing_studio.json), plus every generated output."""

    def __init__(self, data=bd.DATA, local=None, vortex=None):
        self.data, self.local, self.vortex = data, local, vortex
        self.folder = data / 'Meshes' / FOLDER
        self.manifest = self.folder / 'clothing_studio.json'
        self.plugin_path = data / PLUGIN
        self.distr_path = data / DISTR
        self.fitted = {}      # item name -> Fitted waiting to be written
        self.removed = set()  # item names whose files go on save
        self.load()

    def load(self):
        state = json.loads(self.manifest.read_text(encoding='utf-8')) if self.manifest.is_file() else {}
        self.ids = dict(state.get('ids', {}))
        self.items = {n: Item(n, v['gender'], v['source'], v['style'], v['armo_slots'], v['arma_slots'], v.get('label', ''), tuple(v.get('bounds', Item.bounds)))
                      for n, v in state.get('items', {}).items()}
        self.outfits = {(o['plugin'].lower(), o['formid']): Outfit(o['plugin'], o['formid'], o.get('editor_id', ''), list(o['items'])) for o in state.get('outfits', [])}

    def validate_name(self, name):
        if not bd.NAME.match(name): return 'Use 1-64 letters, digits or underscores.'
        if name in self.items: return 'A clothing item already has that name.'
        return None

    def _id(self, key):
        if key not in self.ids:
            used = set(self.ids.values()); local = FIRST_ID
            while local in used: local += 1
            if local > 0xFFF: raise ValueError('ClothingStudio.esp is full (light plugins hold 2048 records).')
            self.ids[key] = local
        return self.ids[key]

    def add(self, name, fitted, source, style=None, custom=()):
        style = style or fitted.suggested_style()
        armo, arma = style_slots(style, fitted.covered, custom)
        verts = [v for s in fitted.shapes for v in s.verts]
        lo, hi = _bbox(verts)
        # skin space is game space shifted by the body's global-to-skin translation (feet at 0 in game space)
        shift = -fitted.shapes[0].g2s.translation[2]
        bounds = tuple(max(-32768, min(32767, int(round(v)))) for v in (lo[0], lo[1], lo[2] + shift, hi[0], hi[1], hi[2] + shift))
        self.items[name] = Item(name, fitted.gender, str(source), style, armo, arma, '', bounds)
        self.fitted[name] = fitted; self.removed.discard(name)
        for key in ('ARMA:' + name, 'ARMO:' + name): self._id(key)

    def restyle(self, name, style, custom=(), covered=None):
        item = self.items[name]
        fitted = self.fitted.get(name)
        covered = covered if covered is not None else (fitted.covered if fitted else [r for r, s in zip(REGIONS, range(36, 41)) if s in item.arma_slots])
        item.style = style; item.armo_slots, item.arma_slots = style_slots(style, covered, custom or item.armo_slots)

    def delete(self, name):
        del self.items[name]; self.fitted.pop(name, None); self.removed.add(name)
        for key in list(self.outfits):
            o = self.outfits[key]
            if name in o.items: o.items.remove(name)
            if not o.items: del self.outfits[key]

    def dress(self, npc, name):
        item = self.items[name]
        if npc.gender != item.gender and not npc.is_player():
            raise ValueError(f'{npc.editor_id} is {bd.GENDERS[npc.gender].lower()} and {name} was fitted to the {bd.GENDERS[item.gender].lower()} body.')
        key = (npc.plugin.lower(), npc.formid)
        o = self.outfits.setdefault(key, Outfit(npc.plugin, npc.formid, npc.editor_id, []))
        clash = [n for n in o.items if n != name and mask(self.items[n].armo_slots) & mask(item.armo_slots)]
        for n in clash: o.items.remove(n)
        if name not in o.items: o.items.append(name)
        self._id(f'OTFT:{key[0]}|{npc.formid:06X}')
        return clash

    def undress(self, npc, name=None):
        key = (npc.plugin.lower(), npc.formid)
        o = self.outfits.get(key)
        if not o: return
        o.items = [n for n in o.items if name and n != name]
        if not o.items: del self.outfits[key]

    def worn(self, npc):
        o = self.outfits.get((npc.plugin.lower(), npc.formid))
        return list(o.items) if o else []

    def preview(self, name):
        if name in self.fitted: return self.fitted[name].preview_shapes()
        folder = self.folder / name
        return load_output(folder / f'{name}.nif', folder / f'{name}.tri')

    def save(self, npcs, load_order):
        """Write meshes, plugin, SPID file and manifest. Returns plugins.txt files that were changed."""
        for name in self.removed:
            folder = self.folder / name
            for suffix in ('.nif', '.tri'): (folder / (name + suffix)).unlink(missing_ok=True)
            if folder.is_dir() and not any(folder.iterdir()): folder.rmdir()
        for name, fitted in self.fitted.items():
            folder = self.folder / name; folder.mkdir(parents=True, exist_ok=True)
            write_tri(folder / f'{name}.tmp.tri', [(s.name, s.morphs) for s in fitted.shapes])
            write_nif(fitted, folder / f'{name}.tmp.nif', f'{FOLDER}\\{name}\\{name}.tri')
            os.replace(folder / f'{name}.tmp.tri', folder / f'{name}.tri'); os.replace(folder / f'{name}.tmp.nif', folder / f'{name}.nif')
        for name in self.items: self._id('ARMA:' + name); self._id('ARMO:' + name)
        for plugin, formid in self.outfits: self._id(f'OTFT:{plugin}|{formid:06X}')
        index = outfit_index(load_order, self.data)
        kept = {}
        for key, o in self.outfits.items():
            new_mask = 0
            for n in o.items: new_mask |= mask(self.items[n].armo_slots)
            kept[key] = kept_outfit_items(npcs.get(key), new_mask, index)
        changed = []
        if self.items or self.outfits:
            _atomic(self.plugin_path, build_plugin(self.items, list(self.outfits.values()), self.ids, kept, load_order))
            _atomic(self.distr_path, ('\r\n'.join(distr_lines(self.outfits.values(), self.ids)) + '\r\n').encode('utf-8'))
            changed = activate(PLUGIN, self.local, self.vortex)
        state = {'version': 1, 'ids': self.ids,
                 'items': {n: {'gender': i.gender, 'source': i.source, 'style': i.style, 'armo_slots': i.armo_slots, 'arma_slots': i.arma_slots, 'label': i.label, 'bounds': list(i.bounds)} for n, i in self.items.items()},
                 'outfits': [{'plugin': o.plugin, 'formid': o.formid, 'editor_id': o.editor_id, 'items': o.items} for o in self.outfits.values()]}
        _atomic(self.manifest, json.dumps(state, indent=1).encode('utf-8'))
        self.fitted.clear(); self.removed.clear()
        return changed
