"""Reversible mesh-paint prototype. No hooks or changes to Creation Kit."""
bl_info = {'name': 'CK Mesh Paint Demo', 'author': 'Local tools', 'version': (0, 2, 0),
           'blender': (4, 1, 0), 'location': '3D View > Sidebar > CK Mesh Paint',
           'category': 'Paint', 'description': 'Expandable surface layers with baked Fallout 4 export'}

import array
import json
import math
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty,
                       FloatVectorProperty, IntProperty, PointerProperty, StringProperty)
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
from bpy_extras import view3d_utils
from . import library

ATTR = 'CKMP_'
ACTIVE_BRUSH = None
ROOT = Path(__file__).resolve().parents[1]
WORLD_TOOLS = ROOT.parent
GAME = WORLD_TOOLS.parents[1]
PRESETS = [
    ('Grass', (.12, .24, .035), .92, 'GRASS'),
    ('Dry grass', (.34, .28, .10), .95, 'GRASS'),
    ('Dark grass', (.045, .12, .018), .94, 'GRASS'),
    ('Dirt', (.22, .095, .035), .90, 'DIRT'),
    ('Dry soil', (.39, .24, .12), .97, 'DIRT'),
    ('Mud', (.075, .033, .015), .48, 'DIRT'),
    ('Rock', (.28, .29, .27), .82, 'ROCK'),
    ('Dark rock', (.075, .085, .095), .76, 'ROCK'),
    ('Sandstone', (.48, .34, .18), .91, 'ROCK'),
    ('Gravel', (.24, .21, .18), .96, 'ROCK'),
    ('Moss', (.105, .21, .022), .98, 'MOSS'),
    ('Dark moss', (.032, .09, .012), .97, 'MOSS'),
    ('Lichen', (.37, .39, .17), .96, 'MOSS'),
    ('Sand', (.57, .43, .22), .99, 'DIRT'),
    ('Clay', (.36, .12, .055), .88, 'DIRT'),
]


def settings(obj):
    return obj.ckmp


def mask_arrays(obj):
    count = len(obj.data.vertices)
    result = []
    for i in range(len(obj.ckmp.layers)):
        values = array.array('f', [0]) * count
        obj.data.attributes[ATTR + str(i)].data.foreach_get('value', values)
        result.append(values)
    return result


def set_arrays(obj, values):
    for i, channel in enumerate(values):
        obj.data.attributes[ATTR + str(i)].data.foreach_set('value', channel)
    obj.data.update()


def paint_values(values, index, amount, layer):
    """Normalized replacement, so interpolation never brightens the result."""
    amount = max(0, min(1, amount))
    for channel in values:
        channel[index] *= 1 - amount
    values[layer][index] += amount


def build_material(obj):
    from .materials import build_materials
    return build_materials(obj)


def require_idle():
    if ACTIVE_BRUSH is not None:
        raise ValueError('Finish painting with Esc before changing layers or exporting')


def add_layer(obj):
    require_idle()
    cfg = obj.ckmp
    index = len(cfg.layers)
    previous = cfg.layer
    attr = obj.data.attributes.new(ATTR + str(index), 'FLOAT', 'POINT')
    try:
        layer = cfg.layers.add()
        layer.name = 'Material ' + str(index + 1)
        layer.color = (1, 1, 1, 1)
        cfg.layer = index
        build_material(obj)
    except Exception:
        cfg.layers.remove(index)
        cfg.layer = previous
        obj.data.attributes.remove(attr)
        raise
    return layer


def remove_layer(obj, index):
    require_idle()
    cfg = obj.ckmp
    if not 0 < index < len(cfg.layers):
        raise ValueError('The base layer cannot be removed')
    values = mask_arrays(obj)
    before = [channel[:] for channel in values]
    previous = cfg.layer
    entry = cfg.layers[index]
    saved = {prop.identifier: tuple(getattr(entry, prop.identifier)) if getattr(prop, 'is_array', False) else getattr(entry, prop.identifier)
             for prop in entry.bl_rna.properties if not prop.is_readonly}
    for vertex, value in enumerate(values[index]):
        values[0][vertex] += value
    values.pop(index)
    cfg.layers.remove(index)
    obj.data.attributes.remove(obj.data.attributes[ATTR + str(len(cfg.layers))])
    set_arrays(obj, values)
    cfg.layer = min(index, len(cfg.layers) - 1)
    try:
        build_material(obj)
    except Exception:
        entry = cfg.layers.add()
        for name, value in saved.items():
            setattr(entry, name, value)
        cfg.layers.move(len(cfg.layers) - 1, index)
        obj.data.attributes.new(ATTR + str(len(cfg.layers) - 1), 'FLOAT', 'POINT')
        set_arrays(obj, before)
        cfg.layer = previous
        raise


