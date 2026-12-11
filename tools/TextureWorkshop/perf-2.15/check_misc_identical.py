"""Projection geometry, layer stacks, map-control status and DDS encoding must equal 2.15.0."""
import importlib.util, sys, tempfile, time
from pathlib import Path
from types import SimpleNamespace
import bpy, bmesh
import numpy as np

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location('tw_old', HERE / 'original-2.15.0/texture_workshop/__init__.py',
                                              submodule_search_locations=[str(HERE / 'original-2.15.0/texture_workshop')])
old = importlib.util.module_from_spec(spec); sys.modules['tw_old'] = old; spec.loader.exec_module(old)
from tw_old import geometry_bake as old_geo, layers as old_layers, map_controls as old_mc, map_tools as old_tools
import texture_workshop
from texture_workshop import geometry_bake, layers, map_controls, map_tools, material_paint, core
texture_workshop.register()
ok = True
times = {}


def check(name, cond, detail=''):
    global ok; ok &= bool(cond); print(('PASS ' if cond else 'FAIL ') + name, '' if cond else detail, flush=True)


def timed(label, fn):
    t = time.perf_counter(); result = fn(); times[label] = round(time.perf_counter() - t, 4); return result


from mathutils import Matrix, Euler
for o in list(bpy.data.objects): bpy.data.objects.remove(o)
bpy.ops.mesh.primitive_monkey_add(); monkey = bpy.context.object
monkey.matrix_world = Matrix.LocRotScale((1, -2, .5), Euler((.4, .2, .9)), (1.3, .7, -1.1))
bpy.ops.mesh.primitive_uv_sphere_add(segments=200, ring_count=120); sphere = bpy.context.object  # tris + quads
sphere.matrix_world = Matrix.LocRotScale((.2, .1, 0), Euler((.1, .3, .2)), (2, 2, 1.5))
bpy.context.view_layer.update()
a = timed('world_geometry old', lambda: old_geo.world_geometry([monkey, sphere]))
b = timed('world_geometry new', lambda: geometry_bake.world_geometry([monkey, sphere]))
check('world_geometry vertices identical', [tuple(v) for v in a[0]] == [tuple(v) for v in b[0]])
check('world_geometry faces identical', [tuple(f) for f in a[1]] == [tuple(f) for f in b[1]])
check('distance estimate identical', old_geo.estimate_distance(monkey, [sphere]) == geometry_bake.estimate_distance(monkey, [sphere]))
scene = bpy.data.scenes.new('cage')
cages = [module.make_cage(scene, monkey, .037) for module in (old_geo, geometry_bake)]
co = [core.read_array(c.data.vertices, 'co', np.float32, 3) for c in cages]
check('projection cage identical', np.array_equal(co[0], co[1]) and cages[0].matrix_world == cages[1].matrix_world)

# Painted layer stack.
folder = Path(tempfile.mkdtemp(prefix='tw-misc-'))
def png(path, rgb):
    im = bpy.data.images.new(path.stem, 64, 64); px = np.ones((64, 64, 4), np.float32); px[..., :3] = rgb
    im.pixels.foreach_set(px.ravel()); im.update(); im.filepath_raw = str(path); im.file_format = 'PNG'; im.save(); bpy.data.images.remove(im)
for i in range(4):
    png(folder / f'L{i}_BaseColor.png', (.1 * i, .5, .3)); png(folder / f'L{i}_Normal_DX.png', (.5, .5, 1))
me = bpy.data.meshes.new('wall'); bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=20, y_segments=20, size=1); bm.to_mesh(me); bm.free()
wall = bpy.data.objects.new('wall', me); bpy.context.scene.collection.objects.link(wall)
me.materials.append(bpy.data.materials.new('Base'))
for o in bpy.context.selected_objects: o.select_set(False)
bpy.context.view_layer.objects.active = wall; wall.select_set(True)
for i in range(4):
    item = SimpleNamespace(name=f'l{i}', source_folder='.', **{r: '' for r in core.ROLES})
    item.color = str(folder / f'L{i}_BaseColor.png'); item.normal_dx = str(folder / f'L{i}_Normal_DX.png')
    material_paint.prepare(bpy.context, item, 'CUSTOM', 256)
mat = wall.active_material


