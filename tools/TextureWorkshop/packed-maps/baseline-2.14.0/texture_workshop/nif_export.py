"""Static Fallout 4 render meshes, using the installed PyNifly writer.

The baked mesh is read only. UV and hard-normal seams become separate NIF
vertices; oversized meshes become several shapes sharing the same BGSM.
"""
import importlib
import math
import sys
import struct
from pathlib import Path, PurePosixPath

import bpy
import numpy as np
from . import nif_collision


def _library():
    # Background workers do not necessarily add the user add-ons path.
    addons = str(Path(__file__).resolve().parent.parent)
    if addons not in sys.path:
        sys.path.append(addons)
    try:
        return importlib.import_module('io_scene_nifly.pyn.pynifly')
    except (ImportError, OSError) as error:
        raise RuntimeError('Automatic NIF export needs the installed PyNifly add-on '
                           'and its NiflyDLL.dll. Install/repair PyNifly, then retry.') from error


def preflight():
    """Fail before expensive baking if the native Fallout writer is unavailable."""
    lib = _library()
    for name in ('NifFile', 'BSTriShapeBuf', 'ShaderFlags1FO4', 'ShaderFlags2FO4'):
        if not hasattr(lib, name):
            raise RuntimeError('Installed PyNifly is incompatible: missing '+name)
    nif_collision.preflight(lib)
    return {'writer': 'PyNifly', 'module': str(Path(lib.__file__).resolve())}


def _relative(path, suffix):
    text = str(path).replace('\\', '/')
    parts = PurePosixPath(text).parts
    if (not text or text.startswith('/') or ':' in text or not text.isascii()
            or any(p in {'.', '..'} for p in parts)
            or parts[0].lower() in {'data', 'materials', 'textures'}
            or not text.lower().endswith(suffix)):
        raise ValueError('Use an ASCII relative '+suffix+' asset path: '+text)
    return text.replace('/', '\\')


def _chunks(obj,unit_scale=1.0):
    mesh = obj.data
    uv = mesh.uv_layers.active
    if not uv or not mesh.polygons:
        raise ValueError('NIF export requires a mesh with faces and the baked UV map.')
    matrix = obj.matrix_world.copy()
    determinant = matrix.to_3x3().determinant()
    if not all(math.isfinite(v) for row in matrix for v in row) or abs(determinant) < 1e-12:
        raise ValueError('NIF export requires a finite, non-zero object transform.')
    normal_matrix = matrix.to_3x3().inverted().transposed()
    mesh.calc_loop_triangles()
    corners = mesh.corner_normals
    vertices, normals, uvs, triangles, indices = [], [], [], [], {}
    for triangle in mesh.loop_triangles:
        records = []
        loops = list(triangle.loops)
        if determinant < 0:
            loops.reverse()
        for loop_index in loops:
            vertex_index = mesh.loops[loop_index].vertex_index
            position = tuple((matrix @ mesh.vertices[vertex_index].co)*unit_scale)
            normal = tuple((normal_matrix @ corners[loop_index].vector).normalized())
            coord = tuple(uv.data[loop_index].uv)
            if not all(math.isfinite(v) for v in (*position, *normal, *coord)):
                raise ValueError('NIF export found non-finite geometry, normals or UVs.')
            if sum(v*v for v in normal) < .99:
                raise ValueError('NIF export found a zero-length corner normal.')
            if any(abs(v) > 65504 for v in coord):
                raise ValueError('UV coordinates exceed the NIF half-float range.')
            key = (vertex_index, coord, normal)
            records.append((key, position, normal, (coord[0], 1-coord[1])))
        needed = len({r[0] for r in records if r[0] not in indices})
        if len(vertices)+needed > 65535:
            yield vertices, triangles, uvs, normals
            vertices, normals, uvs, triangles, indices = [], [], [], [], {}
        tri = []
        for key, position, normal, coord in records:
            if key not in indices:
                indices[key] = len(vertices)
                vertices.append(position); normals.append(normal); uvs.append(coord)
            tri.append(indices[key])
        triangles.append(tuple(tri))
    if triangles:
        yield vertices, triangles, uvs, normals


