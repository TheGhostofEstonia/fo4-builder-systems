"""Roots/branches integration checks and a rendered example in real Blender."""
import hashlib
import json
import math
from pathlib import Path
import sys
import bpy
import bmesh
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'test-output'
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))
import verdant_wrap as addon
addon.register()
checks = []


def check(value, description):
    assert value, description
    checks.append(description)


def layers(source):
    return {o[addon.TAG]: o for o in addon.generated(source)}


def signature(obj):
    return hashlib.sha256(repr([tuple(round(c, 6) for c in v.co) for v in obj.data.vertices]).encode()).hexdigest()


def select(obj):
    for other in bpy.context.selected_objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()


bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bpy.ops.mesh.primitive_cube_add(size=2)
source = bpy.context.object
source.name = 'WoodySource'
before = signature(source)
check(not source.verdant.roots and not source.verdant.branches, 'Roots and branches default off for existing scenes')
source.verdant.vines = False
source.verdant.moss = False
source.verdant.dirt = False
source.verdant.leaves = False
source.verdant.roots = True
source.verdant.enabled = True
check(set(layers(source)) == {'Roots'}, 'Roots generate independently of vines and weathering')
roots = layers(source)['Roots']
surface = addon.Surface(source, bpy.context)
from mathutils import Vector
ring = [v.co for v in roots.data.vertices[:source.verdant.woody_sides]]
center = sum(ring, Vector()) / len(ring)
check(surface.tree.find_nearest(center)[3] < surface.size * source.verdant.root_radius,
      'Root starts attach to the source instead of floating off the surface')
surface.close()
check(roots.get('verdant_path_count', 0) >= source.verdant.root_count, 'Roots generate multiple tapered paths and forks')
root_hash = signature(roots)
addon.rebuild(source, bpy.context)
check(signature(layers(source)['Roots']) == root_hash, 'Root geometry is deterministic for the same seed')
check(before == signature(source), 'Root generation preserves the source mesh')
root_count = len(layers(source)['Roots'].data.vertices)
source.verdant.root_forks = 0
addon.rebuild(source, bpy.context)
check(len(layers(source)['Roots'].data.vertices) < root_count, 'Root fork setting changes generated complexity')
source.verdant.root_forks = 2
source.verdant.roots = False
source.verdant.branches = True
check(set(layers(source)) == {'Branches'}, 'Branches generate independently with leaves disabled')
branches = layers(source)['Branches']
check(branches.get('verdant_path_count', 0) > source.verdant.branch_count, 'Branch forks produce secondary limbs')
branch_hash = signature(branches)
addon.rebuild(source, bpy.context)
check(signature(layers(source)['Branches']) == branch_hash, 'Branch geometry is deterministic for the same seed')
source.verdant.leaves = True
check(set(layers(source)) == {'Branches', 'Leaves'}, 'Branches can generate leaves without vines')
source.verdant.branch_leaves = False
addon.rebuild(source, bpy.context)
check(set(layers(source)) == {'Branches'}, 'Branch leaf option works independently')
source.verdant.branch_leaves = True
source.verdant.roots = True
check(set(layers(source)) == {'Roots', 'Branches', 'Leaves'}, 'Roots and leafy branches generate together')

for role in ('Roots', 'Branches'):
    obj = layers(source)[role]
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    check(bool(bm.faces) and all(e.is_manifold for e in bm.edges), role + ' consists of closed capped tube components')
    check(all(f.calc_area() > 1e-12 for f in bm.faces), role + ' has no zero-area faces')
    bm.verts.ensure_lookup_table()
    component, frontier = set(), [bm.verts[0]]
    while frontier:
        vertex = frontier.pop()
        if vertex not in component:
            component.add(vertex)
            frontier.extend(edge.other_vert(vertex) for edge in vertex.link_edges)
    first_end = max(v.index for v in component) + 1
    bm.free()
    uv = obj.data.uv_layers.active
    check(uv is not None and len(uv.data) == len(obj.data.loops), role + ' has cylindrical texture UVs')
    # Each ring stores its center and radius; the final ring is narrower than the first.
    n = source.verdant.woody_sides
    first = [v.co for v in obj.data.vertices[:n]]
    last = [v.co for v in obj.data.vertices[first_end - n:first_end]]
    check((last[0] - last[n // 2]).length < (first[0] - first[n // 2]).length,
          role + ' tapers toward its first path tip')
    original_mesh = obj.data
    material = bpy.data.materials.new('User_' + role)
    setattr(source.verdant, addon.APPEARANCE[role][0], material)
    check(obj.data.materials[0] == material and obj.data == original_mesh, role + ' supports live material swaps without rebuilding')
    image = bpy.data.images.new('Image_' + role, width=4, height=4)
    setattr(source.verdant, addon.APPEARANCE[role][1], image)
    check(obj.data.materials[0].node_tree.nodes['Verdant Base Color Image'].image == image,
          role + ' supports live image overrides')

hashes = {role: signature(obj) for role, obj in layers(source).items()}
source.verdant.seed += 1
addon.rebuild(source, bpy.context)
check(all(signature(layers(source)[role]) != hashes[role] for role in ('Roots', 'Branches')),
      'Changing the seed changes both woody layers')
counts = (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.materials))
addon.rebuild(source, bpy.context)
check(counts == (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.materials)),
      'Woody rebuilds do not accumulate objects, meshes, or private materials')
