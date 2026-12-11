"""Run with Blender --background --factory-startup --python-exit-code 1 --python this_file.

An isolated PyNifly release in reference/pynifly-29.1.0 is used for export checks.
No user preferences, startup files, installed exporters, or game assets are changed.
"""
import importlib
import json
import math
from pathlib import Path
import sys

import bpy
import bmesh
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'test-output'
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'reference' / 'pynifly-29.1.0'))

import fo4_auto_collision as addon
from fo4_auto_collision import reduce
import io_scene_nifly
io_scene_nifly.register()
addon.register()

checks = []


def check(condition, description):
    assert condition, description
    checks.append(description)


def select(obj):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()


def make_arch():
    # Three solid beams; the central doorway must remain empty.
    bm = bmesh.new()
    for center, size in [((-90, 0, 100), (20, 40, 200)),
                         ((90, 0, 100), (20, 40, 200)),
                         ((0, 0, 210), (200, 40, 20))]:
        verts = bmesh.ops.create_cube(bm, size=1)['verts']
        for v in verts:
            v.co = Vector(center) + Vector((v.co[i] * size[i] for i in range(3)))
    mesh = bpy.data.meshes.new('DoorwayRenderMesh')
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new('CollisionDemo_Doorway', mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.uv_layers.new(name='UVMap')
    material = bpy.data.materials.new('Demo Concrete')
    material.diffuse_color = (0.4, 0.45, 0.5, 1)
    material.use_nodes = True
    obj.data.materials.append(material)
    return obj


bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
source = make_arch()
select(source)
before = [tuple(v.co) for v in source.data.vertices]
source.f4ac.enabled = True
collision = addon.generated_for(source)[0]
check(source.f4ac.enabled and len(addon.generated_for(source)) == 1,
      'Checkbox generates exactly one collision')
check(all(len(p.vertices) == 3 for p in collision.data.polygons), 'Collision is triangulated')
check(collision.get('pynCollisionShapeType') == 'compressed_mesh', 'Uses concave native compressed mesh')
check(source.f4ac.mode == 'REDUCED' and json.loads(source.f4ac.report)['blocked_openings'] == 0,
      'Reduced collider is the default and keeps every probed opening')
check(collision.rigid_body is None, 'Static collision does not add a Blender physics world')
check(before == [tuple(v.co) for v in source.data.vertices], 'Source vertices are unchanged')
check(collision.parent == source and collision.hide_render, 'Preview follows source and is hidden from renders')
check(not collision.ray_cast(Vector((0, -100, 100)), Vector((0, 1, 0)))[0],
      'Doorway is open in generated collision')
check(collision.ray_cast(Vector((-90, -100, 100)), Vector((0, 1, 0)))[0],
      'Door frame blocks a ray')

# Ownership survives renaming, while regenerating repairs the export name link.
collision.name = 'Renamed_Collider'
source.name = 'Renamed_Doorway'
addon.rebuild(source, bpy.context)
check(len(addon.generated_for(source)) == 1 and source[addon.LINK] == addon.generated_for(source)[0].name,
      'Renames and repeated rebuilds do not leave duplicate collision')

# A failed rebuild must leave the previous collision and source intact.
prior = addon.generated_for(source)[0]
source.f4ac.triangle_limit = 12
try:
    addon.rebuild(source, bpy.context)
    raise AssertionError('Expected triangle limit failure')
except ValueError as exc:
    check('exceeds limit' in str(exc) and addon.generated_for(source) == [prior],
          'Oversized rebuild preserves previous collision')
source.f4ac.triangle_limit = 50000

# Duplication must not steal or remove the original's collider.
duplicate = source.copy()
duplicate.data = source.data.copy()
bpy.context.scene.collection.objects.link(duplicate)
select(duplicate)
try:
    addon.rebuild(duplicate, bpy.context)
    raise AssertionError('Expected foreign link refusal')
except ValueError:
    check(addon.generated_for(source) == [prior], 'Duplicating a source cannot overwrite original collision')
del duplicate[addon.LINK]
addon.rebuild(duplicate, bpy.context)
check(len(addon.generated_for(duplicate)) == 1, 'Duplicate supports independent collision after removing copied link')
addon.remove_generated(duplicate)
addon.delete_object(duplicate)
select(source)

# Save/reload must preserve owner pointers and the actual checkbox state.
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / 'collision-demo.blend'))
bpy.ops.wm.open_mainfile(filepath=str(OUT / 'collision-demo.blend'))
source = bpy.data.objects['Renamed_Doorway']
select(source)
check(source.f4ac.enabled and len(addon.generated_for(source)) == 1,
      'Checkbox and ownership survive saving and reopening a blend')

