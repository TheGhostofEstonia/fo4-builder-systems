"""Background Blender integration tests and an actual rendered demo."""
import hashlib
import json
import math
from pathlib import Path
import sys

import bpy
import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'test-output'
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))
import verdant_wrap as addon
addon.register()
checks = []


def check(value, message):
    assert value, message
    checks.append(message)


def select(obj):
    for other in bpy.context.selected_objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()


def digest(obj):
    values = [[round(c, 6) for c in v.co] for v in obj.data.vertices]
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def roles(obj):
    return {o[addon.TAG]: o for o in addon.generated(obj)}


bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bpy.ops.mesh.primitive_cube_add(size=2)
source = bpy.context.object
source.name = 'TestSurface'
source.scale = (1, 0.8, 1.5)
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
bevel = source.modifiers.new('Retained bevel', 'BEVEL')
bevel.width = 0.16
bevel.segments = 3
material = bpy.data.materials.new('OriginalMaterial')
material.diffuse_color = (0.28, 0.3, 0.26, 1)
source.data.materials.append(material)
before = digest(source)
matrix_before = source.matrix_world.copy()
mesh_before = source.data
source.verdant.enabled = True
layers = roles(source)
check(set(layers) == {'Vines', 'Leaves', 'Moss', 'Dirt'}, 'Checkbox builds vines, leaves, moss, and dirt')
check(all(o.type == 'MESH' and o.data.polygons for o in layers.values()), 'All generated layers contain mesh geometry')
check(before == digest(source) and source.data == mesh_before, 'Source mesh is preserved')
check(source.matrix_world == matrix_before and len(source.modifiers) == 1, 'Source transforms and modifiers are preserved')
check(source.data.materials[0] == material, 'Source material is preserved')
check(all(o.parent == source and o.hide_select for o in layers.values()), 'Generated layers follow the source and do not intercept selection')
check(bpy.context.object == source, 'Generation keeps the original active')

# Repeatable generation and no accumulating objects/materials.
signatures = {role: digest(obj) for role, obj in layers.items()}
counts = (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.materials))
addon.rebuild(source, bpy.context)
check(signatures == {role: digest(obj) for role, obj in roles(source).items()}, 'Same seed reproduces the same geometry')
check(counts == (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.materials)), 'Rebuild does not leak objects, meshes, or materials')
source.verdant.seed += 1
addon.rebuild(source, bpy.context)
check(signatures['Leaves'] != digest(roles(source)['Leaves']), 'Changing the seed changes the leaf arrangement')

# Check true surface projection using the centers of generated tube rings.
surface = addon.Surface(source, bpy.context)
vines = roles(source)['Vines']
radius = surface.size * source.verdant.stem_radius
distances = []
for start in range(0, len(vines.data.vertices), source.verdant.stem_sides * 17):
    group = vines.data.vertices[start:start + source.verdant.stem_sides]
    center = sum((vines.matrix_world @ v.co for v in group), Vector()) / len(group)
    distances.append(surface.tree.find_nearest(center)[3])
check(max(distances) < radius * 2.4, 'Vine tube centers follow the evaluated surface within the stem offset')
check(min(distances) > radius * 0.7, 'Vine tube centers are lifted off the surface')
surface.close()

# Leaves are closed solid geometry rather than one-sided transparent cards.
bm = bmesh.new()
bm.from_mesh(roles(source)['Leaves'].data)
check(all(e.is_manifold for e in bm.edges), 'Leaf meshes are closed and manifold')
bm.free()

for role in ('Moss', 'Dirt'):
    obj = roles(source)[role]
    check(addon.MASK in obj.data.attributes, role + ' has a surface eligibility attribute')
    nodes = obj.data.materials[0].node_tree.nodes
    check(any(n.type == 'BSDF_TRANSPARENT' for n in nodes), role + ' uses a patch mask rather than replacing the source material')
    vals = [v.value for v in obj.data.attributes[addon.MASK].data]
    check(all(0 <= v <= 1 for v in vals), role + ' eligibility values stay within zero and one')

# Toggle individual layers without damaging the original surface.
source.verdant.moss = False
check(set(roles(source)) == {'Vines', 'Leaves', 'Dirt'}, 'Moss can be disabled independently')
source.verdant.leaves = False
check(set(roles(source)) == {'Vines', 'Dirt'}, 'Leaves can be disabled independently')
source.verdant.moss = True
source.verdant.leaves = True
source.verdant.moss_coverage = 0
addon.rebuild(source, bpy.context)
check('Moss' not in roles(source), 'Zero coverage produces no moss layer')
source.verdant.moss_coverage = 0.68
addon.rebuild(source, bpy.context)

