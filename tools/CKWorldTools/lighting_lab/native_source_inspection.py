"""Read-only PyNifly29 inspection, run as its own process; no Blender/editor launch."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path, PureWindowsPath
import sys

REFERENCE = Path(__file__).resolve().parents[2] / 'BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'
HAVOK_VALIDATOR = (Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/'
                   'addons/io_scene_nifly/pyn/bhk_autounpack.py')


def relative_asset(data, name, kind):
    value = PureWindowsPath(name)
    if value.is_absolute() or value.drive or '..' in value.parts:
        raise ValueError('Material asset path escapes Data')
    parts = value.parts
    if not parts or parts[0].casefold() != kind.casefold():
        parts = (kind,) + parts
    result = data.joinpath(*parts).resolve()
    if not result.is_relative_to(data):
        raise ValueError('Material asset resolves outside Data')
    return result


def material_finish_contract(payload):
    """Use the serializer owner's pure decoder guard; do not duplicate it."""
    key = '_ckw_owned_bhk_unpack'
    if key not in sys.modules:
        spec = importlib.util.spec_from_file_location(key, HAVOK_VALIDATOR)
        module = importlib.util.module_from_spec(spec)
        sys.modules[key] = module
        spec.loader.exec_module(module)
    owner = sys.modules[key]
    return {'material_finish': owner.material_finish_contract(payload),
            'compressed_mesh': owner.compressed_mesh_contract(payload)}


def tool_files():
    files = {Path(__file__).resolve(), Path(__file__).with_name('native_shared_geometry.py').resolve(),
             HAVOK_VALIDATOR.resolve(), Path(sys.executable).resolve()}
    for module in tuple(sys.modules.values()):
        name = getattr(module, '__file__', None)
        if name:
            path = Path(name).resolve()
            if path.is_relative_to(REFERENCE):
                files.add(path)
    from pyn.niflydll import nifly_path
    files.add(Path(nifly_path).resolve())
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(files)}


def inspect(data, paths):
    data = Path(data).resolve()
    sys.path.insert(0, str(REFERENCE))
    from pyn.pynifly import NifFile
    from pyn.bgsmaterial import MaterialFile
    # -I scripts import only this trusted sibling module, never project Python.
    spec = importlib.util.spec_from_file_location('_ckw_source_nif_blocks',
        Path(__file__).with_name('native_shared_geometry.py'))
    layout = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = layout
    spec.loader.exec_module(layout)
    report, dependencies, unresolved = [], {}, []

    def dependency(path, kind, owner):
        relative = path.relative_to(data).as_posix()
        if not path.is_file():
            unresolved.append({'path': relative, 'kind': kind, 'referenced_by': owner})
            return False
        dependencies[relative] = {'path': relative, 'kind': kind,
                                  'size': path.stat().st_size,
                                  'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        return True

    material_info = {}

    def material_dependency(name, owner, active=()):
        path = relative_asset(data, name, 'Materials')
        key = path.relative_to(data).as_posix()
        if key.casefold() in active or len(active) >= 32:
            raise ValueError('Material root inheritance is cyclic or exceeds 32 levels')
        if key in material_info:
            return material_info[key]
        info = {'path': key, 'loose_present': dependency(path, 'material', owner), 'textures': {}}
        if not info['loose_present']:
            return info
        material = MaterialFile.Open(str(path))
        if material is None:
            raise ValueError('Native NIF links an unsupported material signature')
        info['version'] = material.version
        material_info[key] = info
        for slot, texture in material.textures.items():
            if texture:
                if slot == 'RootMaterialPath':
                    info['root_material'] = material_dependency(texture, key, active + (key.casefold(),))
                else:
                    texture_path = relative_asset(data, texture, 'Textures')
                    info['textures'][slot] = {'name': texture,
                        'loose_present': dependency(texture_path, 'texture', key + ':' + slot)}
        return info

    for name in paths:
        path = Path(name).resolve()
        if not path.is_relative_to(data) or path.suffix.lower() != '.nif':
            raise ValueError('Inspect only declared NIF products beneath owned Data')
        dependency(path, 'mesh', 'requested NIF')
        info = {'path': path.relative_to(data).as_posix(), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        import struct
        blocks, _ = layout.nif_blocks(path.read_bytes())
        info['physics_systems'] = []
        for block_type, block_body in blocks:
            if block_type == 'bhkPhysicsSystem':
                if len(block_body) < 4 or struct.unpack_from('<I', block_body)[0] != len(block_body) - 4:
                    raise ValueError('NIF collision ByteArray length mismatch')
                info['physics_systems'].append(material_finish_contract(block_body[4:]))
        with NifFile(str(path), materialsRoot=str(data)) as nif:
            collision = nif.rootNode.collision_object
            info.update(game=nif.game, root_class=nif.rootNode.blockname,
                        root_name=nif.rootNode.name, root_collision=collision is not None,
                        shapes=[])
            for shape in nif.shapes:
                props = shape.properties
                shader = shape.shader
                item = {'class': shape.blockname, 'name': shape.name,
                        'vertex_count': props.vertexCount, 'triangle_count': props.triangleCount,
                        'shader_class': shader.blockname, 'material': shader.name}
                # Clean precombines can store geometry externally. Zero embedded
                # vertices is recorded, never treated as corrupt on its own.
                item['shared_geometry_resolution_required'] = props.vertexCount == 0
                material_name = shader.name
                if material_name.lower().endswith(('.bgsm', '.bgem')):
                    item['material_dependency'] = material_dependency(material_name, info['path'])
                else:
                    shader._checked_for_materials = True
                    shader._materials = None
                    item['embedded_textures'] = {}
                    for slot, texture in shape.textures.items():
                        if texture:
                            texture_path = relative_asset(data, texture, 'Textures')
                            item['embedded_textures'][slot] = {'name': texture,
                                'loose_present': dependency(texture_path, 'texture', info['path'] + ':' + slot)}
                info['shapes'].append(item)
        report.append(info)
    return {'schema': 1, 'reader': str(REFERENCE), 'files': report,
            'tool_files': tool_files(),
            'asset_dependencies': list(dependencies.values()), 'unresolved_dependencies': unresolved,
            'closure_complete': not unresolved,
            'archive_materials_resolved': False, 'shared_geometry_decoded': False,
            'native_execution': False, 'installed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', required=True)
    parser.add_argument('nifs', nargs='+')
    args = parser.parse_args()
    print(json.dumps(inspect(args.data, args.nifs), indent=2))
