"""Real Blender regression: expandable masks, base materials, bake and NIF readback."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = Path(os.environ.get('CKMP_TEST_OUTPUT', str(ROOT / 'test-output/layers')))
if '--inside' not in sys.argv and '--reopen' not in sys.argv:
    OUT.mkdir(parents=True, exist_ok=True)
    config = json.loads((ROOT.parent.parent / 'FalloutAnimationPipeline/config.json').read_text())
    for phase in ('--inside', '--reopen'):
        with (OUT / (phase[2:] + '.log')).open('w') as log:
            result = subprocess.run([config['blender'], '--background', '--factory-startup', '--python-exit-code', '1',
                                     '--python', str(Path(__file__).resolve()), '--', phase], stdout=log, stderr=subprocess.STDOUT)
        if result.returncode:
            print((OUT / (phase[2:] + '.log')).read_text(errors='replace')[-10000:])
            raise SystemExit(result.returncode)
    print('PASS: ' + str(OUT / 'verification.json'))
    raise SystemExit(0)

import array
import bpy
from mathutils import Vector
sys.path.insert(0, str(ROOT))
import ck_mesh_paint as paint
paint.register()


def normalized(obj):
    masks = paint.mask_arrays(obj)
    assert all(abs(sum(values) - 1) < 2e-6 and min(values) >= -1e-7 for values in zip(*masks))


def signature(obj):
    return ([(tuple(v.co), tuple(v.normal)) for v in obj.data.vertices],
            [(tuple(p.vertices), p.material_index) for p in obj.data.polygons],
            [s.material.name if s.material else None for s in obj.material_slots],
            [(u.name, [tuple(v.uv) for v in u.data]) for u in obj.data.uv_layers])


if '--reopen' in sys.argv:
    report = json.loads((OUT / 'verification.json').read_text())
    bpy.ops.wm.open_mainfile(filepath=report['source'])
    obj = bpy.data.objects['LayerValidation_Paint']
    assert len(obj.ckmp.layers) == 32 and len(obj.ckmp.base_materials) == 2
    normalized(obj)
    paint.build_material(obj)
    assert len(obj.data.materials) == 2
    assert len(paint.SurfaceBrush(obj).values) == 32
    # Legacy saved scenes retain their fifteen masks without a conversion step.
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / 'demo/MeshPaintDemo.blend'))
    legacy = next(o for o in bpy.data.objects if o.type == 'MESH' and o.ckmp.ready)
    assert len(legacy.ckmp.layers) == 15
    paint.build_material(legacy)
    normalized(legacy)
    report['checks'].extend(['fresh_process_save_reload', 'legacy_fifteen_layer_scene'])
    (OUT / 'verification.json').write_text(json.dumps(report, indent=2))
    print('REOPEN_PASS')
    raise SystemExit(0)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
source = bpy.context.object
source.name = 'LayerValidation'
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.subdivide(number_cuts=7)
bpy.ops.object.mode_set(mode='OBJECT')
for name, color in [('Red base', (.65, .03, .02, 1)), ('Blue base', (.02, .06, .65, 1))]:
    material = bpy.data.materials.new(name); material.use_nodes = True
    shader = material.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = color
    shader.inputs['Roughness'].default_value = .7
    shader.inputs['Emission Strength'].default_value = 0
    source.data.materials.append(material)
for polygon in source.data.polygons:
    polygon.material_index = int(polygon.center.x < 0)
# A source UV image must survive creation of a different export atlas.
image = bpy.data.images.new('Source UV stripes', width=8, height=8)
image.pixels = [value for y in range(8) for x in range(8) for value in ((.65, .03, .02, 1) if x < 4 else (.32, .015, .01, 1))]
image.pack()
tex = source.data.materials[0].node_tree.nodes.new('ShaderNodeTexImage'); tex.image = image
source.data.materials[0].node_tree.links.new(tex.outputs['Color'], source.data.materials[0].node_tree.nodes.get('Principled BSDF').inputs['Base Color'])
before = signature(source)
source['pynCollisionTarget'] = 'ExistingSourceCollision'
obj = paint.prepare(source, bpy.context)
assert len(obj.ckmp.layers) == 16 and len(obj.data.materials) == 2
assert all(sum(channel) == 0 for channel in paint.mask_arrays(obj)[1:])
for _ in range(17):
    paint.add_layer(obj)
assert len(obj.ckmp.layers) == 33
obj.ckmp.layers[32].color = (.05, .6, .03, 1)
layer = obj.ckmp.layers[32]
layer.mapping = 'UV'
layer.roughness = 1
for field, name, color in [('roughness_image', 'Layer roughness', (.25, .25, .25, 1)),
                           ('normal_image', 'Layer DirectX normal', (.5, .75, 1, 1))]:
    data_map = bpy.data.images.new(name, width=2, height=2, float_buffer=True)
    data_map.colorspace_settings.name = 'Non-Color'
    data_map.pixels = list(color) * 4
    data_map.pack()
    setattr(layer, field, data_map)
layer.normal_directx = True
brush = paint.SurfaceBrush(obj)
swatches = [v.index for v in obj.data.vertices if v.co.z < -.99 and abs(v.co.x) < .99 and abs(v.co.y) < .99]
assert len(swatches) >= 32
for index, vertex in enumerate(swatches[:32], start=1):
    paint.paint_values(brush.values, vertex, .8, index)
brush.dab(Vector((0, 0, 1)), .9, .8, 32)
brush.flush(); normalized(obj)
painted = paint.mask_arrays(obj)
brush.dab(Vector((0, 0, 1)), .9, .5, 32, mode='ERASE')
brush.flush(); normalized(obj)
erased = paint.mask_arrays(obj)
assert sum(erased[32]) < sum(painted[32])
assert all(erased[i] == painted[i] for i in range(1, 32))
brush.dab(Vector((0, 0, 1)), 1.2, .7, 32, mode='SMOOTH')
brush.flush(); normalized(obj)
assert paint.mask_arrays(obj) != erased
paint.set_arrays(obj, painted)
# Removing an intervening layer preserves the later material and its weights.
paint.remove_layer(obj, 20)
assert len(obj.ckmp.layers) == 32
assert paint.mask_arrays(obj)[31] == painted[32]
assert all(sum(channel) > 0 for channel in paint.mask_arrays(obj)), 'Every remaining layer must contribute'
assert obj.data.attributes.get('CKMP_32') is None
stable_masks = paint.mask_arrays(obj)
stable_names = [layer.name for layer in obj.ckmp.layers]
obj.ckmp.layers[31].mapping = 'BOX'  # Deliberately incompatible with its tangent normal.
try:
    paint.remove_layer(obj, 2)
    raise AssertionError('Invalid layer configuration accepted')
except ValueError:
    assert paint.mask_arrays(obj) == stable_masks
    assert [layer.name for layer in obj.ckmp.layers] == stable_names
obj.ckmp.layers[31].mapping = 'UV'
try:
    paint.remove_layer(obj, 0)
    raise AssertionError('Base removal accepted')
except ValueError:
    pass
paint.ACTIVE_BRUSH = object()
try:
    try:
        paint.add_layer(obj)
        raise AssertionError('Structural edit accepted during stroke session')
    except ValueError:
        pass
finally:
    paint.ACTIVE_BRUSH = None
normalized(obj)
paint.build_material(obj)
assert len(obj.data.materials) == 2
assert signature(source) == before
assert any(n.type == 'UVMAP' and n.uv_map == obj.ckmp.source_uv for n in obj.data.materials[0].node_tree.nodes)
manifest = paint.export_baked(obj, OUT / 'builds', 'CKWLayerValidation', resolution=256)
assert signature(source) == before
assert len(obj.data.materials) == 2
assert source['pynCollisionTarget'] == 'ExistingSourceCollision'
from io_scene_nifly.pyn.pynifly import NifFile
nif = NifFile(str(Path(manifest['build']) / 'Data' / manifest['model']))
assert nif.shapes and all(s.tris and s.uvs for s in nif.shapes)
assert all(s.shader.name.replace('\\', '/').lower() == manifest['material'].lower() for s in nif.shapes)
for texture in manifest['textures']:
    assert (Path(manifest['build']) / 'Data' / texture).read_bytes()[:4] == b'DDS '
diffuse = bpy.data.images.load(str(Path(manifest['build']) / 'bake/CKWLayerValidation_d.png'))
pixels = array.array('f', [0]) * len(diffuse.pixels); diffuse.pixels.foreach_get(pixels)
assert any(pixels[i] > pixels[i+2] * 2 and pixels[i] > .1 for i in range(0, len(pixels), 4)), 'Red source lost'
assert any(pixels[i+2] > pixels[i] * 2 and pixels[i+2] > .1 for i in range(0, len(pixels), 4)), 'Blue source lost'
assert any(pixels[i+1] > pixels[i] * 2 and pixels[i+1] > pixels[i+2] * 2 for i in range(0, len(pixels), 4)), 'Layer 32 missing from bake'
rough = bpy.data.images.load(str(Path(manifest['build']) / 'bake/CKWLayerValidation_rough.png'))
rough.colorspace_settings.name = 'Non-Color'
rough_pixels = list(rough.pixels)[0::4]
assert any(.29 < value < .5 for value in rough_pixels), 'Painted roughness texture missing'
assert any(.68 < value < .72 for value in rough_pixels), 'Base roughness lost'
# Unsupported base shaders are rejected before creating/hiding an object.
bpy.ops.mesh.primitive_cube_add(location=(5, 0, 0))
unsupported = bpy.context.object
metal = bpy.data.materials.new('Unsupported metal'); metal.use_nodes = True
metal.node_tree.nodes.get('Principled BSDF').inputs['Metallic'].default_value = 1
unsupported.data.materials.append(metal)
objects_before = set(bpy.data.objects)
try:
    paint.prepare(unsupported, bpy.context)
    raise AssertionError('Unsupported metal silently accepted')
except ValueError:
    assert set(bpy.data.objects) == objects_before and not unsupported.hide_get()
bpy.data.objects.remove(unsupported, do_unlink=True)
bpy.context.view_layer.objects.active = obj
obj.select_set(True)
saved = OUT / 'ExpandableMeshPaint.blend'
bpy.ops.wm.save_as_mainfile(filepath=str(saved))

# Inspect the actual exported geometry and DDS channels in a Blender render.
for item in bpy.context.scene.objects:
    item.hide_render = True
shape = nif.shapes[0]
mesh = bpy.data.meshes.new('Exported NIF readback')
mesh.from_pydata([tuple(component / 70 for component in vertex) for vertex in shape.verts], [], shape.tris)
mesh.update()
uv = mesh.uv_layers.new(name='Export UV')
for polygon in mesh.polygons:
    for loop in polygon.loop_indices:
        coord = shape.uvs[mesh.loops[loop].vertex_index]
        uv.data[loop].uv = (coord[0], 1 - coord[1])
preview = bpy.data.objects.new('Baked readback', mesh); bpy.context.scene.collection.objects.link(preview)
material = bpy.data.materials.new('Baked DDS channels'); material.use_nodes = True
nodes, links = material.node_tree.nodes, material.node_tree.links
shader = nodes.get('Principled BSDF')
texnodes = []
for texture in manifest['textures']:
    node = nodes.new('ShaderNodeTexImage')
    node.image = bpy.data.images.load(str(Path(manifest['build']) / 'Data' / texture))
    node.image.colorspace_settings.name = 'sRGB' if texture.endswith('_d.dds') else 'Non-Color'
    texnodes.append(node)
links.new(texnodes[0].outputs['Color'], shader.inputs['Base Color'])
split = nodes.new('ShaderNodeSeparateXYZ'); links.new(texnodes[2].outputs['Color'], split.inputs[0])
inverse = nodes.new('ShaderNodeMath'); inverse.operation = 'SUBTRACT'; inverse.inputs[0].default_value = 1
links.new(split.outputs['Y'], inverse.inputs[1]); links.new(inverse.outputs[0], shader.inputs['Roughness'])
# BC5 stores XY; reconstruct positive Z and convert DirectX Y for Blender.
from math import sqrt
normal_dds = texnodes[1].image
normal_pixels = list(normal_dds.pixels)
for i in range(0, len(normal_pixels), 4):
    x, y = 2 * normal_pixels[i] - 1, 2 * normal_pixels[i+1] - 1
    normal_pixels[i+1] = 1 - normal_pixels[i+1]
    normal_pixels[i+2] = .5 + .5 * sqrt(max(0, 1 - x*x - y*y))
normal_preview = bpy.data.images.new('Decoded BC5 normal', width=256, height=256, float_buffer=True)
normal_preview.colorspace_settings.name = 'Non-Color'; normal_preview.pixels = normal_pixels
texnodes[1].image = normal_preview
normal_node = nodes.new('ShaderNodeNormalMap')
links.new(texnodes[1].outputs['Color'], normal_node.inputs['Color']); links.new(normal_node.outputs[0], shader.inputs['Normal'])
mesh.materials.append(material)
scene = bpy.context.scene
scene.world = bpy.data.worlds.new('Preview world'); scene.world.use_nodes = True
scene.world.node_tree.nodes['Background'].inputs['Color'].default_value = (.12, .12, .12, 1)
for location, power, size in [((3, -4, 6), 700, 5), ((-4, 1, 3), 500, 4)]:
    light = bpy.data.lights.new('Preview light', 'AREA'); light.energy = power; light.shape = 'DISK'; light.size = size
    light_obj = bpy.data.objects.new('Preview light', light); scene.collection.objects.link(light_obj)
    light_obj.location = location; light_obj.rotation_euler = (-light_obj.location).to_track_quat('-Z', 'Y').to_euler()
camera = bpy.data.objects.new('Preview camera', bpy.data.cameras.new('Preview camera'))
scene.collection.objects.link(camera); scene.camera = camera
camera.location = (4, -5, 4); camera.rotation_euler = (-camera.location).to_track_quat('-Z', 'Y').to_euler()
camera.data.type = 'ORTHO'; camera.data.ortho_scale = 4.2
scene.render.engine = 'CYCLES'; scene.cycles.device = 'CPU'; scene.cycles.samples = 16
scene.render.resolution_x = scene.render.resolution_y = 640; scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'; scene.render.filepath = str(OUT / 'BakedReadback.png')
bpy.ops.render.render(write_still=True)
report = {'status': 'passed', 'source': str(saved), 'manifest': str(Path(manifest['build']) / 'manifest.json'),
          'checks': ['33_layers_painted_then_removed_to_32', 'all_32_layers_contribute', 'normalized_paint_erase_smooth', 'removal_reindexes_masks',
                     'base_removal_rejected', 'failed_removal_restores_layers_and_masks', 'active_brush_structural_guard', 'two_source_materials_preserved',
                     'source_uv_pinned', 'source_geometry_uv_material_slots_unchanged', '32_layer_color_bake',
                     'dds_outputs', 'nif_geometry_uv_material_readback', 'collision_readback',
                     'roughness_texture_bake', 'directx_normal_texture_export', 'unsupported_source_rejected', 'baked_dds_preview_render', 'existing_source_collision_link_preserved'],
          'native_ck_brush': False, 'gameplay_verified': False}
(OUT / 'verification.json').write_text(json.dumps(report, indent=2))
print('BUILD_PASS')
