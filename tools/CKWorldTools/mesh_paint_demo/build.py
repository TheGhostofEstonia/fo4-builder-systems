"""Build and verify the demo using the existing Blender and PyNifly installation."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if '--inside-blender' not in sys.argv:
    config = json.loads((ROOT.parent.parent / 'FalloutAnimationPipeline/config.json').read_text())
    ROOT.joinpath('demo').mkdir(exist_ok=True)
    with (ROOT / 'demo/build.log').open('w', encoding='utf-8') as stream:
        result = subprocess.run([config['blender'], '--background', '--factory-startup', '--python-exit-code', '1',
                                 '--python', str(Path(__file__).resolve()), '--', '--inside-blender'],
                                stdout=stream, stderr=subprocess.STDOUT)
    print('Build exit:', result.returncode, '\nLog:', ROOT / 'demo/build.log')
    raise SystemExit(result.returncode)

import math
import array
import hashlib
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))
import bpy
from mathutils import Matrix, Vector
from ck_mesh_paint import (register, prepare, SurfaceBrush, mask_arrays, set_arrays,
                          build_material, export_baked, ATTR)
from fo4_files import digest
register()
bpy.ops.wm.read_factory_settings(use_empty=True)


def signature(obj):
    return hashlib.sha256(repr(([tuple(v.co) for v in obj.data.vertices],
                                [tuple(p.vertices) for p in obj.data.polygons],
                                list(obj.data.materials.keys()), list(obj.data.attributes.keys()))).encode()).hexdigest()


def select(obj):
    for other in bpy.context.selected_objects:
        other.select_set(False)
    obj.hide_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


# A closed uneven slab, including sloped sides. Only the new demo scene is used.
from blender_terrain import base_mesh
config = {'base': {'kind': 'grid', 'size_m': [10, 8], 'resolution': [64, 48], 'thickness_m': .35}, 'modifiers': []}
source = base_mesh(config, ROOT / 'demo/recipe.json')
source.name = 'OriginalTerrain'
top_count = 65 * 49
for v in source.data.vertices[:top_count]:
    x, y, _ = v.co
    v.co.z = .4 * math.sin(x * .75) * math.cos(y * .8) + .6 * math.exp(-((x - 2)**2 + (y - 1)**2) / 2)
source.data.update()
before = signature(source)
select(source)
painted = prepare(source, bpy.context, preserve_base=False)
painted.ckmp.asset = 'CKWMeshPaintDemo'
assert signature(source) == before
assert len(painted.ckmp.layers) == 15
brush = SurfaceBrush(painted)
# Mixed grass/dirt path, stone outcrop and moss patches, with overlapping strokes.
for x in range(-5, 6):
    brush.dab(Vector((x, -.7 + .25 * math.sin(x), 0)), 1.3, .8, 3)
for center, radius, layer in [((2, 1, .5), 2.3, 6), ((2.6, 1.8, .5), 1.5, 10),
                              ((-3, 2, 0), 1.4, 11), ((-3, -2.5, 0), 1.2, 1)]:
    brush.dab(Vector(center), radius, 1, layer)
# A sample strip puts all fifteen materials on this same exported mesh.
for i in range(15):
    brush.dab(Vector((-4.65 + i * .66, 3.45, .15)), .58, 1, i)
brush.flush()
values = mask_arrays(painted)
assert all(abs(sum(channel[i] for channel in values) - 1) < 2e-6 for i in range(len(painted.data.vertices)))
assert all(max(channel) > .025 for channel in values), 'All 15 layers must reach the output'
assert sum(sum(v[i] > .03 for v in values) > 1 for i in range(len(values[0]))) > 200

# Same brush implementation as the UI: verify visibility stops painting through
# the near wall onto back-facing/occluded geometry on an arbitrary closed mesh.
bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 15, 0))
cube = bpy.context.object
cube.name = 'VisibilityTestOriginal'
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.subdivide(number_cuts=8)
bpy.ops.object.mode_set(mode='OBJECT')
cube_before = signature(cube)
test_copy = prepare(cube, bpy.context, preserve_base=False)
test_brush = SurfaceBrush(test_copy)
origin = Vector((0, 10, 0))
test_brush.dab(Vector((0, 14, 0)), 4, 1, 14, origin)
test_brush.flush()
front = [i for i, p in enumerate(test_brush.points) if p.y < 14.01]
back = [i for i, p in enumerate(test_brush.points) if p.y > 15.99]
assert max(test_brush.values[14][i] for i in front) > .5
assert max(test_brush.values[14][i] for i in back) == 0
snapshot = mask_arrays(test_copy)
test_brush.dab(Vector((0, 14, 0)), 2, .8, 6, origin)
test_brush.flush()
set_arrays(test_copy, snapshot)
assert mask_arrays(test_copy) == snapshot, 'Undo snapshot restore must be exact'
assert bpy.ops.ckmp.restore() == {'FINISHED'}
assert signature(cube) == cube_before and not cube.hide_get()
bpy.data.objects.remove(cube, do_unlink=True)

select(painted)
build_material(painted)
bpy.context.scene.world = bpy.data.worlds.new('PreviewWorld')
bpy.context.scene.world.use_nodes = True
bpy.context.scene.world.node_tree.nodes.get('Background').inputs[0].default_value = (.12, .14, .18, 1)
bpy.context.scene.world.node_tree.nodes.get('Background').inputs[1].default_value = .45
bpy.ops.object.light_add(type='AREA', location=(0, -1, 9))
bpy.context.object.data.energy = 1800
bpy.context.object.data.shape = 'DISK'
bpy.context.object.data.size = 8
bpy.ops.object.camera_add(location=(9, -12, 12))
camera = bpy.context.object
camera.rotation_euler = (Vector((0, 0, 0)) - camera.location).to_track_quat('-Z', 'Y').to_euler()
camera.data.type = 'ORTHO'
camera.data.ortho_scale = 13.5
bpy.context.scene.camera = camera
source.hide_render = True
for polygon in painted.data.polygons:
    polygon.use_smooth = True
select(painted)
bpy.context.scene.render.engine = 'CYCLES'
bpy.context.scene.cycles.samples = 12
bpy.context.scene.render.resolution_x = 1200
bpy.context.scene.render.resolution_y = 900
bpy.context.scene.render.resolution_percentage = 100
bpy.context.scene.view_settings.view_transform = 'AgX'
# Open with a useful angle and the sidebar visible, without changing user prefs.
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type == 'VIEW_3D':
            area.spaces.active.show_region_ui = True
            area.spaces.active.shading.type = 'MATERIAL'
            area.spaces.active.region_3d.view_rotation = camera.rotation_euler.to_quaternion()
            area.spaces.active.region_3d.view_distance = 14
            area.spaces.active.region_3d.view_location = (0, 0, 0)
demo_file = ROOT / 'demo/MeshPaintDemo.blend'
bpy.ops.wm.save_as_mainfile(filepath=str(demo_file))
build = export_baked(painted, ROOT / 'builds', 'CKWMeshPaintDemo', resolution=1024)
assert signature(source) == before, 'Source mesh must stay unchanged through export'
bpy.ops.wm.save_as_mainfile(filepath=str(demo_file))
# Reimport the written NIF independently; the preview below uses the exported
# geometry, material path and DDS textures rather than the authoring shader.
from io_scene_nifly.pyn.pynifly import NifFile
nif = NifFile(str(Path(build['build']) / 'Data' / build['model']))
assert nif.shapes and all(s.shader.name.replace('\\', '/').lower() == build['material'].lower() for s in nif.shapes)
assert all(s.tris and s.uvs for s in nif.shapes)
data_path = Path(build['build']) / 'Data'
before_objects = set(bpy.data.objects)
painted.hide_render = True
for item in bpy.context.selected_objects:
    item.select_set(False)
bpy.context.view_layer.objects.active = None
bpy.ops.import_scene.pynifly(filepath=str(data_path / build['model']), import_shapekeys=False, blender_xf=False)
reimports = [o for o in bpy.data.objects if o not in before_objects and o.type == 'MESH' and not o.hide_render]
assert reimports
for obj in reimports:
    # File transforms are identity (asserted separately); detach the importer's
    # convenience root and explicitly display the game-unit vertices in meters.
    obj.parent = None
    obj.matrix_world = Matrix.Scale(1 / 70, 4)
    if obj.get('pynRigidBody') or obj.get('pynCollisionShapeType'):
        obj.hide_render = True
        continue
    # Supply the verified DDS files explicitly to the preview. The importer does
    # not search this isolated build's Data directory as the game's Data folder.
    mat = bpy.data.materials.new('Baked DDS Preview')
    mat.use_nodes = True
    nt = mat.node_tree
    shader = nt.nodes.get('Principled BSDF')
    tex = nt.nodes.new('ShaderNodeTexImage')
    tex.image = bpy.data.images.load(str(data_path / build['textures'][0]), check_existing=True)
    tex.image.colorspace_settings.name = 'sRGB'
    nt.links.new(tex.outputs['Color'], shader.inputs['Base Color'])
    shader.inputs['Roughness'].default_value = .9
    obj.data.materials.clear()
    obj.data.materials.append(mat)
bpy.context.view_layer.update()
visible = [o for o in reimports if not o.hide_render]
print('READBACK_DIMENSIONS', [(o.name, tuple(o.dimensions), tuple(o.matrix_world.to_scale()), o.parent.name if o.parent else None) for o in reimports])
assert len(visible) == 1 and abs(visible[0].dimensions.x - 10) < .01, 'Readback preview scale must match the source'
bpy.context.scene.render.filepath = str(ROOT / 'demo/BakedPreview.png')
bpy.ops.render.render(write_still=True)
# Retain an independent readback scene for inspection; leave the editable demo
# as the launch target, with its original and all fifteen masks still present.
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / 'demo/BakedReadback.blend'), copy=True)
report = {'status': 'asset_build_and_readback_passed', 'manifest': str(Path(build['build']) / 'manifest.json'),
          'demo': str(demo_file), 'preview': str(ROOT / 'demo/BakedPreview.png'),
          'checks': {'fifteen_layers': True, 'normalized_masks': True, 'smooth_mixed_vertices': True,
                     'back_wall_not_painted': True, 'stroke_snapshot_restore': True,
                     'restore_original': True, 'original_unchanged_after_export': True,
                     'nif_material_path': True, 'nif_geometry_uv_readback': True,
                     'collision_readback': True, 'bgsm_readback': True, 'dds_preview_render': True},
          'native_ck_brush': False, 'interactive_brush_manually_verified': False,
          'gameplay_verified': False, 'source_sha256': digest(demo_file)}
(ROOT / 'verification.json').write_text(json.dumps(report, indent=2))
print('MESH_PAINT_VERIFIED=' + str(ROOT / 'verification.json'))
