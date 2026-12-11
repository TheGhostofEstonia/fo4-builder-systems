"""Body Studio data layer: LooksMenu sliders, BodyGen bodies/assignments, NPC lookup, body preview mesh.

Bodies and NPC assignments are stored as LooksMenu BodyGen files in Data/F4SE/Plugins/F4EE/BodyGen/Loose:
  zzBodyStudio_templates.ini  Name=Morph@value, ...   (one line per body; "# gender Name=Female" metadata)
  zzBodyStudio_morphs.ini     Plugin|FormID|Female=Name (one line per NPC)
LooksMenu reads Loose files alphabetically and a later line for the same NPC wins, so the "zz" prefix
lets Body Studio assignments override generated ones (for example Silhouette's).
"""
from dataclasses import dataclass, field
from pathlib import Path
import html, json, os, re, struct, sys, zlib

GAME = Path(__file__).resolve().parents[2]
DATA = GAME / 'Data'
F4EE = DATA / 'F4SE/Plugins/F4EE'
OWN = 'zzBodyStudio'
GENDERS = ('Male', 'Female')
NAME = re.compile(r'^[A-Za-z0-9_]{1,64}$')
PYNIFLY = GAME / 'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'
BODY_MESH = {1: 'FemaleBody', 0: 'MaleBody'}


# ---------------------------------------------------------------- sliders
@dataclass
class Slider:
    morph: str
    label: str
    category: str
    minimum: float
    maximum: float
    gender: int


def _elements(text, tag):
    """(attributes, inner text) for each <tag ...>...</tag> or <tag .../>. Lenient like BodySlide:
    mod XML files ship with small syntax errors (for example a missing space between attributes)."""
    pattern = re.compile(r'<%s\b([^>]*?)(?:/>|>(.*?)</%s\s*>)' % (tag, tag), re.S)
    for match in pattern.finditer(text):
        attributes = {k: html.unescape(v) for k, v in re.findall(r'(\w+)\s*=\s*"([^"]*)"', match[1])}
        yield attributes, match[2] or ''


def _categories(data):
    """BodySlide slider categories: morph -> (category, display name)."""
    result = {}
    for path in sorted((data / 'Tools/BodySlide/SliderCategories').glob('*.xml')):
        try: text = path.read_text(encoding='utf-8-sig', errors='replace')
        except OSError: continue
        for category, inner in _elements(text, 'Category'):
            for slider, _ in _elements(inner, 'Slider'):
                if slider.get('name'): result.setdefault(slider['name'], (category.get('name') or 'Other', slider.get('displayname') or slider['name']))
    return result


def sliders(gender, data=DATA):
    """LooksMenu body sliders for gender (0 male, 1 female) from every F4EE/Sliders/<mod>/sliders.json."""
    names, result, seen = _categories(data), [], set()
    for path in sorted((data / 'F4SE/Plugins/F4EE/Sliders').glob('*/sliders.json')):
        try: entries = json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError): continue
        for entry in entries if isinstance(entries, list) else []:
            morph = entry.get('morph')
            if not morph or morph in seen or entry.get('gender', gender) != gender: continue
            seen.add(morph)
            category, label = names.get(morph, (path.parent.stem, str(entry.get('name', morph)).lstrip('$')))
            result.append(Slider(morph, label, category, float(entry.get('minimum', 0.0)), float(entry.get('maximum', 1.0)), gender))
    return result


# ---------------------------------------------------------------- BodyGen files
@dataclass
class Body:
    name: str
    gender: int
    values: dict = field(default_factory=dict)  # morph -> value; includes morphs with no slider

    def line(self):
        return self.name + '=' + ', '.join(f'{m}@{v:.6g}' for m, v in self.values.items() if abs(v) > 1e-6)