def _shader(shape, material, textures, settings, emission):
    lib = _library()
    shader = shape.shader
    shader._checked_for_materials = True
    shader._materials = None
    shader.name = material
    props = shader.properties
    f1, f2 = lib.ShaderFlags1FO4, lib.ShaderFlags2FO4
    props.Shader_Flags_1 = int(f1.SPECULAR | f1.CAST_SHADOWS | f1.ZBUFFER_TEST)
    props.Shader_Flags_2 = int(f2.ZBUFFER_WRITE)
    props.Shader_Type = 0
    props.UV_Offset_U = props.UV_Offset_V = 0
    props.UV_Scale_U = props.UV_Scale_V = 1
    props.Alpha = 1
    props.Spec_Color[:] = (1, 1, 1)
    props.Spec_Str = getattr(settings, 'specular_multiplier', 1)
    props.Glossiness = getattr(settings, 'smoothness_multiplier', 1)
    if getattr(settings, 'two_sided', False):
        props.Shader_Flags_2 |= int(f2.DOUBLE_SIDED)
    if textures.get('glow') and emission > 0:
        props.Shader_Type = 2
        props.Shader_Flags_1 |= int(f1.OWN_EMIT)
        props.Shader_Flags_2 |= int(f2.GLOW_MAP)
        props.Emissive_Color[:] = (1, 1, 1, 1)
        props.Emissive_Mult = emission
    if textures.get('environment'):
        props.Shader_Flags_1 |= int(f1.ENVIRONMENT_MAPPING)
        if not textures.get('glow'):
            props.Shader_Type = 1
        props.Env_Map_Scale = 1
    if getattr(settings, 'skin', False):
        props.Shader_Type = 5
        props.Shader_Flags_1 |= int(f1.SKIN_TINT)
    if textures.get('palette'):
        props.Shader_Flags_1 |= int(f1.GREYSCALETOPALETTE_COLOR)
    mode = getattr(settings, 'alpha_mode', 'OPAQUE')
    if mode not in {'OPAQUE', 'CLIP', 'BLEND'}:
        raise ValueError('Unknown NIF alpha mode: '+str(mode))
    if mode == 'CLIP':
        props.Shader_Flags_2 |= int(f2.ALPHA_TEST)
    shape.save_shader_attributes()
    slots = {'diffuse':'Diffuse', 'normal':'Normal', 'smoothspec':'Specular',
             'glow':'Glow', 'environment':'EnvMap', 'palette':'HeightMap', 'wrinkles':'Wrinkles'}
    for role, path in textures.items():
        if role not in slots:
            raise ValueError('Unsupported NIF texture role: '+role)
        shape.set_texture(slots[role], path)
    if mode != 'OPAQUE':
        shape.has_alpha_property = True
        alpha = shape.alpha_property.properties
        alpha.alpha_blend = mode == 'BLEND'
        alpha.alpha_test = mode == 'CLIP'
        alpha.source_blend_mode = 6
        alpha.dst_blend_mode = 7
        alpha.threshold = int(getattr(settings, 'alpha_threshold', 128))
        shape.save_alpha_property()


