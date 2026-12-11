"""Verify the assembled garden without starting Fallout 4 or altering its profile."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import struct
import sys

from PIL import Image

PROJECT = Path(__file__).resolve().parent
GAME = PROJECT.parents[2]
STAGE = PROJECT / 'stage/Data'
DATA = GAME / 'Data'
sys.path.extend(str(p) for p in (
    PROJECT / 'landscape', PROJECT.parent / 'lighting_lab', GAME / 'Tools/FalloutAnimationPipeline',
    GAME / 'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly/pyn'))
from flowers import SPECIES
from garden import water_tiles,reflection_bounds,WATER,UNITS
from native_shared_geometry import Reader
from bgsmaterial import BGSMaterial, BGEMaterial
from ba2_assets import read_asset
from game_test.plugin_records import records
from forest.wind_layout import models as wind_models, placed_base

PACKAGE_TYPES = {'.esp', '.nif', '.dds', '.bgsm', '.bgem', '.dll'}
DIRECTORIES = {'.nif': 'meshes', '.hkx': 'meshes', '.dds': 'textures',
               '.bgsm': 'materials', '.bgem': 'materials'}
CELL = 0x01000800
CELL_GROUP = (struct.pack('<I', CELL).hex(), 9)


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def asset_path(name):
    if isinstance(name, bytes):
        name = name.rstrip(b'\0').decode('utf-8')
    name = name.replace('\\', '/').lower().removeprefix('data/')
    part = PurePosixPath(name)
    if part.is_absolute() or '..' in part.parts or ':' in name:
        raise ValueError(f'Unsafe asset path {name}')
    prefix = DIRECTORIES[part.suffix]
    return name if name.startswith(prefix + '/') else f'{prefix}/{name}'


def nif_paths(path):
    raw = path.read_bytes()
    r = Reader(raw)
    newline = raw.index(b'\n', 0, 128)
    r.take(newline + 1)
    version, endian, user, count, stream = r.values('IBIII')
    if (version, endian, user, stream) != (0x14020007, 1, 12, 130):
        raise ValueError('Not a Fallout 4 NIF')
    for _ in range(4):
        r.take(r.one('B'))
    types = [r.take(r.one()).decode() for _ in range(r.one('H'))]
    indices = r.values(f'{count}H')
    sizes = r.values(f'{count}I')
    strings, _ = r.values('II')
    paths = set()
    def add(value):
        if PurePosixPath(value.lower()).suffix in DIRECTORIES:
            paths.add(asset_path(value))
    for _ in range(strings):
        add(r.take(r.one()).decode().rstrip('\0'))
    r.take(4 * r.one())
    for idx, size in zip(indices, sizes):
        kind = types[idx]
        if kind == 'BSShaderTextureSet':
            block = Reader(r.take(size))
            for _ in range(block.one()):
                add(block.take(block.one()).decode().rstrip('\0'))
        elif kind == 'BSEffectShaderProperty':
            body = r.take(size)
            for m in re.finditer(rb'(?:textures|materials)[/\\][\w ./\\-]+?\.(?:dds|bgsm|bgem)', body, re.I):
                add(m.group().decode())
        else:
            # Geometry and Havok block payloads are opaque to this dependency check.
            r.offset += size
    roots = r.values(f'{r.one()}i')
    if not roots or any(i < 0 or i >= count for i in roots) or r.offset != len(raw):
        raise ValueError('Invalid NIF root table or payload lengths')
    return paths


def material(raw):
    constructors = {b'BGSM': BGSMaterial, b'BGEM': BGEMaterial}
    value = constructors[raw[:4]]()
    # Use the parser with a stream so a decode failure propagates to the report.
    value._read(io.BytesIO(raw))
    return value


def dds_header(path):
    with path.open('rb') as stream:
        head = stream.read(148)
    if head[:4] != b'DDS ' or struct.unpack_from('<I', head, 4)[0] != 124:
        raise ValueError('Invalid DDS header')
    height, width = struct.unpack_from('<II', head, 12)
    mips = struct.unpack_from('<I', head, 28)[0] or 1
    cube = struct.unpack_from('<I', head, 112)[0] & 0xfe00
    tag = head[84:88]
    fmt = struct.unpack_from('<I', head, 128)[0] if tag == b'DX10' else None
    label = f'DXGI-{fmt}' if fmt is not None else tag.decode('ascii').strip('\0') or 'RGB'
    if min(width, height) <= 0 or mips > max(width, height).bit_length() or cube not in (0, 0xfe00):
        raise ValueError('Invalid DDS dimensions, mip count or cube faces')
    compressed = {b'DXT1':8, b'ATI1':8, b'BC4U':8, b'DXT3':16, b'DXT5':16, b'ATI2':16, b'BC5U':16}
    block = compressed.get(tag)
    if fmt in (70,71,72,79,80,81): block = 8
    if fmt in (73,74,75,76,77,78,82,83,84,94,95,96,97,98,99): block = 16
    if block:
        size = sum(max(1, ((width >> m) + 3)//4)*max(1, ((height >> m) + 3)//4)*block for m in range(mips))
        expected = (148 if fmt is not None else 128) + size*(6 if cube else 1)
        if path.stat().st_size != expected:
            raise ValueError(f'DDS payload length differs from its declared BC mip chain ({expected} bytes)')
    return dict(width=width, height=height, mips=mips, faces=6 if cube else 1, format=label)


def archive_hits(archives, wanted):
    result = {}
    for archive in archives:
        if not wanted.difference(result): break
        with archive.open('rb') as stream:
            magic, _, _, count, offset = struct.unpack('<4sI4sIQ', stream.read(24))
            if magic != b'BTDX': raise ValueError(f'Invalid BA2 {archive.name}')
            stream.seek(offset)
            r = Reader(stream.read())
        for _ in range(count):
            name = r.take(r.one('H')).decode().replace('\\', '/').lower()
            if name in wanted:
                result[name] = archive.name
    return result


def plugin_audit(path, edges, errors):
    rows = json.loads((PROJECT/'landscape/flora-layout.json').read_bytes())
    catalog = {row[0]:i for i, row in enumerate(SPECIES)}
    by_id = {}
    for rec in records(path):
        if rec.form_id in by_id:
            errors.append(f'Duplicate FormID {rec.form_id:08X}')
        by_id[rec.form_id] = rec
        if rec.signature in (b'STAT', b'ACTI', b'MSTT', b'CELL'):
            for sig, value in rec.subs():
                if sig in (b'MODL', b'XWEM'): edges['moongarden.esp'].add(asset_path(value))
    counts = Counter()
    variants = Counter()
    listed = set()
    wind = wind_models()
    flora_bases = {r.form_id for r in by_id.values() if r.signature == b'STAT' and
                  b'moongarden\\flora\\' in dict(r.subs()).get(b'MODL', b'').lower()}
    for row in rows:
        name, variant = row['species'], row['variant']
        i = catalog[name]
        fid = 0x01000000 + int(row['ref'], 16)
        variant_num = variant == name + 'B'
        base_id = 0x01001000 + i + 32*variant_num
        rec, base = by_id[fid], by_id[base_id]
        b, f = dict(base.subs()), dict(rec.subs())
        ref_num = fid - 0x01002000 - i*64
        actual = (*struct.unpack('<6f', f[b'DATA']), struct.unpack('<f', f.get(b'XSCL', struct.pack('<f',1)))[0])
        target = (*row['pos'], *row['rot'], row['scale'])
        ok = (fid not in listed and variant in (name, name+'B') and 0 <= ref_num < 64 and
              base.signature == b'STAT' and base_id in flora_bases and base.editor_id == 'MoonGarden'+variant and
              asset_path(b[b'MODL']) == f'meshes/moongarden/flora/{variant.lower()}.nif' and
              rec.signature == b'REFR' and rec.editor_id == f'MoonGarden{name}{ref_num:02}' and
              CELL_GROUP in rec.groups and struct.unpack('<I',f[b'NAME'])[0] == placed_base(base_id,row['pos'],wind) and
              all(math.isclose(a,t,rel_tol=0,abs_tol=.001) for a,t in zip(actual,target)))
        if not ok: errors.append(f'Flora placement mismatch {fid:08X} ({name})')
        counts[name] += 1
        variants[variant] += 1
        listed.add(fid)
    refs = {r.form_id:struct.unpack('<I',dict(r.subs())[b'NAME'])[0]
            for r in by_id.values() if r.signature == b'REFR'}
    flower_models = flora_bases | {0x01000000|wind[k]['local'] for k in flora_bases if k in wind}
    actual_flowers = {fid for fid, base in refs.items() if base in flower_models}
    if set(counts) != set(catalog) or len(counts) != 20 or actual_flowers != listed:
        errors.append('Placed flower references and the 20-species catalog/layout disagree')
    water_counts = {k:sum(base==v for base in refs.values())
                    for k,v in [('native',0x01000803),('reflection',0x01000806)]}
    cell = dict(by_id[CELL].subs())
    tiles=water_tiles()
    tile_refs=[struct.unpack('<6f',dict(by_id[fid].subs())[b'DATA'])[:3] for fid,base in refs.items() if base==0x01000803]
    mirror_refs=[struct.unpack('<6f',dict(by_id[fid].subs())[b'DATA'])[:3] for fid,base in refs.items() if base==0x01000806]
    mirror_bounds=struct.unpack('<6h',dict(by_id[0x01000806].subs())[b'OBND'])
    if (water_counts['native']!=len(tiles) or {(x,y) for x,y,z in tile_refs}!=set(tiles) or
        any(abs(z-WATER*UNITS)>.001 for x,y,z in tile_refs) or len(mirror_refs)!=1 or
        mirror_refs[0][:2]!=(0,0) or abs(mirror_refs[0][2]-(WATER*UNITS+1.6))>.001 or
        list(mirror_bounds)!=reflection_bounds(tiles) or
        struct.unpack('<I',cell[b'XCWT'])[0] != 0x01000802 or
        asset_path(cell[b'XWEM']) != 'textures/moongarden/moonreflection.dds'):
        errors.append('Native cell water and placed reflection surfaces disagree')
    forest=json.loads((PROJECT/'forest/placements.json').read_bytes())
    reaches=json.loads((PROJECT/'landscape/river-petals.json').read_bytes())
    cherry=next(r for r in json.loads((PROJECT/'scene-assets.json').read_bytes()) if r['id']=='MoonGardenCherry')
    def check_model(base_number,mesh,signature,placements):
        fid=0x01000000|base_number
        base=by_id[fid]
        if (base.signature!=signature or asset_path(dict(base.subs())[b'MODL'])!=asset_path(mesh)
                or (signature==b'MSTT' and not base.flags & 0x10000)):
            errors.append(f'Incorrect forest or animated base {fid:08X}')
        for r in placements:
            placed=by_id[0x01000000|r['local']]
            values=dict(placed.subs())
            expected=(*r['pos'],*r.get('rot',(0,0,0)),r.get('scale',1))
            actual=(*struct.unpack('<6f',values[b'DATA']),struct.unpack('<f',values.get(b'XSCL',struct.pack('<f',1)))[0])
            if (refs.get(placed.form_id)!=placed_base(fid,r['pos'],wind) or CELL_GROUP not in placed.groups or
                any(abs(a-b)>.001 for a,b in zip(expected,actual))):
                errors.append(f'Incorrect forest or animated placement {placed.form_id:08X}')
    for row in forest:check_model(row['local'],row['mesh'],b'STAT',row['refs'])
    for row in wind.values():check_model(row['local'],row['mesh'],b'MSTT',[])
    for row in json.loads((PROJECT/'landscape/gust-petals.json').read_bytes()):
        check_model(row['local'],row['mesh'],b'MSTT',[{'local':row['ref'],'pos':row['pos']}])
    check_model(0x2F00,cherry['mesh'],b'MSTT',cherry['refs'])
    for i,reach in enumerate(reaches):
        check_model(0x3000+i,reach['mesh'],b'MSTT',[{'local':0x3100+i,'pos':reach['pos']}])
    return dict(records=len(by_id), species=dict(counts), variants=dict(variants),
                placed_flower_references=len(actual_flowers), water_surfaces=water_counts,
                wind_cherries=len(cherry['refs']),petal_reaches=len(reaches),
                forest_placements={row['id']:len(row['refs']) for row in forest})


def texture_channels(mat, headers, errors, label):
    checks = {}
    for slot in ('Diffuse', 'Normal', 'Specular'):
        path = asset_path(mat.textures[slot])
        hdr = headers[path]
        with Image.open(STAGE/path) as img:
            native_mode = img.mode
            bands = img.convert('RGBA').resize((256,256), Image.Resampling.BOX).split()
            extrema = [channel.getextrema() for channel in bands]
            if slot == 'Diffuse':
                # Full-resolution alpha includes very fine opaque and transparent foliage.
                alpha = img.getchannel('A').getextrema() if 'A' in img.getbands() else (255,255)
                expected_alpha = mat.alphatest
                if expected_alpha and not (alpha[0] < mat.alphatestref <= alpha[1]):
                    errors.append(f'{label}: alpha-test coverage missing')
            elif slot == 'Normal':
                if any(lo==hi for lo,hi in extrema[:2]):
                    errors.append(f'{label}: tangent-space normal X/Y is constant')
            elif all(lo==hi for lo,hi in extrema[:2]):
                errors.append(f'{label}: specular and smoothness map has no variation')
        checks[slot] = dict(path=path, header=hdr, mode=native_mode, sampled_ranges_rgba=extrema)
        if slot == 'Diffuse': checks[slot]['alpha_range'] = alpha
    dims = {(v['header']['width'],v['header']['height']) for v in checks.values()}
    if len(dims) != 1 or any(v['header']['mips'] <= 1 for v in checks.values()):
        errors.append(f'{label}: diffuse/normal/specular atlas sizes or mips disagree')
    return dict(two_sided=bool(mat.twoSided), alpha_test=bool(mat.alphatest),
                alpha_threshold=mat.alphatestref, slots=checks)


def audit(stage_only):
    errors = []
    package = {p.relative_to(STAGE).as_posix().lower():p for p in sorted(STAGE.rglob('*'))
               if p.is_file() and p.suffix.lower() in PACKAGE_TYPES}
    edges = defaultdict(set)
    headers, materials, hashes = {}, {}, {}
    missing, changed = [], []
    plugin = plugin_audit(STAGE/'MoonGarden.esp', edges, errors)
    for name,p in package.items():
        hashes[name] = sha256(p)
        if not stage_only:
            live = DATA/p.relative_to(STAGE)
            if not live.is_file(): missing.append(name)
            elif sha256(live) != hashes[name]: changed.append(name)
        try:
            if name.endswith('.nif'): edges[name].update(nif_paths(p))
            elif name.endswith(('.bgsm','.bgem')):
                materials[name] = mat = material(p.read_bytes())
                edges[name].update(asset_path(v) for v in mat.textures.values())
            elif name.endswith('.dds'): headers[name] = dds_header(p)
        except Exception as e:
            errors.append(f'{name}: {type(e).__name__}: {e}')
    wanted = {v for values in edges.values() for v in values}
    unresolved = wanted - package.keys()
    external = {v for v in unresolved if '/moongarden/' not in v}
    archives = sorted(DATA.glob('Fallout4 - *.ba2'))
    base = archive_hits(archives,external)
    # The vanilla ground materials point onward to their native texture atlases.
    for name,archive in list(base.items()):
        if name.endswith(('.bgsm','.bgem')):
            mat = material(read_asset(DATA/archive,name))
            edges[name].update(asset_path(v) for v in mat.textures.values())
    all_paths = {v for values in edges.values() for v in values}
    remaining = all_paths - package.keys() - base.keys()
    base.update(archive_hits(archives, {v for v in remaining if '/moongarden/' not in v}))
    absent = sorted(all_paths-package.keys()-base.keys())
    if absent: errors.append('Unresolved package dependencies: '+', '.join(absent))
    coverage = {}
    for key in ('flora/meadowbotanicals', 'flora/woodland/woodland','cherrycrown'):
        label = 'materials/moongarden/'+key+'.bgsm'
        try:
            coverage[key] = texture_channels(materials[label],headers,errors,label)
            if not coverage[key]['two_sided']: errors.append(f'{label}: foliage is single sided')
            if key=='cherrycrown' and not coverage[key]['alpha_test']:
                errors.append(f'{label}: cherry billboard cutout is disabled')
        except Exception as e:
            errors.append(f'{label}: {type(e).__name__}: {e}')
    meadow = json.loads((PROJECT/'flora/meadow/export-report.json').read_bytes())
    for variant in plugin['variants']:
        nif = f'meshes/moongarden/flora/{variant.lower()}.nif'
        atlas = 'flora/meadowbotanicals' if variant in meadow else 'flora/woodland/woodland'
        if f'materials/moongarden/{atlas}.bgsm' not in edges[nif]:
            errors.append(f'{variant}: placed species mesh does not bind its botanical atlas')
    for name, dims in {'lunarsilk':(8192,4096,1), 'moonreflection':(1024,1024,6), 'streammirror':(1024,1024,6)}.items():
        h = headers.get(f'textures/moongarden/{name}.dds',{})
        if tuple(h.get(k) for k in ('width','height','faces')) != dims:
            errors.append(f'{name}: final sky dimensions or cubemap faces missing')
    install = None
    if not stage_only:
        required = ('Fallout4.exe','f4se_loader.exe','f4se_1_11_240.dll','Data/Fallout4.esm',
                    'Data/F4SE/Plugins/DearModdingUI.dll','Data/F4SE/Plugins/version-1-11-240-0.bin')
        prereqs = {k:(GAME/k).is_file() for k in required}
        profile = Path(os.environ['LOCALAPPDATA'])/'Fallout4/plugins.txt'
        enabled = profile.is_file() and '*moongarden.esp' in {
            ln.strip().lower() for ln in profile.read_text(encoding='utf-8-sig').splitlines()}
        install = dict(compared=len(hashes), missing=missing, differing_sha256=changed,
                       enabled_in_profile=enabled, runtime_dependencies=prereqs,
                       passed=not missing and not changed and enabled and all(prereqs.values()))
    return dict(time_utc=datetime.now(timezone.utc).isoformat(), mode='stage-only' if stage_only else 'installed',
                passed=not errors and (stage_only or install['passed']), errors=errors,
                files=len(package), sha256=hashes, plugin=plugin, foliage_maps=coverage,
                dds=headers, dependencies={k:sorted(v) for k,v in edges.items()}, base_archive_matches=base,
                unresolved=absent, installed=install)


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--stage-only', action='store_true', help='Skip installed hashes and profile state.')
    args.add_argument('--output', type=Path, help='Override the report destination.')
    opt = args.parse_args()
    output = opt.output or PROJECT/('stage-audit.json' if opt.stage_only else 'release-audit.json')
    try:
        result = audit(opt.stage_only)
    except Exception as exc:
        result = dict(passed=False, errors=[f'{type(exc).__name__}: {exc}'])
    with output.with_suffix(output.suffix+'.tmp').open('w',encoding='utf-8') as stream:
        json.dump(result,stream,indent=2)
        stream.write('\n')
    Path(stream.name).replace(output)
    print(('PASS' if result['passed'] else 'FAIL'), str(output))
    for err in result['errors']: print(err)
    if result.get('installed') and not result['installed']['passed']: print(result['installed'])
    sys.exit(0 if result['passed'] else 1)
