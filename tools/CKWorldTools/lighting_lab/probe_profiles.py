"""Checked handoff from a Blender radiance bake to the native interior loader."""
import hashlib
import json
import math
from pathlib import Path
import re
import time
import tomllib
import uuid

from . import GAME, ROOT, TOOLS
from .probes import BASIS
from installation import digest, transact, write

PROFILE = Path('Data/F4SE/Plugins/FO4CommunityShaders/InteriorProbes.toml')
REGISTRY = ROOT/'probes-installed.json'


def cell_key(value):
    if not isinstance(value, str):
        raise ValueError('CELL needs a portable 0xLocalID~Plugin.esp key')
    match = re.fullmatch(r'0x([0-9a-fA-F]{1,6})~([^<>:"/\\|?*\x00-\x1f]+\.(?:esp|esm|esl))', value, re.I)
    if not match or not int(match[1], 16) or match[2] != match[2].strip():
        raise ValueError('CELL needs a portable 0xLocalID~Plugin.esp key')
    return f'0x{int(match[1], 16):X}~{match[2]}'


def finite(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'Expected a finite number in {low}..{high}')
    return value


def validate(document):
    if not isinstance(document, dict) or set(document) != {'version', 'basis', 'units', 'probes'}:
        raise ValueError('Unexpected interior-probe document fields')
    if type(document['version']) is not int or document['version'] != 1 or document['basis'] != BASIS or document['units'] != 'scene_linear_radiance':
        raise ValueError('Probe basis, units or version differs from the native loader')
    entries, keys = document['probes'], set()
    if not isinstance(entries, list) or not 1 <= len(entries) <= 64:
        raise ValueError('Expected 1..64 interior-cell profiles')
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) - {'cell', 'shR', 'shG', 'shB', 'scale'} or not {'cell', 'shR', 'shG', 'shB'} <= set(entry):
            raise ValueError('Unexpected interior-probe entry fields')
        key = cell_key(entry['cell']).casefold()
        if key in keys:
            raise ValueError('Duplicate interior CELL profile')
        keys.add(key)
        for channel in ('shR', 'shG', 'shB'):
            values = entry[channel]
            if not isinstance(values, list) or len(values) != 4:
                raise ValueError('Each radiance channel needs four SH coefficients')
            for value in values:
                finite(value, -65504, 65504)
            if values[0] < 0:
                raise ValueError('Probe DC radiance cannot be negative')
        finite(entry.get('scale', 1), 0, 10)
    return document


def encode(document):
    validate(document)
    lines = ['# CKWorldTools authored interior radiance; restart Fallout 4 after publishing.',
             'version = 1', 'basis = '+json.dumps(BASIS), 'units = "scene_linear_radiance"']
    for entry in document['probes']:
        lines += ['', '[[probes]]', 'cell = '+json.dumps(cell_key(entry['cell']), ensure_ascii=False)]
        for channel in ('shR', 'shG', 'shB'):
            lines.append(channel+' = '+json.dumps(entry[channel], allow_nan=False))
        lines.append('scale = '+repr(float(entry.get('scale', 1))))
    raw = ('\n'.join(lines)+'\n').encode('utf-8')
    if len(raw) > 1024*1024:
        raise ValueError('Profile exceeds the native 1 MiB limit')
    validate(tomllib.loads(raw.decode('utf-8')))
    return raw


def stage(probe, cell, scale=1, game=GAME):
    from .audit import audit
    probe, game, cell = Path(probe).resolve(), Path(game).resolve(), cell_key(cell)
    finite(scale, 0, 10)
    value = json.loads(probe.read_text(encoding='utf-8-sig'))
    if value.get('basis') != BASIS or value.get('units') != 'scene_linear_radiance':
        raise ValueError('Choose a scene-linear radiance bake in the native SH basis')
    coefficients = value.get('coefficients_rgb')
    if not isinstance(coefficients, list) or len(coefficients) != 3:
        raise ValueError('Bake needs RGB SH coefficients')
    entry = dict(zip(('shR', 'shG', 'shB'), coefficients), cell=cell, scale=scale)
    target = game/PROFILE
    old = target.read_bytes() if target.exists() else None
    owned = json.loads(REGISTRY.read_text()) if REGISTRY.exists() else {}
    before = hashlib.sha256(old).hexdigest() if old is not None else None
    if old is not None and before != owned.get('sha256'):
        raise ValueError('Preserve the existing manually edited InteriorProbes.toml before publishing through this tool')
    document = validate(tomllib.loads(old.decode('utf-8-sig'))) if old else {
        'version': 1, 'basis': BASIS, 'units': 'scene_linear_radiance', 'probes': []}
    document['probes'] = [e for e in document['probes'] if cell_key(e['cell']).casefold() != cell.casefold()] + [entry]
    raw = encode(document)
    output = ROOT/'probes'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    output.mkdir(parents=True)
    # Saved-record resolution is independent of runtime load-order indices.
    local_id, plugin = cell.split('~')
    report = audit(plugin+'|'+f'{int(local_id, 16):06X}', output/'cell-audit', game=game, assets=False)
    if not report['cell'].get('interior'):
        raise ValueError('Authored uniform probes are restricted to resolved interior cells')
    source = value.get('source', {})
    dependencies = {str(probe): digest(probe)}
    if source.get('blend') and source.get('sha256'):
        scene = Path(source['blend'])
        if digest(scene) != source['sha256']:
            raise ValueError('Blender scene changed after baking')
        dependencies[str(scene.resolve())] = source['sha256']
    write(output/'InteriorProbes.toml', raw)
    plan = {'schema': 1, 'cell': cell, 'sha256': hashlib.sha256(raw).hexdigest(),
            'before_sha256': before, 'dependencies': dependencies, 'game': str(game),
            'scope': 'One uniform ambient probe per interior CELL. Not a spatial or reflection probe.'}
    write(output/'plan.json', json.dumps(plan, indent=2).encode())
    return output/'plan.json'


def publish(plan_path):
    from .session import require_closed
    require_closed()
    path = Path(plan_path).resolve()
    if not path.is_relative_to((ROOT/'probes').resolve()) or path.name != 'plan.json':
        raise ValueError('Choose a staged Lighting Lab probe plan')
    plan = json.loads(path.read_text())
    if plan['schema'] != 1 or Path(plan['game']).resolve() != GAME.resolve():
        raise ValueError('Probe plan targets a different installation')
    source, target = path.with_name('InteriorProbes.toml'), GAME/PROFILE
    if digest(source) != plan['sha256'] or (digest(target) if target.exists() else None) != plan['before_sha256']:
        raise ValueError('Staged or installed profiles changed; stage again')
    validate(tomllib.loads(source.read_text(encoding='utf-8')))
    for dependency, expected in plan['dependencies'].items():
        if digest(dependency) != expected:
            raise ValueError('Probe source changed; bake/stage again: '+dependency)
    registry = {'plan': str(path), 'sha256': plan['sha256']}
    return transact({target: source.read_bytes(), REGISTRY: json.dumps(registry, indent=2).encode()},
                    history=TOOLS/'install-history', label='Publish authored interior probes')