def parse_template(text):
    """'Morph@value, Morph@min:max' -> {morph: value}; a random range is read as its midpoint."""
    values = {}
    for item in text.split(','):
        morph, at, value = item.strip().rpartition('@')
        if not at or not morph: continue
        try:
            low, _, high = value.partition(':')
            values[morph.strip()] = (float(low) + float(high or low)) / 2
        except ValueError: continue
    return values


def _lines(path):
    try: text = path.read_text(encoding='utf-8-sig')
    except FileNotFoundError: return []
    return [line.strip() for line in text.splitlines()]


def read_templates(path):
    """Returns ({name: values}, {name: gender}) from a templates.ini."""
    templates, genders = {}, {}
    for line in _lines(path):
        if line.startswith('#'):
            match = re.match(r'#\s*gender\s+(\S+)=(Male|Female)$', line)
            if match: genders[match[1]] = GENDERS.index(match[2])
            continue
        name, eq, body = line.partition('=')
        if eq and name.strip(): templates[name.strip()] = parse_template(body)
    return templates, genders


def read_morphs(path):
    """NPC-specific BodyGen lines: {(plugin.lower(), formid, gender or None): (plugin, [templates])}. Race/All rules are skipped."""
    result = {}
    for line in _lines(path):
        if not line or line.startswith('#'): continue
        key, eq, value = line.partition('=')
        parts = [p.strip() for p in key.split('|')]
        if not eq or len(parts) < 2 or parts[0].lower() == 'all': continue
        try: formid = int(parts[1], 16)
        except ValueError: continue
        gender = GENDERS.index(parts[2]) if len(parts) > 2 and parts[2] in GENDERS else None
        result[(parts[0].lower(), formid, gender)] = (parts[0], [t.strip() for t in value.split('|') if t.strip()])
    return result


def bodygen_sources(data=DATA):
    """Every BodyGen templates/morphs file pair except Body Studio's own, in LooksMenu read order."""
    root = data / 'F4SE/Plugins/F4EE/BodyGen'
    pairs = [(d.name, d / 'templates.ini', d / 'morphs.ini') for d in sorted(root.glob('*')) if d.is_dir() and d.name.lower() != 'loose']
    loose = root / 'Loose'
    for path in sorted(loose.glob('*_templates.ini')):
        stem = path.name[:-len('_templates.ini')]
        if stem != OWN: pairs.append((stem, path, loose / (stem + '_morphs.ini')))
    return pairs


@dataclass
class Assignment:
    plugin: str
    formid: int
    gender: int
    body: str
    editor_id: str = ''

    def line(self):
        return f'{self.plugin}|{self.formid:06X}|{GENDERS[self.gender]}={self.body}'