def outcome(module, strict):
    try:
        output, entries, base = module.stack(mat, strict=strict)
        return ('ok', output.name if output else None, [sorted((k, n.name) for k, n in p.items()) for p in entries], base.node.name if base else None)
    except ValueError as error:
        return ('error', str(error))


def compare(label):
    for strict in (False, True):
        x, y = outcome(old_layers, strict), outcome(layers, strict)
        check(f'stack {label} strict={strict} identical ({x[0]})', x == y, (x, y))


compare('linear')
key = next(n['tw_material_key'] for n in mat.node_tree.nodes if n.get('tw_material_part') == 'mix')
mix = next(n for n in mat.node_tree.nodes if n.get('tw_material_part') == 'mix' and n['tw_material_key'] == key)
extra = mat.node_tree.nodes.new('ShaderNodeMath'); mat.node_tree.links.new(mix.outputs[0], extra.inputs[0])
compare('side link')
mat.node_tree.nodes.remove(extra)
cover = next(n for n in mat.node_tree.nodes if n.get('tw_material_part') == 'coverage' and n['tw_material_key'] == key)
link = next(l for l in mat.node_tree.links if l.from_node == cover)
mat.node_tree.links.remove(link)
compare('custom coverage link')
mat.node_tree.links.new(cover.outputs[0], mix.inputs[0])
stray = next(n for n in mat.node_tree.nodes if n.get('tw_material_part') == 'mix')
dup = mat.node_tree.nodes.new('ShaderNodeMixShader'); dup['tw_material_part'] = 'mix'; dup['tw_material_key'] = 'stray'
compare('stray mix outside stack')
mat.node_tree.nodes.remove(dup)
times['stack old'] = timed('stack old', lambda: [old_layers.stack(mat, strict=True) for _ in range(50)]) and times['stack old']
times['stack new'] = timed('stack new', lambda: [layers.stack(mat, strict=True) for _ in range(50)]) and times['stack new']

# Map-control status.
wall.tw_map_controls.diffuse_enabled = True
check('status identical when wired', old_mc.status(wall) == map_controls.status(wall), map_controls.status(wall))
tree = next(t for t, s in map_controls._shaders(mat))
logic = next(n for n in tree.nodes if n.get('tw_map_controls') == 'logic')
shader = next(n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED' and n.name == logic['tw_for'])
detour = tree.nodes.new('ShaderNodeMath'); tree.links.new(logic.outputs['Roughness'], detour.inputs[0]); tree.links.new(detour.outputs[0], shader.inputs['Roughness'])
check('status identical when bypassed', old_mc.status(wall) == map_controls.status(wall), (old_mc.status(wall), map_controls.status(wall)))
check('ensure rewires bypassed surface', map_controls.ensure_object(wall) == 1 and map_controls.status(wall)[0] == map_controls.status(wall)[1])
check('ensure is idempotent', map_controls.ensure_object(wall) == 0)
timed('status old', lambda: [old_mc.status(wall) for _ in range(50)]); timed('status new', lambda: [map_controls.status(wall) for _ in range(50)])

# DDS: parallel encodes write the same bytes as one-at-a-time encodes.
src = folder / 'dds'; src.mkdir()
rng = np.random.default_rng(3)
jobs = []
for name, fmt, color in (('x_d', 'BC7_UNORM_SRGB', True), ('x_n', 'BC5_UNORM', False), ('x_s', 'BC5_UNORM', False), ('x_g', 'BC7_UNORM_SRGB', True)):
    path = src / (name + '.png'); map_tools.save_png(rng.random((256, 256, 4)).astype(np.float32), path, color); jobs.append((path, fmt))
one, many = folder / 'one', folder / 'many'; one.mkdir(); many.mkdir()
sequential = timed('dds sequential old', lambda: [old_tools.dds(p, one, f) for p, f in jobs])
parallel = timed('dds parallel new', lambda: map_tools.dds_many([(p, many, f) for p, f in jobs]))
check('parallel DDS bytes identical', all(a.read_bytes() == b.read_bytes() for a, b in zip(sequential, parallel)) and [a.name for a in sequential] == [b.name for b in parallel])
try:
    map_tools.dds_many([(jobs[0][0], many, 'BC7_UNORM_SRGB'), (src / 'missing.png', many, 'BC7_UNORM_SRGB')]); check('failed encode reports an error', False)
except (ValueError, RuntimeError) as error:
    check('failed encode reports an error', True)
print('TIMES', times)
sys.exit(0 if ok else 1)