def prepare(source, context, preserve_base=True):
    require_idle()
    if not source or source.type != 'MESH' or source.mode != 'OBJECT':
        raise ValueError('Select a mesh in Object Mode')
    if source.ckmp.ready:
        return source
    if source.modifiers or source.find_armature() or source.data.shape_keys or source.rigid_body:
        raise ValueError('Paint static meshes without shape keys or physics. Apply modifiers to a separate copy first.')
    if not source.data.polygons or abs(source.matrix_world.determinant()) < 1e-9:
        raise ValueError('Mesh needs faces and a nonzero object scale')
    if any(attr.name.startswith(ATTR) for attr in source.data.attributes):
        raise ValueError('Source already has reserved CKMP_ attributes')
    from .materials import source_shader
    if preserve_base:
        for material in source.data.materials:
            source_shader(material)
    clone = source.copy()
    clone.data = source.data.copy()
    clone.name = source.name + '_Paint'
    context.collection.objects.link(clone)
    cfg = clone.ckmp
    cfg.ready = True
    cfg.original = source
    cfg.original_hidden = source.hide_get()
    cfg.original_render_hidden = source.hide_render
    cfg.layers.clear()
    cfg.base_materials.clear()
    cfg.source_uv = source.data.uv_layers.active.name if source.data.uv_layers.active else ''
    if preserve_base:
        for material in list(source.data.materials) or [None]:
            entry = cfg.base_materials.add()
            entry.material = material.copy() if material else None
        base = cfg.layers.add()
        base.name = 'Original surface'
        cfg.layer = 1
    for name, color, roughness, kind in PRESETS:
        layer = cfg.layers.add()
        layer.name = name
        layer.color = (*color, 1)
        layer.roughness = roughness
        layer.kind = kind
    for i in range(len(cfg.layers)):
        if ATTR + str(i) in clone.data.attributes:
            clone.data.attributes.remove(clone.data.attributes[ATTR + str(i)])
        attr = clone.data.attributes.new(ATTR + str(i), 'FLOAT', 'POINT')
        attr.data.foreach_set('value', [1. if i == 0 else 0.] * len(clone.data.vertices))
    # Prepare the appearance before changing source visibility or selection.
    try:
        build_material(clone)
    except Exception:
        mesh = clone.data
        bases = [entry.material for entry in cfg.base_materials]
        bpy.data.objects.remove(clone, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
        for material in bases:
            if material and material.users == 0:
                bpy.data.materials.remove(material)
        raise
    clone.hide_render = False
    clone.hide_set(False)
    source.hide_set(True)
    source.hide_render = True
    source.select_set(False)
    clone.select_set(True)
    context.view_layer.objects.active = clone
    return clone


class SurfaceBrush:
    def __init__(self, obj):
        self.obj = obj
        self.points = [obj.matrix_world @ v.co for v in obj.data.vertices]
        polygons = [tuple(p.vertices) for p in obj.data.polygons]
        self.bvh = BVHTree.FromPolygons(self.points, polygons)
        self.tree = KDTree(len(self.points))
        for i, point in enumerate(self.points):
            self.tree.insert(point, i)
        self.tree.balance()
        matrix = obj.matrix_world.to_3x3().inverted().transposed()
        self.normals = [(matrix @ v.normal).normalized() for v in obj.data.vertices]
        self.values = mask_arrays(obj)
        self.neighbors = [set() for _ in self.points]
        for edge in obj.data.edges:
            a, b = edge.vertices
            self.neighbors[a].add(b); self.neighbors[b].add(a)

    def dab(self, center, radius, strength, layer, origin=None, mode='PAINT'):
        if not math.isfinite(radius) or radius <= 0 or not math.isfinite(strength):
            raise ValueError('Brush radius and strength must be finite; radius must be positive')
        if not 0 <= layer < len(self.values) or mode not in {'PAINT', 'ERASE', 'SMOOTH'}:
            raise ValueError('Invalid brush layer or mode')
        changed = []
        before = [channel[:] for channel in self.values] if mode == 'SMOOTH' else None
        hardness = self.obj.ckmp.hardness
        for point, index, distance in self.tree.find_range(center, radius):
            if origin is not None:
                delta = point - origin
                length = delta.length
                if length < 1e-6:
                    continue
                direction = delta / length
                if self.normals[index].dot(direction) >= -.025:
                    continue
                obstruction = self.bvh.ray_cast(origin, direction, max(0, length - .001))[0]
                if obstruction is not None:
                    continue
            falloff = min(1, max(0, (1 - distance / radius) / max(1e-6, 1 - hardness)))
            alpha = min(1, max(0, strength)) * falloff * falloff * (3 - 2 * falloff)
            if mode == 'SMOOTH' and self.neighbors[index]:
                for channel, old in zip(self.values, before):
                    average = sum(old[n] for n in self.neighbors[index]) / len(self.neighbors[index])
                    channel[index] = old[index] * (1 - alpha) + average * alpha
            elif mode == 'ERASE' and layer != 0:
                removed = self.values[layer][index] * alpha
                self.values[layer][index] -= removed
                self.values[0][index] += removed
            elif mode == 'PAINT':
                paint_values(self.values, index, alpha, layer)
            changed.append(index)
        return changed

    def flush(self):
        set_arrays(self.obj, self.values)


def export_baked(obj, output_parent, name, resolution=1024, units=70):
    """Stage a new immutable build; never write game Data or the original mesh."""
    require_idle()
    if not obj.ckmp.ready or obj.modifiers:
        raise ValueError('Prepare a static painted copy with no modifiers first')
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,39}', name):
        raise ValueError('Asset name must be 1–40 letters, digits or underscores, starting with a letter')
    if not math.isfinite(units) or units <= 0:
        raise ValueError('Export scale must be finite and positive')
    if resolution not in (256, 512, 1024, 2048):
        raise ValueError('Choose 256, 512, 1024 or 2048 pixels')
    if Path(output_parent).resolve().is_relative_to((GAME / 'Data').resolve()):
        raise ValueError('Build outside game Data; use Publish after baking')
    sys.path.insert(0, str(WORLD_TOOLS.parent / 'BlenderAutoCollision'))
    sys.path.insert(0, str(ROOT))
    import addon_utils
    import importlib
    import fo4_auto_collision
    from fo4_files import write_bgsm, digest
    if not hasattr(bpy.types.Object, 'f4ac'):
        fo4_auto_collision.register()
    # The configured reader is an archival reference, not the current exporter.
    # Reuse the installed writer and its matching Havok validation routines.
    io_scene_nifly = fo4_auto_collision.exporter_module()
    if io_scene_nifly is None:
        addon_utils.enable('io_scene_nifly', default_set=False, persistent=False)
        io_scene_nifly = fo4_auto_collision.exporter_module()
    if io_scene_nifly is None:
        raise ValueError('Enable the installed PyNifly with Fallout 4 physics support')
    unpack = importlib.import_module(io_scene_nifly.__name__ + '.pyn.bhk_autounpack')
    if not all(callable(getattr(unpack, name, None)) for name in ('material_finish_contract', 'compressed_mesh_contract')):
        raise ValueError('PyNifly lacks the collision validation required by Auto Collision; use the installed compatible writer')
    nif_root = Path(io_scene_nifly.__file__).resolve().parent.parent
    run = Path(output_parent).resolve() / (time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])
    run.mkdir(parents=True, exist_ok=False)
    source_file = run / 'PaintSource.blend'
    build_material(obj)
    bpy.ops.wm.save_as_mainfile(filepath=str(source_file), copy=True)
    context = bpy.context
    selected = list(context.selected_objects)
    active = context.view_layer.objects.active
    engine = context.scene.render.engine
    old_samples = context.scene.cycles.samples
    old_device = context.scene.cycles.device
    original_hidden = obj.hide_get()
    temp = obj.copy()
    temp.data = obj.data.copy()
    temp.name = name + '_Baked'
    context.scene.collection.objects.link(temp)
    temp.ckmp.ready = False
    # A source may already own collision. The export copy must own a fresh link.
    if 'pynCollisionTarget' in temp:
        del temp['pynCollisionTarget']
    materials = [material.copy() for material in obj.data.materials]
    indices = [polygon.material_index for polygon in temp.data.polygons]
    temp.data.materials.clear()
    for material in materials:
        temp.data.materials.append(material)
    for polygon, index in zip(temp.data.polygons, indices):
        polygon.material_index = index
    material = materials[0]
    images = []
    try:
        for item in context.selected_objects:
            item.select_set(False)
        temp.hide_set(False)
        temp.select_set(True)
        context.view_layer.objects.active = temp
        # A dedicated non-overlapping bake UV prevents shared UVs painting every
        # rock at once. It lives on the export copy; source UVs are retained.
        bake_uv = temp.data.uv_layers.new(name='CKMP_BakeUV')
        bake_uv_name = bake_uv.name
        temp.data.uv_layers.active = bake_uv
        bake_uv.active_render = True
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(angle_limit=1.15192, island_margin=.025)
        bpy.ops.object.mode_set(mode='OBJECT')
        context.scene.render.engine = 'CYCLES'
        context.scene.cycles.samples = 1
        context.scene.cycles.device = 'CPU'
        bake_nodes = []
        for mat in materials:
            nodes, links = mat.node_tree.nodes, mat.node_tree.links
            target = nodes.new('ShaderNodeTexImage')
            nodes.active = target
            emitter = nodes.new('ShaderNodeEmission')
            bake_nodes.append((nodes, links, target, emitter, nodes['CKMP_Output']))
        baked = {}
        sources = run / 'bake'
        sources.mkdir()
        for channel in ('d', 'rough', 'spec', 'n'):
            img = bpy.data.images.new(name + '_' + channel, width=resolution, height=resolution, alpha=False, float_buffer=True)
            images.append(img)
            img.colorspace_settings.name = 'sRGB' if channel == 'd' else 'Non-Color'
            for nodes, links, target, emitter, out in bake_nodes:
                target.image = img
                if channel == 'n':
                    links.new(nodes['CKMP_Shader'].outputs[0], out.inputs['Surface'])
                else:
                    route = {'d': 'CKMP_Color', 'rough': 'CKMP_Rough', 'spec': 'CKMP_Spec'}[channel]
                    links.new(nodes[route].outputs[0], emitter.inputs['Color'])
                    links.new(emitter.outputs[0], out.inputs['Surface'])
            result = bpy.ops.object.bake(type='NORMAL' if channel == 'n' else 'EMIT',
                                        normal_space='TANGENT', normal_g='NEG_Y', margin=12, use_clear=True)
            if 'FINISHED' not in result:
                raise RuntimeError('Bake failed: ' + channel)
            img.filepath_raw = str(sources / (name + '_' + channel + '.png'))
            img.file_format = 'PNG'
            img.save()
            baked[channel] = img
        # FO4 _s: red specular intensity, green smoothness (1 - roughness).
        pixels = array.array('f', [0]) * (resolution * resolution * 4)
        baked['rough'].pixels.foreach_get(pixels)
        spec_pixels = array.array('f', [0]) * len(pixels)
        baked['spec'].pixels.foreach_get(spec_pixels)
        for i in range(0, len(pixels), 4):
            rough = pixels[i]
            pixels[i:i+4] = array.array('f', [max(0, min(1, spec_pixels[i])), max(0, min(1, 1 - rough)), 0, 1])
        specular = bpy.data.images.new(name + '_s', width=resolution, height=resolution, alpha=False, float_buffer=True)
        images.append(specular)
        specular.colorspace_settings.name = 'Non-Color'
        specular.pixels.foreach_set(pixels)
        specular.filepath_raw = str(sources / (name + '_s.png'))
        specular.file_format = 'PNG'
        specular.save()
        tex_relative = 'Textures/CKWorldTools/MeshPaint/' + name
        tex_dir = run / 'Data' / tex_relative
        tex_dir.mkdir(parents=True)
        texconv = GAME / 'Tools/Elric/texconv.exe'
        for channel in ('d', 'n', 's'):
            command = [str(texconv), '-nologo', '-f', 'BC7_UNORM_SRGB' if channel == 'd' else 'BC5_UNORM',
                       '-m', '0', '-o', str(tex_dir), str(sources / (name + '_' + channel + '.png'))]
            converted = subprocess.run(command, capture_output=True, text=True,
                                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            (run / ('texconv_' + channel + '.log')).write_text(converted.stdout + converted.stderr)
            if converted.returncode:
                raise RuntimeError('DDS conversion failed: ' + channel)
            # The bundled older texconv uses an uppercase extension. Normalize
            # it so manifests, BGSM references and publishing use one spelling.
            generated = tex_dir / (name + '_' + channel + '.DDS')
            generated.rename(generated.with_suffix('.dds'))
        bgsm_relative = 'Materials/CKWorldTools/MeshPaint/' + name + '.bgsm'
        textures = [tex_relative + '/' + name + '_' + c + '.dds' for c in ('d', 'n', 's')]
        write_bgsm(run / 'Data' / bgsm_relative, nif_root / 'io_scene_nifly/pyn/bgsmaterial.py', *textures)
        # Collapse authoring slots into one runtime material and one UV atlas.
        temp.data.materials.clear()
        temp.data.materials.append(material)
        for polygon in temp.data.polygons:
            polygon.material_index = 0
        for uv_name in [uv.name for uv in temp.data.uv_layers if uv.name != bake_uv_name]:
            temp.data.uv_layers.remove(temp.data.uv_layers[uv_name])
        temp.data.uv_layers.active_index = 0
        temp.data.uv_layers[0].active_render = True
        nodes, links = material.node_tree.nodes, material.node_tree.links
        nodes.clear()
        shader = nodes.new('ShaderNodeBsdfPrincipled')
        out = nodes.new('ShaderNodeOutputMaterial')
        links.new(shader.outputs[0], out.inputs['Surface'])
        image = nodes.new('ShaderNodeTexImage')
        image.image = baked['d']
        links.new(image.outputs['Color'], shader.inputs['Base Color'])
        normal = nodes.new('ShaderNodeTexImage')
        normal.image = baked['n']
        normal_map = nodes.new('ShaderNodeNormalMap')
        links.new(normal.outputs['Color'], normal_map.inputs['Color'])
        links.new(normal_map.outputs[0], shader.inputs['Normal'])
        material['BSLSP_Shader_Name'] = bgsm_relative.replace('/', '\\')
        # Source coordinates stay in meters. Only the temporary game copy scales.
        transform = temp.matrix_world.to_3x3().to_4x4()
        temp.parent = None
        temp.constraints.clear()
        temp.animation_data_clear()
        temp.data.transform(transform)
        if transform.determinant() < 0:
            temp.data.flip_normals()
        temp.matrix_world = Matrix.Identity(4)
        temp.data.transform(Matrix.Scale(units, 4))
        temp.f4ac.enabled = True
        temp.f4ac.triangle_limit = 50000
        nif_relative = 'Meshes/CKWorldTools/MeshPaint/' + name + '.nif'
        nif_path = run / 'Data' / nif_relative
        nif_path.parent.mkdir(parents=True)
        fo4_auto_collision.export_nif(temp, context, str(nif_path))
        fo4_auto_collision.validate_nif(io_scene_nifly, nif_path)
        files = {p.relative_to(run / 'Data').as_posix(): {'source': str(p), 'sha256': digest(p)}
                 for p in (run / 'Data').rglob('*') if p.is_file()}
        manifest = {'version': 1, 'asset': name, 'source_blend': str(source_file),
                    'source_sha256': digest(source_file), 'layers': [l.name for l in obj.ckmp.layers],
                    'resolution': resolution, 'units_per_meter': units, 'model': nif_relative,
                    'material': bgsm_relative, 'textures': textures, 'files': files,
                    'collision_readback': True, 'gameplay_verified': False,
                    'native_ck_brush': False, 'build': str(run)}
        manifest['bounds'] = {'min': [math.floor(min(v.co[i] for v in temp.data.vertices)) for i in range(3)],
                              'max': [math.ceil(max(v.co[i] for v in temp.data.vertices)) for i in range(3)]}
        (run / 'manifest.json').write_text(json.dumps(manifest, indent=2))
        obj.ckmp.last_build = str(run / 'manifest.json')
        return manifest
    finally:
        if temp.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for collision in fo4_auto_collision.generated_for(temp):
            fo4_auto_collision.delete_object(collision)
        fo4_auto_collision.delete_object(temp)
        for material in materials:
            bpy.data.materials.remove(material)
        for img in images:
            if img.users == 0:
                bpy.data.images.remove(img)
        context.scene.render.engine = engine
        context.scene.cycles.samples = old_samples
        context.scene.cycles.device = old_device
        obj.hide_set(original_hidden)
        for item in context.selected_objects:
            item.select_set(False)
        for item in selected:
            item.select_set(True)
        context.view_layer.objects.active = active


class CKMP_Layer(bpy.types.PropertyGroup):
    name: StringProperty()
    kind: StringProperty(default='DIRT')
    color: FloatVectorProperty(name='Tint', subtype='COLOR', size=4, min=0, max=1, default=(.2, .3, .1, 1))
    roughness: FloatProperty(name='Roughness', min=0, max=1, default=.9)
    scale: FloatProperty(name='Texture scale', min=.01, max=100, default=1)
    image: PointerProperty(name='Color texture', type=bpy.types.Image)
    material: PointerProperty(type=bpy.types.Material)
    roughness_image: PointerProperty(name='Roughness texture', type=bpy.types.Image)
    height_image: PointerProperty(name='Height texture', type=bpy.types.Image)
    normal_image: PointerProperty(name='Normal texture (OpenGL)', type=bpy.types.Image)
    normal_directx: BoolProperty(name='Fallout 4 / DirectX normal', default=False)
    mapping: EnumProperty(name='Mapping', items=[('BOX', 'Box projection', ''), ('UV', 'Source UV', '')], default='BOX')
    detail_strength: FloatProperty(name='Normal / height strength', min=0, max=1, default=.3)
    specular: FloatProperty(name='Specular intensity', min=0, max=1, default=.04)


class CKMP_Settings(bpy.types.PropertyGroup):
    ready: BoolProperty()
    original: PointerProperty(type=bpy.types.Object)
    original_hidden: BoolProperty()
    original_render_hidden: BoolProperty()
    layers: CollectionProperty(type=CKMP_Layer)
    base_materials: CollectionProperty(type=CKMP_Layer)
    source_uv: StringProperty()
    layer: IntProperty(min=0)
    hardness: FloatProperty(name='Hardness', min=0, max=1, default=0)
    brush_mode: EnumProperty(name='Brush', items=[('PAINT', 'Paint', ''), ('ERASE', 'Erase selected layer', ''), ('SMOOTH', 'Smooth blend', '')], default='PAINT')
    radius: FloatProperty(name='Radius (scene units)', default=.65, min=.001, max=100)
    strength: FloatProperty(name='Strength', default=.55, min=.001, max=1)
    output: StringProperty(name='Build folder', subtype='DIR_PATH', default=str(ROOT / 'builds'))
    asset: StringProperty(name='Asset name', default='CKWPaintedMesh')
    resolution: EnumProperty(name='Bake size', items=[(str(n), str(n), '') for n in (256, 512, 1024, 2048)], default='1024')
    units: FloatProperty(name='Game units per scene unit', default=70, min=.01, max=10000)
    last_build: StringProperty()


class CKMP_OT_prepare(bpy.types.Operator):
    bl_idname = 'ckmp.prepare'
    bl_label = 'Prepare Paint Copy'
    bl_options = {'REGISTER', 'UNDO'}
    def execute(self, context):
        try:
            prepare(context.object, context)
            return {'FINISHED'}
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}