class Store:
    """Body Studio's own BodyGen pair. Writes are atomic; external edits since load are detected."""

    def __init__(self, data=DATA):
        self.folder = data / 'F4SE/Plugins/F4EE/BodyGen/Loose'
        self.templates_path = self.folder / (OWN + '_templates.ini')
        self.morphs_path = self.folder / (OWN + '_morphs.ini')
        self.data = data
        self.load()

    def _stamp(self):
        return tuple(p.stat().st_mtime_ns if p.exists() else None for p in (self.templates_path, self.morphs_path))

    def load(self):
        templates, genders = read_templates(self.templates_path)
        self.bodies = {n: Body(n, genders.get(n, _guess_gender(v, self.data)), v) for n, v in templates.items()}
        self.assignments, names = {}, {}
        for line in _lines(self.morphs_path):
            if line.startswith('# npc '): key, _, edid = line[6:].partition(' '); names[key.lower()] = edid
        for (low, formid, gender), (plugin, bodies) in read_morphs(self.morphs_path).items():
            gender = 1 if gender is None else gender
            if bodies: self.assignments[(low, formid, gender)] = Assignment(plugin, formid, gender, bodies[0], names.get(f'{plugin}|{formid:06X}'.lower(), ''))
        self.stamp = self._stamp()

    def external_change(self):
        return self._stamp() != self.stamp

    def save(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        head = ['# Body Studio bodies (CK World Tools > Body Studio). LooksMenu BodyGen templates.']
        lines = head + [f'# gender {b.name}={GENDERS[b.gender]}' for b in self.bodies.values()] + [b.line() for b in self.bodies.values()]
        morphs = ['# Body Studio NPC bodies. Loaded after other Loose files, so these lines win for the same NPC.']
        for a in sorted(self.assignments.values(), key=lambda a: (a.plugin.lower(), a.formid)):
            morphs += [f'# npc {a.plugin}|{a.formid:06X} {a.editor_id}', a.line()]
        for path, content in ((self.templates_path, lines), (self.morphs_path, morphs)):
            temporary = path.with_suffix('.tmp')
            temporary.write_bytes(('\r\n'.join(content) + '\r\n').encode('utf-8'))
            os.replace(temporary, path)
        self.stamp = self._stamp()

    def foreign_templates(self):
        """Template names defined by other BodyGen files (Body Studio must not shadow them)."""
        names = {}
        for stem, templates, _ in bodygen_sources(self.data):
            for name in read_templates(templates)[0]: names.setdefault(name, stem)
        return names

    def validate_name(self, name, current=None):
        if not NAME.match(name): return 'Use 1-64 letters, digits or underscores.'
        if name != current and name in self.bodies: return 'A Body Studio body already has that name.'
        owner = self.foreign_templates().get(name)
        if owner: return f'{owner} already defines a template named {name}; pick another name so its NPCs keep their bodies.'
        return None

    def assign(self, npc, body):
        """One body per NPC and sex. LooksMenu applies only the line for the actor's current sex, so a body of
        the other sex is refused, except for the Player, whose sex is chosen in game."""
        b = self.bodies[body]
        if npc.gender != b.gender and not npc.is_player():
            raise ValueError(f'{npc.editor_id} is {GENDERS[npc.gender].lower()} and {body} is a {GENDERS[b.gender].lower()} body. LooksMenu only applies a body of the NPC\'s own sex.')
        self.assignments[(npc.plugin.lower(), npc.formid, b.gender)] = Assignment(npc.plugin, npc.formid, b.gender, body, npc.editor_id)

    def unassign(self, npc):
        for gender in (0, 1): self.assignments.pop((npc.plugin.lower(), npc.formid, gender), None)

    def assigned(self, npc):
        """Body Studio bodies for this NPC, own sex first: [(gender, body)]."""
        return [(g, self.assignments[(npc.plugin.lower(), npc.formid, g)].body) for g in (npc.gender, 1 - npc.gender)
                if (npc.plugin.lower(), npc.formid, g) in self.assignments]

    def rename(self, old, new):
        self.bodies[new] = self.bodies.pop(old); self.bodies[new].name = new
        for a in self.assignments.values():
            if a.body == old: a.body = new

    def delete(self, name):
        del self.bodies[name]
        for key in [k for k, a in self.assignments.items() if a.body == name]: del self.assignments[key]


def _guess_gender(values, data):
    female = {s.morph for s in sliders(1, data)}
    male = {s.morph for s in sliders(0, data)}
    return 0 if sum(m in male for m in values) > sum(m in female for m in values) else 1


def other_assignments(npc, data=DATA):
    """[(file stem, templates)] for other BodyGen files that name this NPC directly."""
    found, genders = [], (None, 0, 1) if npc.is_player() else (None, npc.gender)
    for stem, _, morphs in bodygen_sources(data):
        lines = read_morphs(morphs)
        for gender in genders:
            entry = lines.get((npc.plugin.lower(), npc.formid, gender))
            if entry: found.append((stem, gender, entry[1]))
    return found


def bodyslide_presets(path):
    """{preset name: {morph: value}} from a BodySlide SliderPresets XML (percent -> 0..1, 'big' size preferred)."""
    presets = {}
    for preset, inner in _elements(Path(path).read_text(encoding='utf-8-sig', errors='replace'), 'Preset'):
        values = {}
        for slider, _ in _elements(inner, 'SetSlider'):
            name = slider.get('name')
            if name and (slider.get('size', 'big') == 'big' or name not in values):
                try: values[name] = float(slider.get('value', '0')) / 100
                except ValueError: pass
        if preset.get('name'): presets[preset['name']] = values
    return presets


def template_library(data=DATA):
    """{'stem: name': values} for templates of other BodyGen files, for import."""
    return {f'{stem}: {name}': values for stem, templates, _ in bodygen_sources(data) for name, values in read_templates(templates)[0].items()}


# ---------------------------------------------------------------- NPCs from plugins
@dataclass
class NPC:
    plugin: str       # plugin that defines the form (BodyGen key)
    formid: int       # form ID local to that plugin
    editor_id: str
    gender: int
    name: str = ''
    source: str = ''  # last plugin in load order that touched it
    outfit: tuple = None  # default outfit (DOFT) as (plugin.lower(), local form ID)

    def is_player(self):
        return self.plugin.lower() == 'fallout4.esm' and self.formid == 7


def load_order(local=None, extra=()):
    """Base masters, Creation Club list, active plugins.txt entries, then extra plugins (CK's active file)."""
    local = Path(local) if local else Path(os.environ.get('LOCALAPPDATA', '')) / 'Fallout4'
    order = ['Fallout4.esm', 'DLCRobot.esm', 'DLCworkshop01.esm', 'DLCCoast.esm', 'DLCworkshop02.esm', 'DLCworkshop03.esm', 'DLCNukaWorld.esm']
    try: order += [l.strip() for l in (GAME / 'Fallout4.ccc').read_text(encoding='utf-8', errors='replace').splitlines() if l.strip()]
    except OSError: pass
    try: order += [l.strip()[1:] for l in (local / 'plugins.txt').read_text(encoding='utf-8', errors='replace').splitlines() if l.strip().startswith('*')]
    except OSError: pass
    order += list(extra)
    seen, result = set(), []
    for name in order:
        if name and name.lower() not in seen: seen.add(name.lower()); result.append(name)
    return result


def _subrecords(data):
    p = 0; size_override = None
    while p + 6 <= len(data):
        sig, size = data[p:p + 4], struct.unpack_from('<H', data, p + 4)[0]; p += 6
        if sig == b'XXXX': size_override = struct.unpack_from('<I', data, p)[0]; p += size; continue
        if size_override is not None: size, size_override = size_override, None
        yield sig, data[p:p + size]; p += size


def _zstring(b):
    return b.split(b'\0', 1)[0].decode('cp1252', errors='replace')


def plugin_records(path, wanted):
    """(masters, localized, [(type, raw formid, [(sub, bytes)])]) for the records of the top-level groups in wanted."""
    found = []
    with open(path, 'rb') as f:
        header = f.read(24)
        if header[:4] != b'TES4': raise ValueError(f'{Path(path).name} is not a plugin')
        size, flags = struct.unpack_from('<II', header, 4)
        masters = [_zstring(v) for s, v in _subrecords(f.read(size)) if s == b'MAST']
        while True:
            group = f.read(24)
            if len(group) < 24: break
            gsize = struct.unpack_from('<I', group, 4)[0]
            if group[8:12] not in wanted: f.seek(gsize - 24, 1); continue
            end = f.tell() + gsize - 24
            while f.tell() < end:
                record = f.read(24)
                rtype, rsize, rflags, formid = record[:4], *struct.unpack_from('<III', record, 4)
                if rtype == b'GRUP': continue  # nested group header: its records follow inline
                body = f.read(rsize)
                if rflags & 0x40000: body = zlib.decompress(body[4:])
                found.append((rtype, formid, list(_subrecords(body))))
    return masters, bool(flags & 0x80), found


def owner_key(formid, masters, plugin):
    """Raw form ID in a plugin -> (defining plugin name, local form ID)."""
    index = formid >> 24
    return (masters[index] if index < len(masters) else plugin), formid & 0xFFFFFF


def scan_plugin(path):
    """(masters, localized, [(raw formid, editor id, gender, name, raw outfit id)]) for the NPC_ records of one plugin."""
    masters, localized, records = plugin_records(path, {b'NPC_'})
    npcs = []
    for _, formid, subs in records:
        edid, gender, name, outfit = '', 0, '', None
        for sig, value in subs:
            if sig == b'EDID': edid = _zstring(value)
            elif sig == b'ACBS' and len(value) >= 4: gender = struct.unpack_from('<I', value)[0] & 1
            elif sig == b'FULL' and not localized: name = _zstring(value)
            elif sig == b'DOFT' and len(value) == 4: outfit = struct.unpack('<I', value)[0]
        npcs.append((formid, edid, gender, name, outfit))
    return masters, localized, npcs


def scan_npcs(plugins, data=DATA, progress=None):
    """NPCs keyed by (defining plugin.lower(), local form ID); later plugins override editor ID/gender/name."""
    result = {}
    for i, plugin in enumerate(plugins):
        path = data / plugin
        if progress: progress(i, len(plugins), plugin)
        if not path.is_file(): continue
        try: masters, _, records = scan_plugin(path)
        except (OSError, ValueError, zlib.error, struct.error): continue
        for formid, edid, gender, name, outfit in records:
            owner, local = owner_key(formid, masters, plugin)
            key = (owner.lower(), local)
            old = result.get(key)
            if outfit:
                o_plugin, o_local = owner_key(outfit, masters, plugin); outfit = (o_plugin.lower(), o_local)
            result[key] = NPC(owner, local, edid or (old.editor_id if old else ''), gender, name or (old.name if old else ''), plugin, outfit)
    return result


# ---------------------------------------------------------------- preview mesh
def read_tri(path):
    """BodySlide TRIP morphs: {shape: {morph: [(vertex, dx, dy, dz)]}}."""
    b = Path(path).read_bytes()
    if b[:4] not in (b'PIRT', b'\0IRT'): raise ValueError('Not a BodySlide tri file')
    p = 4; count = struct.unpack_from('<H', b, p)[0]; p += 2; shapes = {}
    for _ in range(count):
        n = b[p]; shape = b[p + 1:p + 1 + n].decode('latin1'); p += 1 + n
        morphs = {}; mcount = struct.unpack_from('<H', b, p)[0]; p += 2
        for _ in range(mcount):
            n = b[p]; morph = b[p + 1:p + 1 + n].decode('latin1'); p += 1 + n
            mult, vcount = struct.unpack_from('<fH', b, p); p += 6
            morphs[morph] = [(i, x * mult, y * mult, z * mult) for i, x, y, z in struct.iter_unpack('<H3h', b[p:p + 8 * vcount])]
            p += 8 * vcount
        shapes[shape] = morphs
    return shapes


class BodyMesh:
    """The BodySlide-built body NIF plus its LooksMenu morph tri; morph(values) gives deformed vertices."""

    def __init__(self, gender, data=DATA):
        folder = data / 'Meshes/Actors/Character/CharacterAssets'
        if str(PYNIFLY) not in sys.path: sys.path.insert(0, str(PYNIFLY))
        from pyn.pynifly import NifFile
        nif = NifFile(str(folder / (BODY_MESH[gender] + '.nif')))
        tri = read_tri(folder / (BODY_MESH[gender] + '.tri'))
        self.shapes = []  # (base verts, tris, morphs)
        for shape in nif.shapes:
            if shape.name in tri:
                self.shapes.append(([tuple(v) for v in shape.verts], [tuple(t) for t in shape.tris], tri[shape.name]))
        if not self.shapes: raise ValueError('The body mesh has no shapes with LooksMenu morphs')

    def morph(self, values):
        """[(verts, tris)] with LooksMenu values applied on top of the built body."""
        return [(morphed(base, morphs, values), tris) for base, tris, morphs in self.shapes]


def morphed(base, morphs, values):
    """Vertices with LooksMenu morph values applied: morphs is {morph: [(vertex, dx, dy, dz)]}."""
    verts = [list(v) for v in base]
    for name, value in values.items():
        if not value or name not in morphs: continue
        for i, dx, dy, dz in morphs[name]:
            if i < len(verts): v = verts[i]; v[0] += dx * value; v[1] += dy * value; v[2] += dz * value
    return verts


SKIN = (222, 176, 150)


def render(meshes, width, height, yaw, bounds=None):
    """Software z-buffer render of [(verts, tris)] or [(verts, tris, (r, g, b))] seen from yaw degrees (0 = front).
    Returns (PPM bytes, bounds)."""
    import math
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    if bounds is None:
        xs = [v[0] for m in meshes for v in m[0]]; ys = [v[1] for m in meshes for v in m[0]]; zs = [v[2] for m in meshes for v in m[0]]
        radius = max(math.hypot(x, y) for x, y in zip(xs, ys))
        bounds = (min(zs), max(zs), radius)
    zmin, zmax, radius = bounds
    scale = min((height - 16) / (zmax - zmin), (width - 16) / (2 * radius))
    cx, top = width / 2, 8 + ((height - 16) - (zmax - zmin) * scale) / 2
    depth = [-1e30] * (width * height)
    pixels = bytearray(b'\x2b\x2d\x31' * (width * height))
    light = (-0.4, -0.6, 0.7)  # screen space: from upper left, toward the viewer
    for mesh in meshes:
        verts, tris = mesh[:2]; base = mesh[2] if len(mesh) > 2 else SKIN
        screen = [((-(x * c - y * s)) * scale + cx, (zmax - z) * scale + top, x * s + y * c) for x, y, z in verts]
        for a, b, d in tris:
            ax, ay, az = screen[a]; bx, by, bz = screen[b]; dx, dy, dz = screen[d]
            area = (bx - ax) * (dy - ay) - (by - ay) * (dx - ax)
            if area >= 0: continue  # back face
            x0 = max(int(min(ax, bx, dx)), 0); x1 = min(int(max(ax, bx, dx)) + 1, width - 1)
            y0 = max(int(min(ay, by, dy)), 0); y1 = min(int(max(ay, by, dy)) + 1, height - 1)
            # flat Lambert shade from the 3D normal in view space
            ux, uy, uz = bx - ax, by - ay, bz - az; vx, vy, vz = dx - ax, dy - ay, dz - az
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            length = math.sqrt(nx * nx + ny * ny + nz * nz) or 1
            shade = 0.28 + 0.72 * max(0.0, -(nx * light[0] + ny * light[1] + nz * light[2]) / length)
            color = bytes(min(255, int(c * shade)) for c in base)
            inv = 1.0 / area
            for py in range(y0, y1 + 1):
                fy = py + 0.5; row = py * width
                for px in range(x0, x1 + 1):
                    fx = px + 0.5
                    w0 = ((bx - fx) * (dy - fy) - (by - fy) * (dx - fx)) * inv
                    w1 = ((dx - fx) * (ay - fy) - (dy - fy) * (ax - fx)) * inv
                    w2 = 1 - w0 - w1
                    if w0 < -1e-6 or w1 < -1e-6 or w2 < -1e-6: continue
                    z = w0 * az + w1 * bz + w2 * dz
                    if z > depth[row + px]:
                        depth[row + px] = z; o = (row + px) * 3; pixels[o:o + 3] = color
    return b'P6 %d %d 255\n' % (width, height) + bytes(pixels), bounds