# Failed rebuild is transactional, with all prior generated layers retained.
previous = set(addon.generated(source))
source.scale.z = 0
bpy.context.view_layer.update()
try:
    addon.rebuild(source, bpy.context)
    raise AssertionError('Expected zero-scale refusal')
except ValueError:
    check(set(addon.generated(source)) == previous, 'Failed rebuild preserves prior generated layers')
source.scale.z = 1
bpy.context.view_layer.update()

# Ownership is pointer-based and does not collide after source duplication/rename.
source.name = 'RenamedSurface'
for o in addon.generated(source):
    o.name = 'Renamed_' + o[addon.TAG]
addon.rebuild(source, bpy.context)
check(len(addon.generated(source)) == 4, 'Renames do not leave duplicate layers')
duplicate = source.copy()
duplicate.data = source.data.copy()
bpy.context.scene.collection.objects.link(duplicate)
select(duplicate)
addon.rebuild(duplicate, bpy.context)
check(len(addon.generated(duplicate)) == 4 and len(addon.generated(source)) == 4,
      'Duplicated source receives independently owned layers')
duplicate.verdant.enabled = False
check(len(addon.generated(source)) == 4, 'Removing duplicated layers preserves the original layers')
addon.discard(duplicate)
select(source)

# Non-uniform negative scale and parent placement.
parent = bpy.data.objects.new('TransformParent', None)
bpy.context.scene.collection.objects.link(parent)
parent.location = (5, -3, 2)
parent.rotation_euler = (0.1, 0.2, 0.5)
source.parent = parent
source.scale = (-1.3, 0.75, 1.1)
bpy.context.view_layer.update()
addon.rebuild(source, bpy.context)
check(len(addon.generated(source)) == 4 and all(math.isfinite(c) for o in addon.generated(source) for v in o.data.vertices for c in v.co),
      'Mirrored and parented non-uniform transforms generate finite geometry')

# Save/reopen verifies checkbox and owner persistence.
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / 'test-state.blend'))
bpy.ops.wm.open_mainfile(filepath=str(OUT / 'test-state.blend'))
source = bpy.data.objects['RenamedSurface']
select(source)
check(source.verdant.enabled and len(addon.generated(source)) == 4, 'Settings and ownership survive save and reload')
source.verdant.enabled = False
check(not addon.generated(source) and source.data.materials[0].name == 'OriginalMaterial', 'Unchecking removes generated layers and preserves original material')

# An open, flat surface and a highly concave surface both produce useful geometry.
bpy.ops.mesh.primitive_plane_add(size=3)
plane = bpy.context.object
plane.verdant.enabled = True
check(bool(roles(plane).get('Vines')) and plane.verdant.enabled, 'Open flat mesh supports projected vines and surface layers')
plane.verdant.enabled = False
addon.discard(plane)
bpy.ops.mesh.primitive_torus_add(major_segments=48, minor_segments=16, major_radius=1.2, minor_radius=0.4)
torus = bpy.context.object
for polygon in torus.data.polygons:
    polygon.use_smooth = True
torus.verdant.enabled = True
check(len(addon.generated(torus)) == 4, 'Concave torus supports all four layers')
check(all(p.use_smooth for p in roles(torus)['Moss'].data.polygons), 'Weathering preserves smooth surface shading')
torus.verdant.enabled = False
addon.discard(torus)

# Coexistence with the previously delivered collision add-on.
collision_root = ROOT.parent / 'BlenderAutoCollision'
if collision_root.exists():
    sys.path.insert(0, str(collision_root))
    import fo4_auto_collision as collision_addon
    collision_addon.register()
    select(source)
    source.f4ac.enabled = True
    colliders = set(collision_addon.generated_for(source))
    source.verdant.enabled = True
    source.verdant.enabled = False
    check(set(collision_addon.generated_for(source)) == colliders and len(colliders) == 1,
          'Overgrowth generation and removal preserve Auto Collision objects')
    source.f4ac.enabled = False

