"""Stage/publish an owned test room; no existing records or saves are overwritten."""
import importlib.util
import json
import math
from pathlib import Path, PureWindowsPath
import struct
import subprocess
import sys
import time
import uuid

from . import GAME, ROOT, TOOLS
from .audit import identity
from game_test.plugin_records import Record, records, sub, packed, group, zstr, replace_subs
from installation import transact, digest, enabled_lists
from test_session import running_games

NAME = 'CKWLightingLab'
PLUGIN = NAME + '.esp'
CELL = 0x01000800
TAIL = b'\0\0\0\0\x83\0\0\0'


def rec(sig, form, values, flags=0):
    return Record(sig.encode(), form, flags, b''.join(sub(k, v) for k, v in values), TAIL)


def stage(game=GAME, log=print):
    game = Path(game)
    output = ROOT / 'builds' / (time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])
    data = output / 'Data'
    data.mkdir(parents=True)
    templates = {r.form_id: r for r in records(game / 'Data/Fallout4.esm', {b'CELL', b'LIGH', b'STAT'})
                 if r.form_id in {0x1F7A9, 0x491C5, 0x4A5C1, 0x517B0}}
    if len(templates) != 4:
        raise ValueError('Expected vanilla room/light templates were not found')
    room_height = struct.unpack('<6h', dict(templates[0x4A5C1].subs())[b'OBND'])[5]
    cell = Record(b'CELL', CELL, 0x80, replace_subs(templates[0x1F7A9], {
        b'EDID': zstr(NAME), b'FULL': zstr('CK World Tools Lighting Lab')},
        remove=(b'XPRI', b'VISI', b'RVIS', b'PCMB')), TAIL)
    next_id = CELL + 1
    refs, objects, placements = [], [], []
    def allocate():
        nonlocal next_id
        value = next_id
        next_id += 1
        return value
    def place(base, tag, position, rotation=(0, 0, 0), persistent=False):
        form = allocate()
        refs.append(rec('REFR', form, [('EDID', zstr(NAME + tag)),
            ('NAME', struct.pack('<I', base)), ('DATA', struct.pack('<6f', *position, *rotation))],
            0x400 if persistent else 0))
        placements.append({'id': f'{form:08X}', 'base': f'{base:08X}', 'tag': tag,
                           'position': position, 'rotation': rotation})
    place(0x32, 'Arrival', (0, -650, 16), persistent=True)
    for x in (-768, -256, 256, 768):
        for y in (-768, -256, 256, 768):
            place(0x491C5, f'Floor{len(refs)}', (x, y, 0))
            place(0x491C5, f'Ceiling{len(refs)}', (x, y, room_height), (math.pi, 0, 0))
    for v in range(-896, 897, 256):
        for tag, pos, rot in [('North', (v, 928, 0), (0, 0, 0)),
                              ('South', (v, -928, 0), (0, 0, math.pi)),
                              ('East', (928, v, 0), (0, 0, -math.pi/2)),
                              ('West', (-928, v, 0), (0, 0, math.pi/2))]:
            place(0x4A5C1, tag + str(len(refs)), pos, rot)
    for index, (x, color, shadow) in enumerate(((-500, (255, 205, 160), False),
                                               (0, (210, 230, 255), True),
                                               (500, (180, 255, 210), False))):
        source = templates[0x517B0]
        raw = bytearray(dict(source.subs())[b'DATA'])
        struct.pack_into('<I', raw, 4, 650)
        raw[8:11] = bytes(color)
        flags = struct.unpack_from('<I', raw, 12)[0]
        flags &= ~(0x1c00 | 0x4000 | 0x20000 | 0xa8)
        struct.pack_into('<I', raw, 12, flags | (0x1000 if shadow else 0))
        form = allocate()
        light = Record(b'LIGH', form, source.flags & ~0x20,
            replace_subs(source, {b'EDID': zstr(NAME + 'Light' + str(index)), b'DATA': bytes(raw)},
                         remove=(b'VMAD', b'SNAM', b'LNAM', b'WGDR', b'MODL', b'MODT')), TAIL)
        objects.append(light)
        place(form, 'LightRef' + str(index), (x, 100, 170))
    log('Building material comparison panels')
    panels = build_panels(game, data)
    for index, panel in enumerate(panels):
        form = allocate()
        objects.append(rec('STAT', form, [('EDID', zstr(NAME + panel)),
            ('OBND', struct.pack('<6h', -85, -4, 0, 85, 4, 160)),
            ('MODL', zstr(f'CKWorldTools\\{NAME}\\{panel}.nif')),
            ('DNAM', struct.pack('<4f', 90, 0, 1, 1))]))
        place(form, panel + 'Panel', ((index - 2)*200, 450, 40))
    persistent = b''.join(packed(r) for r in refs if r.flags & 0x400)
    temporary = b''.join(packed(r) for r in refs if not r.flags & 0x400)
    children = group(struct.pack('<I', CELL), 6,
        group(struct.pack('<I', CELL), 8, persistent) + group(struct.pack('<I', CELL), 9, temporary))
    # Interior block number uses the last decimal digit of its local FormID.
    cell_group = group(b'CELL', 0, group(struct.pack('<I', (CELL & 0xffffff) % 10), 2,
        group(struct.pack('<I', (CELL & 0xffffff)//10 % 10), 3, packed(cell) + children)))
    header = rec('TES4', 0, [('HEDR', struct.pack('<fII', 1, 1+len(objects)+len(refs), next_id & 0xffffff)),
        ('CNAM', zstr('CK World Tools')), ('SNAM', zstr('Isolated reproducible lighting fixture')),
        ('MAST', zstr('Fallout4.esm')), ('DATA', b'\0'*8)])
    payload = packed(header)
    for sig in (b'STAT', b'LIGH'):
        payload += group(sig, 0, b''.join(packed(r) for r in objects if r.signature == sig))
    plugin = data / PLUGIN
    plugin.write_bytes(payload + cell_group)
    parsed = list(records(plugin))
    if len(parsed) != 2 + len(objects) + len(refs) or any(r.form_id >> 24 != 1 for r in parsed[1:]):
        raise ValueError('Fixture contains invalid records or unexpected overrides')
    for record in parsed:
        record.subs()
    commands = ['; CKWorldTools isolated lighting fixture. Use in a disposable test session; do not save.',
                'coc ' + NAME, 'set timescale to 0', 'set gamehour to 12']
    (output / (NAME + '-enter.txt')).write_text('\n'.join(commands) + '\n')
    views = {'wide': [0, -650, 20, 0, 0], 'materials': [0, 50, 20, 0, 0],
             'shadow': [-350, -100, 20, 0, 35]}
    for view, (x, y, z, pitch, yaw) in views.items():
        text = '\n'.join([f'player.setpos x {x}', f'player.setpos y {y}', f'player.setpos z {z}',
                          f'player.setangle x {pitch}', f'player.setangle z {yaw}', 'fov 75 75']) + '\n'
        (output / (NAME + '-' + view + '.txt')).write_text(text)
    files = {str(p.relative_to(data)).replace('\\', '/'): identity(p) for p in data.rglob('*') if p.is_file()}
    plan = {'schema': 1, 'id': NAME, 'game': str(game.resolve()), 'files': files,
            'master': identity(game / 'Data/Fallout4.esm'), 'build': str(output),
            'placements': placements, 'views': views,
            'commands': {p.name: identity(p) for p in output.glob('*.txt')},
            'validation': 'Record and subrecord readback passed; runtime observation is separate',
            'limits': ['No navmesh or PreVis; this small test cell is excluded from PreVis.',
                       'Panel order left to right: matte, gloss, normal detail, emissive, alpha test.',
                       'The test is not a representative full-world performance benchmark.']}
    (output / 'plan.json').write_text(json.dumps(plan, indent=2))
    (ROOT / 'latest-stage.json').write_text(json.dumps({'plan': str(output / 'plan.json')}))
    return plan


def build_panels(game, data):
    import zlib
    pynifly = game / 'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'
    sys.path.insert(0, str(pynifly))
    sys.path.insert(0, str(TOOLS / 'mesh_paint_demo'))
    from pyn.pynifly import NifFile
    from pyn.nifdefs import PynBufferTypes
    from fo4_files import write_bgsm
    folder = 'CKWorldTools/' + NAME
    for kind in ('Meshes', 'Materials', 'Textures'):
        (data / kind / folder).mkdir(parents=True, exist_ok=True)
    raw_dir = data.parent / 'texture-source'
    raw_dir.mkdir()
    variants = ('Matte', 'Gloss', 'Normal', 'Emissive', 'Alpha')
    for panel in variants:
        for suffix, color, fmt in [('d', (170, 170, 170, 255), 'BC7_UNORM'),
                                   ('n', (128, 128, 255, 255), 'BC5_UNORM'),
                                   ('s', (48, 235 if panel == 'Gloss' else 35, 0, 255), 'BC5_UNORM')]:
            png = raw_dir / f'{panel}_{suffix}.png'
            pixels = bytearray()
            for y in range(64):
                pixels.append(0)  # PNG scanline filter: none.
                for x in range(64):
                    rgba = list(color)
                    if panel == 'Alpha' and suffix == 'd':
                        rgba[3] = 255 if (x//8 + y//8) % 2 else 0
                    if panel == 'Normal' and suffix == 'n':
                        rgba[0] = 96 if (x//8) % 2 else 160
                    pixels.extend(rgba)
            def chunk(tag, raw):
                return struct.pack('>I', len(raw)) + tag + raw + struct.pack('>I', zlib.crc32(tag + raw))
            png.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 64, 64, 8, 6, 0, 0, 0))
                            + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b''))
            command = [str(game / 'Tools/Elric/texconv.exe'), '-nologo', '-m', '0', '-f', fmt,
                       '-dx10', '-o', str(data / 'Textures' / folder), str(png)]
            if suffix == 'd':
                command.insert(1, '-srgb')
            conversion = subprocess.run(command, capture_output=True, text=True,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if conversion.returncode:
                raise RuntimeError('Texture conversion failed: ' + conversion.stdout + conversion.stderr)
        material = f'{folder}/{panel}.bgsm'
        shader_path = 'Materials\\' + material.replace('/', '\\')
        write_bgsm(data / 'Materials' / material, pynifly / 'pyn/bgsmaterial.py',
                   f'{folder}/{panel}_d.dds', f'{folder}/{panel}_n.dds', f'{folder}/{panel}_s.dds',
                   emissive=panel == 'Emissive', alpha_test=panel == 'Alpha')
        with NifFile() as nif:
            nif.initialize('FO4', str(data / 'Meshes' / folder / (panel + '.nif')))
            shape = nif.createShapeFromData(panel,
                [(-85, 0, 0), (85, 0, 0), (85, 0, 160), (-85, 0, 160)],
                [(0, 1, 2), (0, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)], [(0, -1, 0)]*4,
                use_type=PynBufferTypes.BSTriShapeBufType)
            shape.shader.name = shader_path
            shape.shader._checked_for_materials = True
            shape.shader._materials = None
            props = shape.shader.properties
            props.Shader_Flags_1 = 0x80400201 | (0x400000 if panel == 'Emissive' else 0)
            props.Shader_Flags_2 = 1 | (16 if panel == 'Alpha' else 0)
            shape.save_shader_attributes()
            for slot, suffix in (('Diffuse', 'd'), ('Normal', 'n'), ('Specular', 's')):
                shape.set_texture(slot, f'Textures/{folder}/{panel}_{suffix}.dds')
            nif.save()
        with NifFile(str(data / 'Meshes' / folder / (panel + '.nif'))) as check:
            if len(check.shapes) != 1 or check.shapes[0].shader.name != shader_path:
                raise ValueError('Panel NIF readback failed')
    return variants


def publish(plan_path):
    from .session import require_closed
    require_closed()
    plan_path = Path(plan_path).resolve()
    if not plan_path.is_relative_to((ROOT / 'builds').resolve()):
        raise ValueError('Expected a staged Lighting Lab build')
    plan = json.loads(plan_path.read_text())
    if plan['id'] != NAME or Path(plan['game']).resolve() != GAME.resolve():
        raise ValueError('Fixture belongs to another game installation')
    if digest(plan['master']['path']) != plan['master']['sha256']:
        raise ValueError('The master changed; build again')
    changes = {}
    build = plan_path.parent
    for rel, info in plan['files'].items():
        safe = PureWindowsPath(rel)
        if safe.is_absolute() or safe.drive or '..' in safe.parts or not (
            str(safe).casefold() == PLUGIN.casefold() or str(safe).casefold().startswith(
                tuple(k + '\\ckworldtools\\' + NAME.casefold() + '\\' for k in ('meshes', 'materials', 'textures')))):
            raise ValueError('Unsafe fixture destination')
        source = (build / 'Data' / Path(*safe.parts)).resolve()
        if not source.is_relative_to(build) or digest(source) != info['sha256']:
            raise ValueError('Staged asset changed: ' + rel)
        changes[GAME / 'Data' / Path(*safe.parts)] = source.read_bytes()
    for name, info in plan['commands'].items():
        if Path(name).name != name or not name.startswith(NAME + '-') or not name.endswith('.txt'):
            raise ValueError('Unsafe fixture console script')
        source = build / name
        if digest(source) != info['sha256']:
            raise ValueError('Staged console script changed')
        changes[GAME / name] = source.read_bytes()
    registry = ROOT / 'installed.json'
    owned = json.loads(registry.read_text()).get('files', {}) if registry.exists() else {}
    import hashlib
    for path, raw in changes.items():
        if path.exists() and digest(path) not in (owned.get(str(path)), hashlib.sha256(raw).hexdigest()):
            raise ValueError('Refusing to replace an unowned or edited file: ' + str(path))
    hashes = {str(p): hashlib.sha256(raw).hexdigest() for p, raw in changes.items()}
    changes.update(enabled_lists(Path.home() / 'AppData/Local/Fallout4', PLUGIN))
    changes[registry] = json.dumps({'plan': str(plan_path), 'files': hashes}, indent=2).encode()
    return transact(changes, history=TOOLS / 'install-history', label='Publish Lighting Lab')