# Parent rotation, translation, non-uniform and mirrored scale are baked only on export copies.
parent = bpy.data.objects.new('TransformParent', None)
bpy.context.scene.collection.objects.link(parent)
parent.location = (310, -120, 40)
parent.rotation_euler = (0.1, 0.0, 0.7)
source.parent = parent
source.location = (70, 20, 0)
source.scale = (-1.2, 0.8, 1.1)
bpy.context.view_layer.update()
original_matrix = source.matrix_world.copy()
original_props = dict(source.items())
original_mesh = source.data
original_material = source.data.materials[0]
path = addon.export_nif(source, bpy.context, str(OUT / 'doorway-transformed.nif'))
check(path.is_file(), 'Export writes a NIF after read-back validation')
check(source.matrix_world == original_matrix and source.data == original_mesh,
      'Export preserves source transforms and mesh datablock')
check(source.data.materials[0] == original_material and 'hasFullPrecision' not in source,
      'Export preserves source materials and NIF precision properties')
check(bpy.context.object == source and bpy.context.selected_objects == [source],
      'Export restores selection and active object')
check(len(addon.generated_for(source)) == 1, 'Export refresh keeps exactly one collision')

niflib = importlib.import_module('io_scene_nifly.pyn.pynifly')
unpack = importlib.import_module('io_scene_nifly.pyn.bhk_autounpack')
constants = importlib.import_module('io_scene_nifly.pyn.nifconstants')
sf = constants.HAVOC_SCALE_FACTOR * constants.game_collision_sf['FO4']
with niflib.NifFile(str(path)) as nif:
    check(nif.rootNode.blockname == 'BSFadeNode', 'Static NIF has a BSFadeNode root')
    check(any(ed.blockname == 'BSXFlags' and int(ed.flags) & 2 for ed in nif.rootNode.extra_data()),
          'Static NIF advertises Havok through BSX flags')
    check(len(nif.shapes) == 1, 'Collision preview is excluded from visible NIF geometry')
    nodes = {n.id: n for n in list(nif.nodes.values()) + list(nif.shapes)}
    collisions = [n.collision_object for n in nodes.values() if n.collision_object]
    coll = collisions[0]
    parsed = unpack.parse_bytes(coll.physics_system.data)
    check(coll.body_id == 0, 'Native collision references body 0 instead of the unset sentinel')
    check(len(parsed) == 1 and parsed[0].shape_type == 'compressed_mesh', 'Havok packfile decodes as compressed mesh')
    check(not parsed[0].physics.is_dynamic and parsed[0].physics.collision_filter_info == 1,
          'Havok body is static on layer 1')
    expected = [source.matrix_world @ v.co for v in source.data.vertices]
    actual = [Vector(v) * sf for v in parsed[0].verts]
    # Copies export with identity transforms: node-local coordinates equal world coordinates.
    error = max(min((v - p).length for p in actual) for v in expected)
    # Compressed Havok vertices are quantized; allow less than a quarter NIF unit.
    check(error < 0.25, f'Mirrored parented collision alignment within 0.25 NIF units (error={error:.5f})')
    tree = BVHTree.FromPolygons(actual, parsed[0].faces, all_triangles=True)
    direction = (source.matrix_world.to_3x3() @ Vector((0, 1, 0))).normalized()
    origin = source.matrix_world @ Vector((0, -100, 100))
    check(tree.ray_cast(origin, direction)[0] is None, 'Doorway stays open in the decoded exported Havok geometry')
    origin = source.matrix_world @ Vector((-90, -100, 100))
    check(tree.ray_cast(origin, direction)[0] is not None, 'Door frame blocks a ray in the decoded exported Havok geometry')

