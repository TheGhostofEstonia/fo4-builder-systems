"""Staged native material EnvMap authoring from the existing six-face bake owner."""
import io
import json
import math
from pathlib import Path
import re
import subprocess
import time
import uuid

from . import GAME, ROOT, PIPELINE
from .material_files import READER, _reader, inspect_material, patch_material, relative, sha
from .reflection_cube import CONTRACT, SIZE, validate_probe, inspect_cube, digest
from installation import write, transact
from production_build import lock

WORKSPACE = ROOT/'reflections'


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,39}', value):
        raise ValueError('Use a reflection project id with 1..40 letters, digits or underscores')
    return value


def _resolve(value, base):
    path = Path(value)
    return path.resolve() if path.is_absolute() else (base/path).resolve()


def _blender(game):
    config = game/'Tools/FalloutAnimationPipeline/config.json'
    return Path(json.loads(config.read_text())['blender']).resolve()


def inspect_reflective_material(path):
    raw = Path(path).read_bytes()
    info = inspect_material(raw)
    if info['signature'] != 'BGSM' or 'EnvMap' not in info['textures']:
        raise ValueError('The verified native path requires an environment-mapped FO4 BGSM v2 material')
    material = _reader(READER).BGSMaterial()
    material._read(io.BytesIO(raw))  # layout already strictly validated by its owning reader wrapper
    if not material.environmentMapping or material.environmentMappingMaskScale <= 0:
        raise ValueError('Enable environment mapping and a positive environment mask scale explicitly in the source material first')
    if not material.specularEnabled or material.specularMult <= 0 or max(material.specularColor) <= 0:
        raise ValueError('Configure a nonzero specular response explicitly in the source material first')
    if info['textures'].get('RootMaterialPath'):
        raise ValueError('This bounded path requires a resolved material without root inheritance; inheritance precedence is not guessed')
    return dict(info, configured_environment_mapping=True)


def _schema(value):
    required = {'schema', 'id', 'probe', 'material', 'exposure_ev', 'prefilter_samples'}
    if not isinstance(value, dict) or set(value) != required or value['schema'] != 1:
        raise ValueError('Reflection recipe needs schema/id/probe/material/exposure_ev/prefilter_samples')
    _identifier(value['id'])
    material = value['material']
    if not isinstance(material, dict) or not {'source', 'sha256'} <= set(material) or set(material)-{'source', 'sha256', 'destination'}:
        raise ValueError('Reflection material needs its source and expected SHA-256; destination is optional')
    if material.get('destination'):
        relative(material['destination'], 'Materials', ('.bgsm',))
    exposure, samples = value['exposure_ev'], value['prefilter_samples']
    if isinstance(exposure, bool) or not isinstance(exposure, (float, int)) or not math.isfinite(exposure) or not -32 <= exposure <= 32:
        raise ValueError('Choose an explicit finite exposure from -32 to 32 EV')
    if type(samples) is not int or not 32 <= samples <= 2048:
        raise ValueError('Choose 32..2048 offline GGX prefilter samples explicitly')
    return value


def bake(source, origin, samples=64, *, workspace=WORKSPACE, game=GAME, log=print):
    """Reuse blender_probe.py unchanged, retaining all six 128px HDR faces."""
    source, workspace, game = Path(source).resolve(), Path(workspace).resolve(), Path(game).resolve()
    if source.suffix.lower() != '.blend' or not source.is_file():
        raise ValueError('Choose a saved Blender scene')
    if len(origin) != 3 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in origin):
        raise ValueError('Enter three finite world coordinates in the saved Blender scene')
    if type(samples) is not int or not 1 <= samples <= 1024:
        raise ValueError('Choose 1..1024 Cycles samples')
    blender = _blender(game)
    job = workspace/'bakes'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8])
    job.mkdir(parents=True)
    output = job/'probe.json'
    script = ROOT/'blender_probe.py'
    before = {str(source): digest(source), str(blender): digest(blender), str(script): digest(script),
              str(ROOT/'probes.py'): digest(ROOT/'probes.py')}
    result = subprocess.run([str(blender), '--background', '--factory-startup', '--disable-autoexec', '--python-exit-code', '1',
        '--python', str(script), '--', '--source', str(source), '--output', str(output), '--origin', *map(str, origin),
        '--resolution', str(SIZE), '--samples', str(samples)], capture_output=True, text=True,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=3600)
    write(job/'bake.log', (result.stdout+result.stderr).encode())
    if result.returncode or not output.is_file():
        raise ValueError('Six-face Blender bake failed; see '+str(job/'bake.log'))
    checked = validate_probe(output)
    if any(digest(path) != expected for path, expected in before.items()):
        raise ValueError('A bake source/tool changed while rendering')
    receipt = {'schema': 1, 'inputs': before, 'outputs': {**{p: h for p, h in checked['dependencies'].items() if p not in before}},
               'probe': str(output), 'source_saved': False, 'resolution': SIZE,
               'scope': 'Existing Cycles radiance bake owner; source world XYZ must match exported FO4 geometry. External scene assets need the incremental adapter dependency scan.'}
    write(job/'bake-receipt.json', json.dumps(receipt, indent=2).encode())
    log('Retained reflection HDR bake: '+str(output))
    return output


