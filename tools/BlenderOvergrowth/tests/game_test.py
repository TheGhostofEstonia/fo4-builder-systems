"""Fallout 4 output: game mode budget, leaf cards, bake, BGSM, LOD chain and NIF export.

Run with Blender --background --factory-startup --python-exit-code 1 --python this_file.
Needs the Auto Collision folder beside this project (it carries the isolated PyNifly 29.1).
"""
import json
from pathlib import Path
import shutil
import sys

import bpy
import bmesh
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'test-output'
OUT.mkdir(exist_ok=True)
COLLISION = next(p for p in (ROOT.parent / 'BlenderAutoCollision', ROOT.parent / 'bac') if p.is_dir())
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(COLLISION))
sys.path.insert(0, str(COLLISION / 'reference' / 'pynifly-29.1.0'))
import io_scene_nifly
import fo4_auto_collision
import verdant_wrap as addon
from verdant_wrap import game
io_scene_nifly.register()
fo4_auto_collision.register()
addon.register()
from io_scene_nifly.pyn import pynifly, bhk_autounpack
checks = []


def check(value, message):
    assert value, message
    checks.append(message)


def select(obj):
    for other in bpy.context.selected_objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def layers(obj):
    return {o[addon.TAG]: o for o in addon.generated(obj)}


# A stone arch: three closed boxes, 2 m doorway, in NIF units.
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
bm = bmesh.new()
for center, size in [((-90, 0, 100), (20, 40, 200)), ((90, 0, 100), (20, 40, 200)), ((0, 0, 210), (200, 40, 20))]:
    for v in bmesh.ops.create_cube(bm, size=1)['verts']:
        v.co = Vector(center) + Vector(v.co[i] * size[i] for i in range(3))
bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=3, use_grid_fill=True)
mesh = bpy.data.meshes.new('ArchMesh')
bm.to_mesh(mesh)
bm.free()
arch = bpy.data.objects.new('GameArch', mesh)
bpy.context.scene.collection.objects.link(arch)
stone = bpy.data.materials.new('Stone')
stone.use_nodes = True
stone.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.35, 0.33, 0.3, 1)
arch.data.materials.append(stone)
select(arch)

# Authoring mode first, for comparison.
s = arch.verdant
s.vine_count = 8
s.enabled = True
authoring = sum(game.triangles(o) for r, o in layers(arch).items() if r in game.FOLIAGE_ROLES)

# Game output: cards, atlas, budget.
s.game_triangle_budget = 3000
s.game_output = True
found = layers(arch)
foliage = [found[r] for r in game.FOLIAGE_ROLES if r in found]
tris = sum(game.triangles(o) for o in foliage)
check(tris <= 3000 < authoring, f'Game foliage {tris} triangles fits the 3000 budget (authoring mode: {authoring})')
leaves = found['Leaves']
check(all(len(p.vertices) == 4 for p in leaves.data.polygons) and len(leaves.data.vertices) == 4 * len(leaves.data.polygons),
      'Game leaves are separate quad cards')
materials = {o.data.materials[0] for o in foliage}
check(len(materials) == 1 and next(iter(materials)).get('verdant_atlas'), 'All game foliage shares one atlas material')
stem_uvs = [tuple(d.uv) for d in found['Vines'].data.uv_layers.active.data]
check(all(game.BARK_U[0] - 1e-6 <= u <= game.BARK_U[1] + 1e-6 for u, _ in stem_uvs), 'Stem UVs sit in the atlas bark strip')
leaf_uvs = [tuple(d.uv) for d in leaves.data.uv_layers.active.data]
check(all(0 <= u <= 0.5 and 0 <= v <= 1 for u, v in leaf_uvs), 'Leaf UVs sit in the atlas leaf half')
check('Game foliage' in s.status, 'Status reports the game triangle count')