def export(context, obj, filepath, material_path, texture_paths, settings):
    """Write and read back the already-evaluated, one-material bake result.

All transforms and the scene's metric scale are baked into Fallout game units.
Static triangle collision follows the export mesh; no armature or animation is created.
"""
    dependency = preflight()
    lib = _library()
    _,_,game_units_per_metre=nif_collision.preflight(lib)
    unit_scale=context.scene.unit_settings.scale_length*game_units_per_metre
    if not math.isfinite(unit_scale) or unit_scale<=0:
        raise ValueError('Scene unit scale must be finite and positive.')
    if obj.type != 'MESH' or any(m.show_viewport for m in obj.modifiers):
        raise ValueError('NIF export expects the evaluated baked mesh without modifiers.')
    if len(obj.data.materials) != 1 or any(p.material_index != 0 for p in obj.data.polygons):
        raise ValueError('NIF export expects the single baked material on every face.')
    material = 'materials\\'+_relative(material_path, '.bgsm')
    textures = {k:'textures\\'+_relative(v, '.dds') for k,v in texture_paths.items()}
    if not all(textures.get(k) for k in ('diffuse', 'normal', 'smoothspec')):
        raise ValueError('NIF export requires diffuse, normal and smoothspec DDS maps.')
    target = Path(filepath)
    if target.suffix.lower() != '.nif':
        raise ValueError('NIF export destination must end in .nif.')
    emission = getattr(settings, 'emittance', 1)
    mat = obj.data.materials[0]
    if mat and mat.use_nodes:
        shader = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if shader and 'Emission Strength' in shader.inputs:
            emission = shader.inputs['Emission Strength'].default_value
    nif = lib.NifFile()
    nif.initialize('FO4', str(target), 'BSFadeNode', target.stem)
    expected = []
    for number, data in enumerate(_chunks(obj,unit_scale), 1):
        vertices, triangles, uvs, normals = data
        props = lib.BSTriShapeBuf()
        props.hasFullPrecision = 1
        props.hasVertices = props.hasNormals = props.hasUV = 1
        points = np.asarray(vertices)
        center = (points.min(axis=0)+points.max(axis=0))*.5
        props.boundingSphereCenter[:] = center
        props.boundingSphereRadius = float(np.linalg.norm(points-center, axis=1).max())
        shape = nif.createShapeFromData(target.stem+'_'+str(number), vertices, triangles, uvs, normals, props=props)
        _shader(shape, material, textures, settings, emission)
        expected.append(data)
    if not expected:
        raise ValueError('The baked mesh has no triangles to export.')
    collision_source=nif_collision.add(nif,expected,lib)
    target.parent.mkdir(parents=True, exist_ok=True)
    nif.save()
    check = lib.NifFile(str(target))
    # The native save recomputes spheres and can under-bound disconnected
    # geometry. Repair only the serialized sphere, then independently reread.
    payload = bytearray(target.read_bytes())
    repaired = False
    for shape, (vertices, _, _, _) in zip(check.shapes, expected):
        bounds = shape.properties
        points = np.asarray(vertices)
        if np.linalg.norm(points-np.asarray(bounds.boundingSphereCenter),axis=1).max() <= bounds.boundingSphereRadius:
            continue
        old = struct.pack('<4f', *bounds.boundingSphereCenter, bounds.boundingSphereRadius)
        if payload.count(old) != 1:
            raise RuntimeError('Cannot unambiguously repair serialized NIF bounds.')
        center = ((points.min(axis=0)+points.max(axis=0))*.5).astype(np.float32)
        radius = np.float32(np.linalg.norm(points-center,axis=1).max())
        radius = np.nextafter(radius,np.float32(np.inf))
        offset = payload.index(old)
        payload[offset:offset+16] = struct.pack('<4f', *center, radius)
        repaired = True
    if repaired:
        target.write_bytes(payload)
        check = lib.NifFile(str(target))
    if check.game != 'FO4' or check.rootNode.blockname != 'BSFadeNode' or len(check.shapes) != len(expected):
        raise RuntimeError('NIF read-back failed: wrong game, root or shape count.')
    collision_report=nif_collision.verify(check,collision_source,lib)
    errors = {'position': 0., 'uv': 0., 'normal': 0.}
    for shape, (vertices, triangles, uvs, normals) in zip(check.shapes, expected):
        # Read raw block values, not replacements from a possibly older BGSM on disk.
        shape.shader._checked_for_materials = True
        shape.shader._materials = None
        if shape.blockname != 'BSTriShape' or shape.shader.name != material:
            raise RuntimeError('NIF read-back failed: wrong geometry or BGSM reference.')
        if not shape.properties.vertexDesc & int(lib.VertexFlags.TANGENT):
            raise RuntimeError('NIF read-back lacks tangent data for its normal map.')
        distances = np.linalg.norm(np.asarray(vertices)-np.asarray(shape.properties.boundingSphereCenter), axis=1)
        if float(distances.max()) > shape.properties.boundingSphereRadius*(1+1e-6)+1e-5:
            raise RuntimeError('NIF read-back has invalid culling bounds.')
        if list(map(tuple, shape.tris)) != triangles:
            raise RuntimeError('NIF read-back changed triangle connectivity.')
        for label, actual, wanted, tolerance in (
                ('position', shape.verts, vertices, 1e-5),
                ('uv', shape.uvs, uvs, .001),
                ('normal', shape.normals, normals, .016)):
            a, b = np.asarray(actual), np.asarray(wanted)
            if a.shape != b.shape or not np.isfinite(a).all():
                raise RuntimeError('NIF read-back has invalid '+label+' data.')
            error = float(np.max(np.abs(a-b)))
            errors[label] = max(errors[label], error)
            # Positions are float32, UVs half floats, normals packed signed bytes.
            if not np.allclose(a, b, rtol=1e-6 if label=='position' else .001, atol=tolerance):
                raise RuntimeError('NIF read-back differs from the baked '+label+' data.')
        for role, slot in {'diffuse':1, 'normal':2, 'smoothspec':8, 'glow':3,
                           'environment':5, 'palette':4, 'wrinkles':9}.items():
            if role in textures and shape.shader._readtexture(check._handle, shape._handle, slot) != textures[role]:
                raise RuntimeError('NIF read-back changed the '+role+' texture reference.')
        alpha = shape.alpha_property
        mode = getattr(settings, 'alpha_mode', 'OPAQUE')
        if (mode == 'OPAQUE') != (alpha is None):
            raise RuntimeError('NIF read-back changed alpha mode.')
        if alpha and (alpha.properties.alpha_test != (mode=='CLIP') or
                      alpha.properties.alpha_blend != (mode=='BLEND') or
                      alpha.properties.threshold != getattr(settings, 'alpha_threshold', 128) or
                      alpha.properties.source_blend_mode != 6 or alpha.properties.dst_blend_mode != 7):
            raise RuntimeError('NIF read-back changed alpha settings.')
    return {**dependency, 'file': target.name, 'game': 'FO4', 'root': 'BSFadeNode',
            'shapes': len(expected), 'vertices': sum(len(d[0]) for d in expected),
            'triangles': sum(len(d[1]) for d in expected), 'material': material, 'textures': textures,
            'coordinate_policy': 'World transform and scene metres converted to Fallout game units',
            'game_units_per_blender_unit': unit_scale,
            'max_readback_error': errors, 'verified': True, 'collision': collision_report,
            'scope': 'Static render geometry and matching static triangle collision; no rig or animation'}