def stage(recipe_path, *, workspace=WORKSPACE, game=GAME, log=print):
    recipe_path, workspace, game = Path(recipe_path).resolve(), Path(workspace).resolve(), Path(game).resolve()
    recipe = _schema(json.loads(recipe_path.read_text(encoding='utf-8-sig')))
    name = recipe['id']
    material = _resolve(recipe['material']['source'], recipe_path.parent)
    info = inspect_reflective_material(material)
    if info['sha256'] != recipe['material']['sha256']:
        raise ValueError('Source material changed; inspect it and review its hash intentionally')
    source_probe = _resolve(recipe['probe'], recipe_path.parent)
    source = validate_probe(source_probe)
    output = workspace/name/'builds'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8])
    cube_relative = 'Textures/CKWorldTools/ReflectionProbes/'+name+'/'+name+'.dds'
    material_relative = relative(recipe['material'].get('destination') or
                                 'Materials/CKWorldTools/ReflectionProbes/'+name+'/'+material.name, 'Materials', ('.bgsm',))
    blender = _blender(game)
    inputs = {str(recipe_path): digest(recipe_path), str(material): info['sha256'], **source['dependencies'],
              str(blender): digest(blender), str(READER): digest(READER)}
    for path in (Path(__file__), ROOT/'reflection_cube.py', ROOT/'reflection_blender.py', ROOT/'material_files.py'):
        inputs[str(path.resolve())] = digest(path)
    with lock(workspace/name/'build.lock'):
        output.mkdir(parents=True)
        raw_material = material.read_bytes()
        write(output/'original.bgsm', raw_material)
        job = {'probe': str(source_probe), 'output': str(output/'Data'/cube_relative),
               'exposure_ev': recipe['exposure_ev'], 'prefilter_samples': recipe['prefilter_samples']}
        write(output/'filter-job.json', json.dumps(job, indent=2).encode())
        log('Reprojecting retained HDR faces and filtering roughness mips')
        result = subprocess.run([str(blender), '--background', '--factory-startup', '--disable-autoexec', '--python-exit-code', '1',
            '--python', str(ROOT/'reflection_blender.py'), '--', '--job', str(output/'filter-job.json')],
            capture_output=True, text=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=1800)
        write(output/'filter.log', (result.stdout+result.stderr).encode())
        if result.returncode:
            raise ValueError('Reflection filtering failed; see '+str(output/'filter.log'))
        cube = inspect_cube(output/'Data'/cube_relative)
        filtering = json.loads((output/'Data'/cube_relative).with_suffix('.json').read_text())
        if filtering.get('contract') != CONTRACT or filtering.get('hdr_clipping') is not False:
            raise ValueError('Reflection filter returned an incompatible/unsafe contract')
        write(output/'Data'/material_relative, patch_material(raw_material, {'EnvMap': cube_relative}))
        if any(digest(path) != expected for path, expected in inputs.items()):
            raise ValueError('Reflection source/tool changed during staging')
        files = {path: {'sha256': digest(output/'Data'/path)} for path in (cube_relative, material_relative)}
        registry = workspace/name/'installed.json'
        owned = json.loads(registry.read_text()).get('files', {}) if registry.is_file() else {}
        for relative_path, item in files.items():
            target = game/'Data'/relative_path
            before = digest(target) if target.is_file() else None
            allowed = {None, item['sha256'], owned.get(relative_path.casefold())}
            if relative_path == material_relative:
                allowed.add(info['sha256'])
            if before not in allowed:
                raise ValueError('Refusing to replace an unowned/edited reflection asset: '+relative_path)
            item['before_sha256'] = before
        plan = {'schema': 1, 'contract': CONTRACT, 'id': name, 'game': str(game), 'recipe': recipe, 'recipe_path': str(recipe_path),
                'files': files, 'cube': cube_relative, 'material': material_relative, 'inputs': inputs,
                'source_material_sha256': info['sha256'], 'cube_validation': cube,
                'filter_receipt': str((output/'Data'/cube_relative).with_suffix('.json')),
                'filter_receipt_sha256': digest((output/'Data'/cube_relative).with_suffix('.json')),
                'scope': 'Material-assigned static reflection captured at one authored origin. No native spatial probe record, box projection, interpolation or wall-visibility system.',
                'capture_origin_source_units': source['probe']['source'].get('origin_source_units'),
                'native_record_authored': False, 'spatial_selection': False, 'runtime_accepted': False,
                'refresh': 'Close Fallout 4 and CK, publish, then restart fullscreen through F4SE. No live texture-cache refresh.'}
        write(output/'plan.json', json.dumps(plan, indent=2).encode())
    return output/'plan.json'