# BGSM layout: the writer reproduces vanilla bytes exactly when given vanilla values.
for reference in sorted((ROOT.parent.parent / 'ref').glob('*.BGSM')) if (ROOT.parent.parent / 'ref').is_dir() else []:
    raw = reference.read_bytes()
    check(game.write_bgsm(game.read_bgsm(raw)) == raw, f'BGSM writer is byte-identical to vanilla {reference.name}')

# Bake and export into a disposable Data-like folder.
data = OUT / 'game-data'
shutil.rmtree(data, ignore_errors=True)
data.mkdir()
s.game_folder = str(data)
s.game_name = 'VerdantArch'
s.bake_size = '512'
addon.bake_game(arch, bpy.context)
for kind in 'dns':
    path = data / f'Textures/Verdant/VerdantArch_{kind}.png'
    check(path.exists() and path.stat().st_size > 0, f'Bake wrote {path.name}')
base = layers(arch)['GameBase']
uv = base.data.uv_layers
check(len(uv) == 1, 'Game base has exactly one (new) UV map')
image = bpy.data.images.load(str(data / 'Textures/Verdant/VerdantArch_d.png'))
import numpy
px = numpy.empty(len(image.pixels), numpy.float32)
image.pixels.foreach_get(px)
px = px.reshape(-1, 4)
greenish = numpy.mean((px[:, 1] > px[:, 0] * 1.15) & (px[:, 3] > 0.5))
check(0.02 < greenish < 0.95, f'Baked diffuse shows moss over stone ({greenish:.0%} of pixels greener than red)')

arch.f4ac.enabled = True
report = addon.export_game(arch, bpy.context)
main = data / 'Meshes/Verdant/VerdantArch.nif'
check(main.exists(), 'Main NIF written')
nif = pynifly.NifFile(str(main))
check(nif.rootNode.blockname == 'BSFadeNode', 'Main NIF keeps the Auto Collision BSFadeNode root')
check(any(e.blockname == 'BSXFlags' and int(e.flags) & 2 for e in nif.rootNode.extra_data()), 'Main NIF keeps Havok BSX flags')
shapes = {sh.name: sh for sh in nif.shapes}
foliage_shape = shapes['VerdantArch_Foliage']
base_shape = next(sh for name, sh in shapes.items() if name != 'VerdantArch_Foliage')
check(foliage_shape.has_alpha_property and foliage_shape.alpha_property.properties.flags == game.NIF_ALPHA_FLAGS
      and foliage_shape.alpha_property.properties.threshold == 128, 'Foliage shape is alpha tested like vanilla foliage')
check(foliage_shape.shader.name == 'Materials\\Verdant\\VerdantArch_Foliage.bgsm'
      and base_shape.shader.name == 'Materials\\Verdant\\VerdantArch.bgsm', 'Shapes point at their BGSM files')


def texture_key(path):
    """Texture path as PyNifly may return it: case, slash style and a leading Textures/ ignored."""
    path = (path or '').replace('\\', '/').lower().lstrip('/')
    return path[len('textures/'):] if path.startswith('textures/') else path


check(texture_key(foliage_shape.textures.get('Diffuse')) == texture_key('Textures\\Verdant\\VerdantArch_Foliage_d.dds'),
      f"Foliage texture set uses DDS paths ({foliage_shape.textures.get('Diffuse')})")
print('BASE TEXTURES', base_shape.textures)
check(texture_key(base_shape.textures.get('Diffuse')) == texture_key('Textures\\Verdant\\VerdantArch_d.dds'),
      f"Base texture set uses DDS paths ({base_shape.textures.get('Diffuse')})")