# More than 255 vertices: exercise multi-section Havok export rather than an easy cube only.
source.f4ac.enabled = False
check(not addon.generated_for(source) and addon.LINK not in source, 'Unchecking removes only generated collision and link')
source.f4ac.enabled = True
addon.generated_for(source)[0].name = 'RenamedBeforeUnchecking'
source.f4ac.enabled = False
check(addon.LINK not in source, 'Unchecking a renamed collider removes its stale name link')
source.f4ac.enabled = True
check(len(addon.generated_for(source)) == 1, 'Checkbox works again after removing a renamed collider')
source.f4ac.enabled = False
bpy.ops.mesh.primitive_torus_add(major_segments=64, minor_segments=16,
                                major_radius=100, minor_radius=20)
torus = bpy.context.object
torus.name = 'ComplexConcaveTorus'
torus.f4ac.mode = 'FULL'
torus.f4ac.enabled = True
check(torus.f4ac.triangles == 2048, 'Complex fixture has 2048 collision triangles')
addon.export_nif(torus, bpy.context, str(OUT / 'complex-torus.nif'))
check((OUT / 'complex-torus.nif').stat().st_size > 0, 'Complex collision exports beyond the old 255-vertex limit')

# Triangle budget is reported, never enforced.
torus.f4ac.triangle_budget = 1000
addon.rebuild(torus, bpy.context)
check('OVER BUDGET' in torus.f4ac.status and len(addon.generated_for(torus)) == 1,
      'Exceeding the triangle budget warns and still builds')

# Reduced mode: fewer triangles, measured deviation within the limit, hole still open.
torus.f4ac.mode = 'REDUCED'
torus.f4ac.max_deviation = 2.0
reduced = addon.rebuild(torus, bpy.context)
report = json.loads(torus.f4ac.report)
check(0 < len(reduced.data.polygons) < 2048 and report['max_deviation'] <= 2.0,
      f"Reduced torus: {len(reduced.data.polygons)} triangles, deviation {report['max_deviation']} <= 2.0")
check('OVER BUDGET' not in torus.f4ac.status, 'Reduced torus fits the triangle budget')
check(not reduced.ray_cast(Vector((0, 0, 100)), Vector((0, 0, -1)))[0]
      and reduced.ray_cast(Vector((100, 0, 100)), Vector((0, 0, -1)))[0],
      'Reduced torus keeps its centre open and its tube solid')
addon.export_nif(torus, bpy.context, str(OUT / 'reduced-torus.nif'))

# Convex pieces with the built-in splitter, merged into one compressed mesh.
saved_backend = reduce.decomposition_backend
reduce.decomposition_backend = lambda: 'builtin'
try:
    torus.f4ac.mode = 'CONVEX'
    convex = addon.rebuild(torus, bpy.context)
    report = json.loads(torus.f4ac.report)
    check(report['method'] == 'builtin' and 1 < report['hulls'] <= torus.f4ac.max_hulls,
          f"Built-in decomposition made {report['hulls']} convex pieces")
    check(not convex.ray_cast(Vector((0, 0, 100)), Vector((0, 0, -1)))[0],
          'Convex pieces leave the torus centre open')
finally:
    reduce.decomposition_backend = saved_backend
path = addon.export_nif(torus, bpy.context, str(OUT / 'convex-torus.nif'))
with niflib.NifFile(str(path)) as nif:
    coll = [n.collision_object for n in list(nif.nodes.values()) + list(nif.shapes) if n.collision_object][0]
    parsed = unpack.parse_bytes(coll.physics_system.data)
    check(len(parsed) == 1 and parsed[0].shape_type == 'compressed_mesh',
          'Convex pieces export as a single compressed mesh body')