# Build an architectural demo with a doorway and ledges.
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bm = bmesh.new()
for center, dimensions in [((-1.18, 0, 1.7), (0.85, 1.7, 3.4)),
                           ((1.18, 0, 1.7), (0.85, 1.7, 3.4)),
                           ((0, 0, 3.8), (3.75, 1.9, 0.8)),
                           ((0, 0, 4.35), (4.2, 2.2, 0.3)),
                           ((-1.18, 0, 0.2), (1.15, 2.0, 0.4)),
                           ((1.18, 0, 0.2), (1.15, 2.0, 0.4))]:
    for v in bmesh.ops.create_cube(bm, size=1)['verts']:
        v.co = Vector(center) + Vector(tuple(v.co[i] * dimensions[i] for i in range(3)))
mesh = bpy.data.meshes.new('ArchStone')
bm.to_mesh(mesh)
bm.free()
arch = bpy.data.objects.new('Overgrown_Stone_Arch', mesh)
bpy.context.scene.collection.objects.link(arch)
select(arch)
bevel = arch.modifiers.new('Soft masonry edges', 'BEVEL')
bevel.width = 0.06
bevel.segments = 3
stone = bpy.data.materials.new('Demo limestone')
stone.use_nodes = True
nodes, links = stone.node_tree.nodes, stone.node_tree.links
bsdf = nodes.get('Principled BSDF')
bsdf.inputs['Base Color'].default_value = (0.32, 0.3, 0.25, 1)
bsdf.inputs['Roughness'].default_value = 0.9
noise = nodes.new('ShaderNodeTexNoise')
noise.inputs['Scale'].default_value = 75
noise.inputs['Detail'].default_value = 3
bump = nodes.new('ShaderNodeBump')
bump.inputs['Distance'].default_value = 0.025
bump.inputs['Strength'].default_value = 0.4
links.new(noise.outputs['Fac'], bump.inputs['Height'])
links.new(bump.outputs[0], bsdf.inputs['Normal'])
arch.data.materials.append(stone)
arch.verdant.vine_count = 9
arch.verdant.turns = 1.8
arch.verdant.leaf_size = 0.045
arch.verdant.leaf_spacing = 0.027
arch.verdant.moss_coverage = 0.82
arch.verdant.enabled = True
check(len(roles(arch)) == 4, 'Architectural doorway demo generates all four layers')

# Art preview rendered by Blender itself, independent of synthetic image tools.
bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -0.04))
ground = bpy.context.object
ground.name = 'Preview_Ground'
floor = bpy.data.materials.new('Preview_Ground_Material')
floor.diffuse_color = (0.055, 0.063, 0.052, 1)
ground.data.materials.append(floor)
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.samples = 24
scene.cycles.use_denoising = True
scene.render.resolution_x = 1100
scene.render.resolution_y = 1000
scene.render.resolution_percentage = 100
scene.world.color = (0.18, 0.18, 0.18)
for name, location, power, size in [('Key', (1, -5, 8), 1500, 5), ('Fill', (-5, -1, 4), 850, 4), ('Rim', (1, 4, 7), 1800, 3)]:
    data = bpy.data.lights.new(name, 'AREA')
    data.energy = power
    data.shape = 'DISK'
    data.size = size
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector((0, 0, 2)) - obj.location).to_track_quat('-Z', 'Y').to_euler()
camdata = bpy.data.cameras.new('PreviewCamera')
camera = bpy.data.objects.new('PreviewCamera', camdata)
scene.collection.objects.link(camera)
camera.location = (7.6, -10, 6.9)
camera.rotation_euler = (Vector((0, 0, 2.2)) - camera.location).to_track_quat('-Z', 'Y').to_euler()
camdata.type = 'ORTHO'
camdata.ortho_scale = 6.5
scene.camera = camera
select(arch)
scene.render.filepath = str(OUT / 'verdant-preview.png')
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / 'verdant-demo.blend'))
bpy.ops.render.render(write_still=True)
check((OUT / 'verdant-preview.png').is_file(), 'Blender renders the actual generated demo')
report = {'blender': bpy.app.version_string, 'version': addon.bl_info['version'], 'checks_passed': len(checks),
          'checks': checks, 'game_export_tested': False,
          'demo_geometry': {role: {'vertices': len(obj.data.vertices), 'faces': len(obj.data.polygons)}
                            for role, obj in roles(arch).items()}}
(OUT / 'test-report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
print('VERDANT_TEST_RESULT=' + json.dumps(report))