nodes = list(nif.nodes.values()) + list(nif.shapes)
collisions = [n.collision_object for n in nodes if getattr(n, 'collision_object', None)]
parsed = bhk_autounpack.parse_bytes(collisions[0].physics_system.data)
check(len(collisions) == 1 and parsed[0].shape_type == 'compressed_mesh', 'One compressed-mesh collision')
check(len(parsed[0].faces) == arch.f4ac.triangles, f'Collision is the arch only ({len(parsed[0].faces)} triangles, no foliage)')
for name in ('VerdantArch.bgsm', 'VerdantArch_Foliage.bgsm'):
    values = game.read_bgsm((data / 'Materials/Verdant' / name).read_bytes())
    if 'Foliage' in name:
        check(values['alpha_test'] and values['two_sided'] and values['alpha_test_ref'] == 128,
              'Foliage BGSM: alpha test 128, two-sided')
    else:
        check(not values['alpha_test'] and not values['two_sided'] and values['diffuse'] == 'Verdant/VerdantArch_d.dds',
              'Base BGSM: opaque, single-sided, Textures-relative DDS path')
full = sum(v['triangles'] for v in report['nifs']['Meshes/Verdant/VerdantArch.nif']['shapes'].values())
lods = [sum(v['triangles'] for v in report['nifs'][f'Meshes/LOD/Verdant/VerdantArch_lod_{i}.nif']['shapes'].values())
        for i in range(2)]
check(full > lods[0] > lods[1] > 0, f'LOD chain shrinks: {full} > {lods[0]} > {lods[1]} triangles')
check(0.25 < lods[0] / full < 0.6 and lods[1] / full < 0.25, f'LOD ratios near 40% and 10% ({lods[0] / full:.0%}, {lods[1] / full:.0%})')
check(not any(report['nifs'][f'Meshes/LOD/Verdant/VerdantArch_lod_{i}.nif']['collision'] for i in range(2)),
      'LOD NIFs carry no collision')
check(arch.data.materials[0] == stone and len(layers(arch)['GameBase'].data.materials) == 1,
      'Export leaves source and game base materials as they were')

# A failed validation must leave the previously exported NIFs byte-identical, with no temp files left.
nif.close()
previous = {p: p.read_bytes() for p in data.rglob('*.nif')}
real_validate = game.validate


def failing_validate(*args, **kwargs):
    raise ValueError('forced validation failure')


game.validate = failing_validate
try:
    addon.export_game(arch, bpy.context)
    check(False, 'Forced validation failure aborts the export')
except ValueError as exc:
    check('forced validation failure' in str(exc), 'Forced validation failure aborts the export')
finally:
    game.validate = real_validate
check(all(p.read_bytes() == b for p, b in previous.items()) and set(data.rglob('*.nif')) == set(previous),
      f'Failed validation leaves the previous NIFs byte-identical ({len(previous)} files)')
check(not list(data.rglob('.verdant-*')), 'Failed export leaves no temporary NIFs')

# Preview render: game foliage over the baked base (source and authoring layers hidden).
for obj in bpy.data.objects:
    obj.hide_render = obj.type == 'MESH' and obj.get(addon.TAG) not in (*game.FOLIAGE_ROLES, 'GameBase')
camera = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
bpy.context.scene.collection.objects.link(camera)
camera.location = (300, -520, 260)
aim = bpy.data.objects.new('Aim', None)
aim.location = (0, 0, 115)
bpy.context.scene.collection.objects.link(aim)
track = camera.constraints.new('TRACK_TO')
track.target = aim
bpy.context.scene.camera = camera
sun = bpy.data.objects.new('Sun', bpy.data.lights.new('Sun', 'SUN'))
sun.rotation_euler = (0.7, 0.2, 0.5)
bpy.context.scene.collection.objects.link(sun)
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.samples = 24
scene.render.resolution_x, scene.render.resolution_y = 640, 480
scene.render.filepath = str(OUT / 'game-preview.png')
bpy.ops.render.render(write_still=True)
check((OUT / 'game-preview.png').stat().st_size > 0, 'Rendered a preview of the game asset')

result = {'blender': bpy.app.version_string, 'addon': addon.bl_info['version'], 'checks_passed': len(checks),
          'checks': checks, 'report': report, 'game_runtime_tested': False}
(OUT / 'game-report.json').write_text(json.dumps(result, indent=2), encoding='utf8')
print('VERDANT_GAME_RESULT=' + json.dumps({k: result[k] for k in ('checks_passed', 'game_runtime_tested')}))