class CKMP_OT_refresh(bpy.types.Operator):
    bl_idname = 'ckmp.refresh'
    bl_label = 'Apply Material Changes'
    bl_options = {'REGISTER', 'UNDO'}
    def execute(self, context):
        try:
            require_idle()
            build_material(context.object)
            return {'FINISHED'}
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}


class CKMP_OT_restore(bpy.types.Operator):
    bl_idname = 'ckmp.restore'
    bl_label = 'Discard Paint Copy / Restore Original'
    bl_options = {'REGISTER', 'UNDO'}
    def execute(self, context):
        if ACTIVE_BRUSH is not None:
            self.report({'ERROR'}, 'Finish painting with Esc first')
            return {'CANCELLED'}
        obj = context.object
        bases = [entry.material for entry in obj.ckmp.base_materials]
        source = obj.ckmp.original
        if not source or source.name not in context.scene.objects:
            self.report({'ERROR'}, 'Original object is unavailable; paint copy retained')
            return {'CANCELLED'}
        source.hide_set(obj.ckmp.original_hidden)
        source.hide_render = obj.ckmp.original_render_hidden
        source.select_set(True)
        context.view_layer.objects.active = source
        mesh = obj.data
        materials = list(mesh.materials)
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
        for mat in materials + bases:
            if mat and mat.users == 0:
                bpy.data.materials.remove(mat)
        return {'FINISHED'}