old = set(addon.generated(source))
source.scale.z = 0
bpy.context.view_layer.update()
try:
    addon.rebuild(source, bpy.context)
    raise AssertionError('Expected zero scale failure')
except ValueError:
    check(set(addon.generated(source)) == old, 'Failed woody rebuild retains prior layers')
source.scale = (-1.2, 0.75, 1.3)
source.rotation_euler = (0.2, 0.1, 0.5)
bpy.context.view_layer.update()
addon.rebuild(source, bpy.context)
check(all(math.isfinite(c) for o in addon.generated(source) for v in o.data.vertices for c in v.co),
      'Roots and branches support mirrored rotated non-uniform transforms')
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / 'woody-test-state.blend'))
bpy.ops.wm.open_mainfile(filepath=str(OUT / 'woody-test-state.blend'))
source = bpy.data.objects['WoodySource']
select(source)
check(source.verdant.roots and source.verdant.branches and len(addon.generated(source)) == 3,
      'Woody settings and ownership survive save and reopen')
check(source.verdant.root_material.name == 'User_Roots' and source.verdant.branch_material.name == 'User_Branches',
      'Root and branch material choices survive save and reopen')
source.verdant.roots = False
check('Roots' not in layers(source) and 'Branches' in layers(source), 'Roots can be removed while branches remain')
source.verdant.enabled = False
check(not addon.generated(source), 'Master checkbox removes all woody layers')

# Flat/open inputs: no artificial requirement for a watertight source.
bpy.ops.mesh.primitive_plane_add(size=3)
plane = bpy.context.object
plane.verdant.vines = False
plane.verdant.moss = False
plane.verdant.dirt = False
plane.verdant.leaves = False
plane.verdant.roots = True
plane.verdant.branches = True
plane.verdant.enabled = True
check(set(layers(plane)) == {'Roots', 'Branches'}, 'Flat open meshes support roots and branches')
plane.verdant.woody_variation = 0
plane.verdant.leaves = True
addon.rebuild(plane, bpy.context)
bm = bmesh.new()
bm.from_mesh(layers(plane)['Leaves'].data)
check(all(face.calc_area() > 1e-12 for face in bm.faces), 'Straight vertical branches produce usable leaves with variation disabled')
bm.free()
plane.verdant.enabled = False

# Keep the prior architecture example and create a new combined visual example.
demo = OUT / 'verdant-demo.blend'
if demo.exists():
    bpy.ops.wm.open_mainfile(filepath=str(demo))
    source = bpy.data.objects['Overgrown_Stone_Arch']
    select(source)
    key = source.as_pointer()
    addon._busy.add(key)
    try:
        source.verdant.roots = True
        source.verdant.branches = True
        source.verdant.root_count = 7
        source.verdant.root_radius = 0.013
        source.verdant.branch_count = 4
        source.verdant.branch_radius = 0.010
        source.verdant.branch_length = 0.32
    finally:
        addon._busy.discard(key)
    addon.rebuild(source, bpy.context)
    check(set(layers(source)) == {'Vines', 'Leaves', 'Roots', 'Branches', 'Moss', 'Dirt'},
          'Architectural demo supports all six generated layers together')
    bpy.context.scene.camera.data.ortho_scale = 10.0
    bpy.context.scene.render.filepath = str(OUT / 'roots-branches-preview.png')
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / 'roots-branches-demo.blend'))
    # An uncluttered second example makes the woody growth clearly inspectable.
    source.verdant.enabled = False
    source.hide_render = True
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.7, depth=3.5, location=(0, 0, 1.75))
    source = bpy.context.object
    source.name = 'Roots_and_Branches_Detail'
    source.data.materials.append(bpy.data.materials['Demo limestone'])
    source.verdant.vines = False
    source.verdant.moss = False
    source.verdant.dirt = False
    source.verdant.roots = True
    source.verdant.branches = True
    source.verdant.root_radius = 0.018
    source.verdant.root_length = 0.9
    source.verdant.branch_radius = 0.014
    source.verdant.branch_length = 0.5
    source.verdant.branch_count = 7
    source.verdant.leaf_spacing = 0.09
    source.verdant.leaf_size = 0.06
    source.verdant.enabled = True
    for polygon in source.data.polygons:
        polygon.use_smooth = True
    bpy.context.scene.camera.data.ortho_scale = 9.3
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / 'roots-branches-detail.blend'))
    bpy.ops.render.render(write_still=True)
    check((OUT / 'roots-branches-preview.png').is_file(), 'Blender renders the real roots and branches example')

report = {'blender': bpy.app.version_string, 'version': addon.bl_info['version'],
          'checks_passed': len(checks), 'checks': checks, 'game_export_tested': False}
(OUT / 'woody-report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
print('VERDANT_WOODY_RESULT=' + json.dumps(report))
