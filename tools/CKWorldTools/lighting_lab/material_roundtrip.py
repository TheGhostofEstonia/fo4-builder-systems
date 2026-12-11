"""Opt-in texture edits -> lossless material patch -> guarded closed-game publish."""
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
import uuid

from . import GAME, ROOT, TOOLS
from .material_files import READER, FORMATS, inspect_material, patch_material, inspect_dds, inspect_png, png_data_copy, relative, sha
from installation import digest, write, transact

WORKSPACE = ROOT/'materials'
USAGES = {
    'albedo_opacity': ('Diffuse', 'srgb', 4),
    'tangent_normal_xy': ('Normal', 'linear', 2),
    'model_normal_rgb': ('Normal', 'linear', 3),
    'specular_smoothness_rg': ('Specular', 'linear', 2),
    'emissive_rgb': ('Glow', 'srgb', 3),
    'mask_r': (None, 'linear', 1),
    'rgba': (None, None, 4),
}


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,39}', value):
        raise ValueError('Use a material project id with 1..40 letters, digits or underscores')
    return value


def _resolve(value, parent):
    path = Path(value)
    return (parent/path).resolve() if not path.is_absolute() else path.resolve()


def _schema(recipe):
    if not isinstance(recipe, dict) or recipe.get('schema') != 1 or set(recipe)-{'schema', 'id', 'material', 'textures', 'sources'}:
        raise ValueError('Expected a material-roundtrip recipe with schema 1')
    name = _id(recipe.get('id'))
    material = recipe.get('material')
    if not isinstance(material, dict) or set(material) != {'source', 'sha256', 'destination'}:
        raise ValueError('Material needs source, original sha256 and destination')
    destination = relative(material['destination'], 'Materials', ('.bgsm', '.bgem'))
    textures = recipe.get('textures')
    if not isinstance(textures, list) or not 1 <= len(textures) <= 16:
        raise ValueError('Select 1..16 texture edits explicitly')
    slots, destinations = set(), {destination.casefold()}
    for texture in textures:
        required = {'slot', 'source', 'destination', 'format', 'color_space', 'usage'}
        if not isinstance(texture, dict) or not required <= set(texture) or set(texture)-required-{'allow_channel_loss', 'export_manifest'}:
            raise ValueError('Unexpected texture edit fields')
        target = relative(texture['destination'], 'Textures', ('.dds',))
        if not target.casefold().startswith(('Textures/CKWorldTools/MaterialRoundtrip/'+name+'/').casefold()):
            raise ValueError('Edited textures need this project\'s MaterialRoundtrip namespace')
        if texture['slot'] in slots or target.casefold() in destinations:
            raise ValueError('Duplicate texture slot or destination')
        slots.add(texture['slot']); destinations.add(target.casefold())
        if texture['format'] not in FORMATS or texture['usage'] not in USAGES:
            raise ValueError('Choose a supported format and explicit channel usage')
        expected_slot, space, channels = USAGES[texture['usage']]
        if expected_slot and texture['slot'] != expected_slot:
            raise ValueError('Channel usage does not match the material slot')
        srgb = texture['format'].endswith('_SRGB')
        if texture['color_space'] not in ('srgb', 'linear') or srgb != (texture['color_space'] == 'srgb') or (space and space != texture['color_space']):
            raise ValueError('Texture color space disagrees with its usage or DDS format')
        if FORMATS[texture['format']][2] < channels:
            raise ValueError('Selected DDS format cannot store the declared channels')
        if not isinstance(texture.get('allow_channel_loss', False), bool):
            raise ValueError('allow_channel_loss must be explicitly true or false')
    if not isinstance(recipe.get('sources', {}), dict):
        raise ValueError('sources must map authoring-file paths to expected SHA-256 hashes')
    return recipe