class CKMP_OT_paint(bpy.types.Operator):
    bl_idname = 'ckmp.paint'
    bl_label = 'Paint Selected Copy'
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    def invoke(self, context, event):
        global ACTIVE_BRUSH
        if ACTIVE_BRUSH is not None:
            self.report({'WARNING'}, 'Finish the active paint session with Esc first')
            return {'CANCELLED'}
        if not context.object or not context.object.ckmp.ready or context.object.mode != 'OBJECT':
            self.report({'ERROR'}, 'Select a prepared paint copy in Object Mode')
            return {'CANCELLED'}
        self.brush = SurfaceBrush(context.object)
        self.area = context.area
        self.region = next((r for r in self.area.regions if r.type == 'WINDOW'), None)
        self.rv3d = context.space_data.region_3d
        self.history, self.future = [], []
        self.down = False
        self.previous = None
        self.hit = None
        self.draw_handle = bpy.types.SpaceView3D.draw_handler_add(self.draw_cursor, (), 'WINDOW', 'POST_VIEW')
        context.workspace.status_text_set('LMB: paint | Shift: restore base layer | Ctrl Z: undo stroke | Ctrl Shift Z: redo | [ ]: radius | Esc: finish')
        context.window_manager.modal_handler_add(self)
        ACTIVE_BRUSH = self
        return {'RUNNING_MODAL'}

    def draw_cursor(self):
        if self.hit is None or bpy.context.area != self.area:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        point, normal = self.hit
        tangent = normal.cross(Vector((0, 0, 1)))
        if tangent.length < .01:
            tangent = normal.cross(Vector((0, 1, 0)))
        tangent.normalize()
        bitangent = normal.cross(tangent)
        radius = self.brush.obj.ckmp.radius
        vertices = [point + normal * .003 + radius * (math.cos(t * math.tau / 64) * tangent + math.sin(t * math.tau / 64) * bitangent) for t in range(65)]
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        shader.bind()
        shader.uniform_float('color', (1, .8, .1, 1))
        batch_for_shader(shader, 'LINE_STRIP', {'pos': vertices}).draw(shader)

    def finish(self, context):
        global ACTIVE_BRUSH
        bpy.types.SpaceView3D.draw_handler_remove(self.draw_handle, 'WINDOW')
        ACTIVE_BRUSH = None
        self.finished = True
        context.workspace.status_text_set(None)
        self.area.tag_redraw()
        return {'FINISHED'}

    def modal(self, context, event):
        if getattr(self, 'finished', False):
            return {'FINISHED'}
        if event.type in {'ESC', 'RIGHTMOUSE'}:
            return self.finish(context)
        inside = (self.region.x <= event.mouse_x < self.region.x + self.region.width and
                  self.region.y <= event.mouse_y < self.region.y + self.region.height)
        if not inside and not self.down:
            return {'PASS_THROUGH'}
        if event.type == 'MIDDLEMOUSE':
            self.navigating = event.value == 'PRESS'
            return {'PASS_THROUGH'}
        if getattr(self, 'navigating', False):
            return {'PASS_THROUGH'}
        if event.type == 'Z' and event.value == 'PRESS' and event.ctrl and not self.down:
            source, dest = (self.future, self.history) if event.shift else (self.history, self.future)
            if source:
                dest.append(mask_arrays(self.brush.obj))
                self.brush.values = source.pop()
                self.brush.flush()
                self.area.tag_redraw()
            return {'RUNNING_MODAL'}
        if event.type in {'LEFT_BRACKET', 'RIGHT_BRACKET'} and event.value == 'PRESS':
            self.brush.obj.ckmp.radius *= .8 if event.type == 'LEFT_BRACKET' else 1.25
            self.area.tag_redraw()
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE':
            if event.value == 'PRESS':
                # Sidebar clicks may select a material while the painter is armed.
                if not inside:
                    return {'PASS_THROUGH'}
                self.history.append(mask_arrays(self.brush.obj))
                self.history = self.history[-20:]
                self.future.clear()
                self.down = True
                self.previous = None
            elif event.value == 'RELEASE':
                self.down = False
                self.previous = None
        if event.type == 'MOUSEMOVE' or (event.type == 'LEFTMOUSE' and self.down):
            pos = (event.mouse_x - self.region.x, event.mouse_y - self.region.y)
            origin = view3d_utils.region_2d_to_origin_3d(self.region, self.rv3d, pos)
            direction = view3d_utils.region_2d_to_vector_3d(self.region, self.rv3d, pos)
            point, normal, _, _ = self.brush.bvh.ray_cast(origin, direction)
            self.hit = (point, normal) if point is not None else None
            if point is not None and self.down:
                cfg = self.brush.obj.ckmp
                if self.previous is None or (point - self.previous).length >= cfg.radius * .12:
                    start = self.previous if self.previous is not None else point
                    steps = min(40, max(1, math.ceil((point - start).length / (cfg.radius * .15))))
                    for i in range(1, steps + 1):
                        self.brush.dab(start.lerp(point, i / steps), cfg.radius, cfg.strength, 0 if event.shift else cfg.layer, origin, 'PAINT' if event.shift else cfg.brush_mode)
                    self.brush.flush()
                    self.previous = point.copy()
            self.area.tag_redraw()
        if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'NUMPAD_1', 'NUMPAD_3', 'NUMPAD_7'}:
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}