if reduce.decomposition_backend() != 'builtin':
    addon.rebuild(torus, bpy.context)
    report = json.loads(torus.f4ac.report)
    check(report['hulls'] >= 1, f"{report['method']} decomposition made {report['hulls']} convex pieces")
torus.f4ac.mode = 'FULL'

# Foreign collision links and skinned meshes are refused, without deleting anything.
torus.f4ac.enabled = False
torus[addon.LINK] = source.name
torus.f4ac.enabled = True
check(not torus.f4ac.enabled and torus[addon.LINK] == source.name,
      'Foreign collision links are preserved on refused generation')
del torus[addon.LINK]
torus.modifiers.new('Armature', 'ARMATURE')
torus.f4ac.enabled = True
check(not torus.f4ac.enabled and not addon.generated_for(torus), 'Skinned meshes are refused')
torus.modifiers.clear()
torus.scale.z = 0
bpy.context.view_layer.update()
torus.f4ac.enabled = True
check(not torus.f4ac.enabled, 'Zero-scale meshes are refused')
addon.delete_object(torus)

# A thin hollow shell with a doorway (an open, non-watertight mesh like a train car body).
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1)
bmesh.ops.scale(bm, vec=(200, 400, 200), verts=bm.verts)
bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=9, use_grid_fill=True)
door = [f for f in bm.faces if f.calc_center_median().y < -199 and abs(f.calc_center_median().x) < 40
        and f.calc_center_median().z < 40]
bmesh.ops.delete(bm, geom=door, context='FACES')
shell_mesh = bpy.data.meshes.new('ShellMesh')
bm.to_mesh(shell_mesh)
bm.free()
shell = bpy.data.objects.new('HollowShell', shell_mesh)
bpy.context.scene.collection.objects.link(shell)
select(shell)
shell.f4ac.enabled = True
shell_collision = addon.generated_for(shell)[0]
report = json.loads(shell.f4ac.report)
check(len(shell_collision.data.polygons) < report['source_triangles'] and report['blocked_openings'] == 0,
      f"Hollow shell reduced from {report['source_triangles']} to {len(shell_collision.data.polygons)} triangles")
hit = shell_collision.ray_cast(Vector((0, -300, -80)), Vector((0, 1, 0)))
check(hit[0] and hit[1].y > 150, 'Doorway stays open into the hollow interior; the back wall still blocks')
addon.remove_generated(shell)
addon.delete_object(shell)

# A failed exporter must never replace an existing destination.
select(source)
source.f4ac.enabled = True
protected = OUT / 'protected.nif'
protected.write_bytes(b'PREVIOUS_DESTINATION')
saved_validate = addon.validate_nif
def reject_file(*args):
    raise ValueError('Injected validation failure')
addon.validate_nif = reject_file
try:
    addon.export_nif(source, bpy.context, str(protected))
    raise AssertionError('Expected validation failure')
except ValueError:
    check(protected.read_bytes() == b'PREVIOUS_DESTINATION', 'Failed validation preserves existing destination')
finally:
    addon.validate_nif = saved_validate
check(not list(OUT.glob('.f4ac-*')), 'Temporary export files are cleaned after failure')
check(set(bpy.data.objects) == {source, parent, *addon.generated_for(source)},
      'Temporary export objects are cleaned')

# Save a clean, usable example in local coordinates.
source.parent = None
source.matrix_world = Matrix.Identity(4)
bpy.data.objects.remove(parent, do_unlink=True)
source.name = 'CollisionDemo_Doorway'
select(source)
addon.rebuild(source, bpy.context)
addon.export_nif(source, bpy.context, str(OUT / 'collision-demo.nif'))
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / 'collision-demo.blend'))

report = {'blender': bpy.app.version_string, 'addon': addon.bl_info['version'],
          'exporter': io_scene_nifly.bl_info['version'], 'checks_passed': len(checks),
          'checks': checks, 'game_runtime_tested': False}
(OUT / 'test-report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
print('F4AC_TEST_RESULT=' + json.dumps(report))