def _convert(source, target, spec, converter):
    if source.suffix.casefold() == '.dds':
        info = inspect_dds(source)
        if info['format'] != spec['format']:
            raise ValueError('DDS input format changes require an explicit authoring export; no automatic recompression')
        write(target, source.read_bytes())
        return info
    if source.suffix.casefold() != '.png':
        raise ValueError('Export edited Blender/GIMP sources to PNG, or provide a validated complete DDS')
    source_info = inspect_png(source)
    if FORMATS[spec['format']][2] < source_info['channels'] and not spec.get('allow_channel_loss', False):
        raise ValueError('This conversion discards source channels; explicitly opt in with allow_channel_loss')
    if spec['format'].startswith('BC1_') and source_info['channels'] in (2, 4) and not spec.get('allow_channel_loss', False):
        raise ValueError('BC1 reduces alpha to one bit; explicitly opt in with allow_channel_loss or choose BC3/BC7')
    if source_info['bits'] == 16:
        raise ValueError('This bounded path preserves 16-bit/HDR sources; export DDS with intentional precision before staging')
    target.parent.mkdir(parents=True, exist_ok=True)
    # The installed legacy texconv is not long-path aware. Keep its input and
    # output short; Python copies the checked product to its final staged path.
    with tempfile.TemporaryDirectory(prefix='ckw-dds-') as folder:
        convert_dir = Path(folder)
        input_path = convert_dir/'source.png'
        raw = source.read_bytes()
        write(input_path, png_data_copy(raw) if spec['color_space'] == 'linear' else raw)
        args = [str(converter), '-nologo', '-dx10', '-f', spec['format'], '-m', '0', '-if', 'FANT', '-o', str(convert_dir)]
        if spec['color_space'] == 'srgb':
            args += ['-srgb']  # decode -> filter in linear light -> encode
        result = subprocess.run(args+[str(input_path)], capture_output=True, text=True,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=180)
        write(target.with_suffix('.texconv.log'), (result.stdout+result.stderr).encode('utf-8'))
        generated = [p for p in convert_dir.iterdir() if p.suffix.casefold() == '.dds']
        if result.returncode or len(generated) != 1:
            raise ValueError('DirectXTex conversion failed; see '+str(target.with_suffix('.texconv.log')))
        info = inspect_dds(generated[0])
        if (info['width'], info['height'], info['format']) != (source_info['width'], source_info['height'], spec['format']):
            raise ValueError('Conversion changed dimensions/format unexpectedly')
        write(target, generated[0].read_bytes())
    info['input_metadata_policy'] = 'declared_linear_ignore_png_color_metadata' if spec['color_space'] == 'linear' else 'srgb_decode_filter_encode'
    return info