class CKMP_OT_export(bpy.types.Operator):
    bl_idname = 'ckmp.export'
    bl_label = 'Bake and Export Fallout 4 Copy'
    def execute(self, context):
        cfg = context.object.ckmp
        try:
            result = export_baked(context.object, bpy.path.abspath(cfg.output), cfg.asset, int(cfg.resolution), cfg.units)
            self.report({'INFO'}, 'Build ready: ' + result['build'])
            return {'FINISHED'}
        except Exception as error:
            import traceback
            traceback.print_exc()
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}


class CKMP_OT_publish(bpy.types.Operator):
    bl_idname = 'ckmp.publish'
    bl_label = 'Publish Last Build to CK'
    def execute(self, context):
        try:
            sys.path.insert(0, str(ROOT))
            from manage import publish
            result = publish(context.object.ckmp.last_build)
            self.report({'INFO'}, 'Installed ' + result['plugin'] + '; rollback receipt: ' + result['receipt'])
            return {'FINISHED'}
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}


class CKMP_OT_add_layer(bpy.types.Operator):
    bl_idname = 'ckmp.add_layer'
    bl_label = 'Add Material'
    bl_options = {'REGISTER', 'UNDO'}
    def execute(self, context):
        try:
            add_layer(context.object)
            return {'FINISHED'}
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}