def checked_plan(plan_path, *, workspace=WORKSPACE, game=GAME):
    path, workspace, game = Path(plan_path).resolve(), Path(workspace).resolve(), Path(game).resolve()
    if not path.is_relative_to(workspace) or path.name != 'plan.json':
        raise ValueError('Choose a staged reflection authoring plan')
    plan = json.loads(path.read_text())
    recipe = _schema(plan['recipe'])
    name = _identifier(plan['id'])
    if recipe['id'] != name or path.parent.parent.parent != workspace/name or Path(plan['game']).resolve() != game or plan.get('schema') != 1 or plan.get('contract') != CONTRACT:
        raise ValueError('Reflection plan identity/installation mismatch')
    for source, expected in plan['inputs'].items():
        if digest(source) != expected:
            raise ValueError('A reflection source/tool changed; bake/stage again: '+source)
    if not plan.get('recipe_path'):
        raise ValueError('This reflection plan needs staging again to bind its source recipe')
    recipe_path = Path(plan['recipe_path']).resolve()
    if plan['inputs'].get(str(recipe_path)) != digest(recipe_path):
        raise ValueError('The source reflection recipe is missing from its reviewed inputs')
    if _schema(json.loads(recipe_path.read_text(encoding='utf-8-sig'))) != recipe:
        raise ValueError('Embedded reflection recipe differs from its reviewed source; stage again')
    material_source = _resolve(recipe['material']['source'], recipe_path.parent)
    material_info = inspect_reflective_material(material_source)
    if plan['inputs'].get(str(material_source)) != material_info['sha256']:
        raise ValueError('Source reflective material is missing from the reviewed inputs')
    for implementation in (READER.resolve(), Path(__file__).resolve(), ROOT/'reflection_cube.py', ROOT/'reflection_blender.py', ROOT/'material_files.py'):
        if plan['inputs'].get(str(implementation)) != digest(implementation):
            raise ValueError('Required reflection implementation provenance is missing; stage again')
    cube_relative = 'Textures/CKWorldTools/ReflectionProbes/'+name+'/'+name+'.dds'
    material_relative = relative(plan['material'], 'Materials', ('.bgsm',))
    expected_material = relative(recipe['material'].get('destination') or
        'Materials/CKWorldTools/ReflectionProbes/'+name+'/'+material_source.name, 'Materials', ('.bgsm',))
    if material_relative != expected_material:
        raise ValueError('Reflection material destination differs from its reviewed recipe')
    if set(plan['files']) != {cube_relative, material_relative} or plan['cube'] != cube_relative:
        raise ValueError('Unexpected reflection publication set')
    original = (path.parent/'original.bgsm').read_bytes()
    if sha(original) != plan['source_material_sha256'] or sha(original) != recipe['material']['sha256']:
        raise ValueError('Source reflection material snapshot changed')
    if original != material_source.read_bytes():
        raise ValueError('Reflection material snapshot differs from its actual source')
    filter_receipt = (path.parent/'Data'/cube_relative).with_suffix('.json')
    if digest(filter_receipt) != plan['filter_receipt_sha256']:
        raise ValueError('Reflection filter receipt changed')
    cube = inspect_cube(path.parent/'Data'/cube_relative)
    if cube['contract'] != CONTRACT:
        raise ValueError('Reflection cube contract changed')
    patched = patch_material(original, {'EnvMap': cube_relative})
    registry = workspace/name/'installed.json'
    owned = json.loads(registry.read_text()).get('files', {}) if registry.is_file() else {}
    changes = {}
    for relative_path, item in plan['files'].items():
        staged = (path.parent/'Data'/relative_path).resolve()
        target = (game/'Data'/relative_path).resolve()
        if not staged.is_relative_to(path.parent/'Data') or not target.is_relative_to(game/'Data'):
            raise ValueError('Reflection destination escaped Data')
        raw = staged.read_bytes()
        before = digest(target) if target.exists() else None
        if sha(raw) != item['sha256'] or before != item['before_sha256']:
            raise ValueError('Staged/installed reflection asset changed; stage again')
        allowed = {None, item['sha256'], owned.get(relative_path.casefold())}
        if relative_path == material_relative:
            allowed.add(sha(original))
            if raw != patched:
                raise ValueError('Reflection material contains edits beyond its EnvMap texture path')
        if before not in allowed:
            raise ValueError('Refusing an unowned/edited reflection destination')
        changes[target] = raw
    return plan, changes


def publish(plan_path, *, workspace=WORKSPACE, game=GAME):
    from .session import require_closed
    require_closed()
    plan, changes = checked_plan(plan_path, workspace=workspace, game=game)
    registry = Path(workspace)/plan['id']/'installed.json'
    changes[registry] = json.dumps({'plan': str(Path(plan_path).resolve()),
        'files': {path.casefold(): item['sha256'] for path, item in plan['files'].items()}}, indent=2).encode()
    with lock(Path(workspace)/plan['id']/'build.lock'):
        require_closed()
        # Re-read under the project lock; another staged publication must not
        # slip between ownership checks and the existing transaction owner.
        checked_plan(plan_path, workspace=workspace, game=game)
        result = transact(changes, history=Path(workspace)/plan['id']/'install-history', label='Authored material reflection '+plan['id'])
    return {'receipt': result['receipt'], 'files': len(plan['files']), 'scope': plan['scope'],
            'runtime_accepted': False, 'native_record_authored': False, 'refresh': plan['refresh']}