def stage(recipe_path, *, workspace=WORKSPACE, game=GAME, reader=READER, converter=None):
    recipe_path, game, workspace = Path(recipe_path).resolve(), Path(game).resolve(), Path(workspace).resolve()
    recipe = _schema(json.loads(recipe_path.read_text(encoding='utf-8-sig')))
    name = recipe['id']; source = _resolve(recipe['material']['source'], recipe_path.parent)
    original = source.read_bytes()
    if sha(original) != recipe['material']['sha256']:
        raise ValueError('Original material changed; inspect and update the source hash intentionally')
    material = inspect_material(original, reader)
    if Path(recipe['material']['destination']).suffix[1:].upper() != material['signature']:
        raise ValueError('Material destination extension does not match its signature')
    if material['model_space_normals'] and any(t['slot'] == 'Normal' and t['usage'] != 'model_normal_rgb' for t in recipe['textures']):
        raise ValueError('This material uses model-space normals, which need RGB rather than tangent XY')
    dependencies = {str(recipe_path): digest(recipe_path), str(source): sha(original), str(Path(reader).resolve()): digest(reader)}
    for implementation in (Path(__file__).resolve(), ROOT/'material_files.py'):
        dependencies[str(implementation)] = digest(implementation)
    for path, expected in recipe.get('sources', {}).items():
        dependency = _resolve(path, recipe_path.parent)
        if digest(dependency) != expected:
            raise ValueError('Authoring source changed after export: '+str(dependency))
        dependencies[str(dependency)] = expected
    output = workspace/name/'builds'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8])
    output.mkdir(parents=True)
    write(output/'original.material', original)
    converter = Path(converter or game/'Tools/Elric/texconv.exe').resolve()
    replacements, reports, files = {}, [], {}
    registry_path = workspace/name/'installed.json'
    owned = json.loads(registry_path.read_text()).get('files', {}) if registry_path.exists() else {}
    for texture in recipe['textures']:
        if texture['slot'] not in material['textures'] or texture['slot'] == 'RootMaterialPath':
            raise ValueError('Texture slot is absent or inherited: '+texture['slot'])
        image = _resolve(texture['source'], recipe_path.parent)
        dependencies[str(image)] = digest(image)
        if texture.get('export_manifest'):
            manifest_path = _resolve(texture['export_manifest'], recipe_path.parent)
            exported = json.loads(manifest_path.read_text())
            entry = exported.get('files', {}).get(str(image))
            if exported.get('schema') != 1 or not entry or entry.get('sha256') != digest(image) or entry.get('color_space') != texture['color_space']:
                raise ValueError('Authoring export no longer matches the selected image/color space')
            dependencies[str(manifest_path)] = digest(manifest_path)
            for key in ('source', 'tool'):
                dependency = exported[key]
                if digest(dependency['path']) != dependency['sha256']:
                    raise ValueError('Authoring source/tool changed after export')
                dependencies[str(Path(dependency['path']).resolve())] = dependency['sha256']
            for dependency, expected in exported.get('dependencies', {}).items():
                if digest(dependency) != expected:
                    raise ValueError('An external authoring image changed after export')
                dependencies[str(Path(dependency).resolve())] = expected
        target = relative(texture['destination'], 'Textures', ('.dds',))
        staged = output/'Data'/target
        info = _convert(image, staged, texture, converter)
        if info['color_space'] != texture['color_space']:
            raise ValueError('DDS readback color-space mismatch')
        replacements[texture['slot']] = target
        reports.append(dict(texture, **{'validation': info}))
        files[target] = {'sha256': digest(staged)}
    target = relative(recipe['material']['destination'], 'Materials', ('.bgsm', '.bgem'))
    write(output/'Data'/target, patch_material(original, replacements, reader))
    files[target] = {'sha256': digest(output/'Data'/target)}
    for path, info in files.items():
        installed = game/'Data'/path
        before = digest(installed) if installed.is_file() else None
        allowed = {None, info['sha256'], owned.get(path.casefold())}
        if path == target:
            allowed.add(sha(original))  # explicit original material ownership
        if before not in allowed:
            raise ValueError('Refusing to replace an unowned or edited asset: '+path)
        info['before_sha256'] = before
    if any(Path(path).suffix.casefold() == '.png' for path in dependencies):
        dependencies[str(converter)] = digest(converter)
    plan = {'schema': 1, 'id': name, 'game': str(game), 'recipe': recipe, 'recipe_path': str(recipe_path), 'files': files,
            'material_sha256': sha(original), 'reader': str(Path(reader).resolve()),
            'dependencies': dependencies, 'textures': reports,
            'refresh': 'Close Fallout 4 and Creation Kit, publish, then restart fullscreen through F4SE. No native texture-cache hot reload is claimed.'}
    write(output/'plan.json', json.dumps(plan, indent=2).encode())
    return output/'plan.json'