class CKMP_OT_remove_layer(bpy.types.Operator):
    bl_idname = 'ckmp.remove_layer'
    bl_label = 'Remove Material'
    bl_options = {'REGISTER', 'UNDO'}
    def execute(self, context):
        try:
            remove_layer(context.object, context.object.ckmp.layer)
            return {'FINISHED'}
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}


class CKMP_UL_layers(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.prop(item, 'color', text='')
        row.label(text=str(index + 1) + '. ' + item.name)


class CKMP_PT_panel(bpy.types.Panel):
    bl_label = 'Mesh Paint'
    bl_idname = 'CKMP_PT_panel'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'CK Mesh Paint'
    def draw(self, context):
        layout = self.layout
        obj = context.object
        if not obj or obj.type != 'MESH':
            layout.label(text='Select a static mesh')
            return
        cfg = obj.ckmp
        library.draw(layout, context, cfg.ready)
        if not cfg.ready:
            layout.operator('ckmp.prepare')
            layout.label(text='Keeps the original mesh intact')
            return
        layout.template_list('CKMP_UL_layers', '', cfg, 'layers', cfg, 'layer', rows=6)
        controls = layout.column()
        controls.enabled = ACTIVE_BRUSH is None
        row = controls.row(align=True)
        row.operator('ckmp.add_layer', icon='ADD')
        row.operator('ckmp.remove_layer', icon='REMOVE')
        layer = cfg.layers[min(cfg.layer, len(cfg.layers) - 1)]
        if cfg.base_materials and cfg.layer == 0:
            controls.label(text='Preserved original surface')
        else:
            controls.prop(layer, 'name', text='Material')
            controls.prop(layer, 'color')
            controls.label(text='Color texture')
            controls.template_ID(layer, 'image', open='image.open')
            controls.prop(layer, 'mapping')
            controls.prop(layer, 'scale')
            controls.prop(layer, 'roughness')
            controls.label(text='Roughness texture (Non-Color)')
            controls.template_ID(layer, 'roughness_image', open='image.open')
            controls.label(text='Height texture (Non-Color)')
            controls.template_ID(layer, 'height_image', open='image.open')
            if layer.mapping == 'UV':
                controls.label(text='Normal texture (Non-Color)')
                controls.template_ID(layer, 'normal_image', open='image.open')
                controls.prop(layer, 'normal_directx')
            controls.prop(layer, 'detail_strength')
            controls.prop(layer, 'specular')
        controls.operator('ckmp.refresh')
        layout.separator()
        layout.prop(cfg, 'brush_mode')
        layout.prop(cfg, 'radius')
        layout.prop(cfg, 'strength')
        layout.prop(cfg, 'hardness')
        layout.operator('ckmp.paint', icon='BRUSH_DATA')
        layout.label(text='LMB paint; Shift restores base')
        layout.label(text='Ctrl Z undo stroke; Esc finishes')
        layout.separator()
        layout.prop(cfg, 'asset')
        layout.prop(cfg, 'output')
        layout.prop(cfg, 'resolution')
        layout.prop(cfg, 'units')
        layout.operator('ckmp.export', icon='EXPORT')
        if cfg.last_build:
            layout.operator('ckmp.publish')
        layout.separator()
        layout.operator('ckmp.restore', icon='LOOP_BACK')


CLASSES = (CKMP_Layer, CKMP_Settings, CKMP_OT_prepare, CKMP_OT_refresh, CKMP_OT_restore,
           CKMP_OT_paint, CKMP_OT_export, CKMP_OT_publish, CKMP_OT_add_layer, CKMP_OT_remove_layer, CKMP_UL_layers, CKMP_PT_panel) + library.CLASSES


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Object.ckmp = PointerProperty(type=CKMP_Settings)
    bpy.types.Scene.ckmp_library_folder = StringProperty(name='Texture library', subtype='DIR_PATH', default=library.default_folder())


def unregister():
    del bpy.types.Scene.ckmp_library_folder
    del bpy.types.Object.ckmp
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