def checked_plan(plan_path, *, workspace=WORKSPACE, game=GAME):
    path, workspace, game = Path(plan_path).resolve(), Path(workspace).resolve(), Path(game).resolve()
    if not path.is_relative_to(workspace) or path.name != 'plan.json':
        raise ValueError('Choose a staged material-roundtrip plan')
    plan = json.loads(path.read_text())
    recipe = _schema(plan['recipe']); name = recipe['id']
    if plan.get('schema') != 1 or plan.get('id') != name or Path(plan['game']).resolve() != game:
        raise ValueError('Material plan identity/installation mismatch')
    if path.parent.parent.parent != workspace/name:
        raise ValueError('Material plan is outside this project\'s build directory')
    for dependency, expected in plan['dependencies'].items():
        if digest(dependency) != expected:
            raise ValueError('A material authoring source/tool changed; stage again: '+dependency)
    if not plan.get('recipe_path'):
        raise ValueError('This material plan needs staging again to bind its source recipe')
    recipe_path = Path(plan['recipe_path']).resolve()
    if plan['dependencies'].get(str(recipe_path)) != digest(recipe_path):
        raise ValueError('The source material recipe is missing from the reviewed inputs')
    if _schema(json.loads(recipe_path.read_text(encoding='utf-8-sig'))) != recipe:
        raise ValueError('Embedded material recipe differs from its reviewed source; stage again')
    original = (path.parent/'original.material').read_bytes()
    if sha(original) != plan['material_sha256'] or sha(original) != recipe['material']['sha256']:
        raise ValueError('Original material snapshot changed')
    source = _resolve(recipe['material']['source'], recipe_path.parent)
    if plan['dependencies'].get(str(source)) != sha(original) or source.read_bytes() != original:
        raise ValueError('Original material snapshot differs from its actual source')
    for implementation in (READER.resolve(), Path(__file__).resolve(), ROOT/'material_files.py'):
        if plan['dependencies'].get(str(implementation)) != digest(implementation):
            raise ValueError('Required material reader/implementation provenance is missing; stage again')
    material_target = relative(recipe['material']['destination'], 'Materials', ('.bgsm', '.bgem'))
    if Path(plan['reader']).resolve() != READER.resolve():
        raise ValueError('Material plan must use the installed trusted reader')
    texture_specs = {relative(t['destination'], 'Textures', ('.dds',)): t for t in recipe['textures']}
    expected_files = {material_target, *(relative(t['destination'], 'Textures', ('.dds',)) for t in recipe['textures'])}
    if set(plan['files']) != expected_files:
        raise ValueError('Unexpected/incomplete material publication set')
    # Recompute the only permitted material mutation; do not trust plan hashes alone.
    patched = patch_material(original, {t['slot']: t['destination'] for t in recipe['textures']}, plan['reader'])
    changes = {}
    registry = workspace/name/'installed.json'
    owned = json.loads(registry.read_text()).get('files', {}) if registry.is_file() else {}
    for relative_path, info in plan['files'].items():
        staged = (path.parent/'Data'/relative_path).resolve()
        target = (game/'Data'/relative_path).resolve()
        if not staged.is_relative_to(path.parent/'Data') or not target.is_relative_to(game/'Data'):
            raise ValueError('Material publication path escaped Data')
        raw = staged.read_bytes()
        before = digest(target) if target.exists() else None
        if sha(raw) != info['sha256'] or before != info['before_sha256']:
            raise ValueError('Staged or installed material asset changed; stage again')
        allowed = {None, info['sha256'], owned.get(relative_path.casefold())}
        if relative_path == material_target:
            allowed.add(sha(original))
        if before not in allowed:
            raise ValueError('Refusing an unowned/edited asset even if plan metadata was changed')
        if relative_path == material_target:
            if raw != patched:
                raise ValueError('Material contains changes beyond the selected texture paths')
        else:
            metadata = inspect_dds(staged)
            spec = texture_specs[relative_path]
            if metadata['format'] != spec['format'] or metadata['color_space'] != spec['color_space']:
                raise ValueError('Staged DDS format/color space no longer matches the recipe')
        changes[target] = raw
    return plan, changes


def publish(plan_path, *, workspace=WORKSPACE, game=GAME):
    from .session import require_closed
    require_closed()
    plan, changes = checked_plan(plan_path, workspace=workspace, game=game)
    registry = Path(workspace)/plan['id']/'installed.json'
    owned = {name.casefold(): item['sha256'] for name, item in plan['files'].items()}
    changes[registry] = json.dumps({'plan': str(Path(plan_path).resolve()), 'files': owned}, indent=2).encode()
    # Check the process gate once more immediately before the existing transaction owner.
    require_closed()
    result = transact(changes, history=Path(workspace)/plan['id']/'install-history', label='Material roundtrip '+plan['id'])
    return {'receipt': result['receipt'], 'files': len(plan['files']), 'refresh': plan['refresh'],
            'native_hot_reload': False, 'visuals_verified': False}
