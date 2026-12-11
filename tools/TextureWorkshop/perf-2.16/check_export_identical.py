"""Full export_stack through 2.15.1 and the current add-on must write byte-identical game files.

Scenarios: painted layer stack (low only, high to low) and a shader-driven material whose
roughness is a non-grey colour, specular is computed, alpha is textured, glow is set, and a
Mix Shader with Transparent sits inside a node group; under both specular policies.
"""
import importlib.util, sys, tempfile, time
from pathlib import Path
from types import SimpleNamespace
import bpy, bmesh
import numpy as np

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location('tw_old', HERE / 'original-2.15.1/texture_workshop/__init__.py',
                                              submodule_search_locations=[str(HERE / 'original-2.15.1/texture_workshop')])
old = importlib.util.module_from_spec(spec); sys.modules['tw_old'] = old; spec.loader.exec_module(old)
from tw_old import fo4_export as old_export
import texture_workshop
from texture_workshop import fo4_export, material_paint, core
texture_workshop.register()
ok = True


def check(name, cond, detail=''):
    global ok; ok &= bool(cond); print(('PASS ' if cond else 'FAIL ') + name, '' if cond else detail, flush=True)


for o in list(bpy.data.objects): bpy.data.objects.remove(o)
folder = Path(tempfile.mkdtemp(prefix='tw-expcmp-'))
yy, xx = np.mgrid[0:256, 0:256] / 256
for i in range(2):
    for suffix, rgb in (('BaseColor', (.3 + .2 * i, .4, .2)), ('Normal_DX', (.5, .5, 1))):
        im = bpy.data.images.new('t', 256, 256); px = np.ones((256, 256, 4), np.float32); px[..., :3] = rgb
        if suffix == 'Normal_DX': px[..., 0] = .5 + .2 * np.sin(xx * 30)
        im.pixels.foreach_set(px.ravel()); im.update(); im.filepath_raw = str(folder / f'L{i}_{suffix}.png'); im.file_format = 'PNG'; im.save(); bpy.data.images.remove(im)
me = bpy.data.meshes.new('wall'); bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=60, y_segments=60, size=1.0)
for v in bm.verts: v.co.z = .03 * np.sin(v.co.x * 6)
bm.to_mesh(me); bm.free()
wall = bpy.data.objects.new('wall', me); bpy.context.scene.collection.objects.link(wall)
base = bpy.data.materials.new('Base'); base.use_nodes = True; me.materials.append(base)
for o in bpy.context.selected_objects: o.select_set(False)
bpy.context.view_layer.objects.active = wall; wall.select_set(True)
for i in range(2):
    item = SimpleNamespace(name=f'l{i}', source_folder='.', **{r: '' for r in core.ROLES})
    item.color = str(folder / f'L{i}_BaseColor.png'); item.normal_dx = str(folder / f'L{i}_Normal_DX.png')
    _, mask = material_paint.prepare(bpy.context, item, 'CUSTOM', 256)
    px = np.zeros((256, 256, 4), np.float32); px[..., 3] = 1; px[:, i * 128:(i + 1) * 128, :3] = 1
    mask.image.pixels.foreach_set(px.ravel()); mask.image.update()
bpy.ops.object.mode_set(mode='OBJECT')
hm = bpy.data.meshes.new('high'); bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=200, y_segments=200, size=1.0)
for v in bm.verts: v.co.z = .03 * np.sin(v.co.x * 6) + .004 * np.cos(v.co.y * 40)
bm.to_mesh(hm); bm.free()
high = bpy.data.objects.new('high', hm); bpy.context.scene.collection.objects.link(high)

# Shader-driven panel: every scalar channel comes from a different kind of socket.
pm = bpy.data.meshes.new('panel'); bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=24, y_segments=24, size=1.0)
bm.to_mesh(pm); bm.free(); pm.uv_layers.new(name='UVMap')
panel = bpy.data.objects.new('panel', pm); bpy.context.scene.collection.objects.link(panel)
mat = bpy.data.materials.new('Shader'); mat.use_nodes = True; pm.materials.append(mat); nt = mat.node_tree
group = bpy.data.node_groups.new('Surface', 'ShaderNodeTree'); group.interface.new_socket('Shader', in_out='OUTPUT', socket_type='NodeSocketShader')
g = group.nodes; out = g.new('NodeGroupOutput'); bsdf = g.new('ShaderNodeBsdfPrincipled'); noise = g.new('ShaderNodeTexNoise')
wave = g.new('ShaderNodeTexWave'); grad = g.new('ShaderNodeTexGradient'); math = g.new('ShaderNodeMath'); math.operation = 'MULTIPLY_ADD'
math.inputs[1].default_value = .7; math.inputs[2].default_value = .1
link = group.links.new
link(noise.outputs['Color'], bsdf.inputs['Roughness'])            # non-grey RGB into a float socket
link(wave.outputs['Fac'], math.inputs[0]); link(math.outputs[0], bsdf.inputs['Specular IOR Level'])
link(grad.outputs['Fac'], bsdf.inputs['Alpha']); link(wave.outputs['Color'], bsdf.inputs['Metallic'])
link(noise.outputs['Color'], bsdf.inputs['Base Color'])
bsdf.inputs['Emission Color'].default_value = (.9, .4, .1, 1); bsdf.inputs['Emission Strength'].default_value = .6
transparent = g.new('ShaderNodeBsdfTransparent'); mixer = g.new('ShaderNodeMixShader'); mixer.inputs[0].default_value = .25
link(bsdf.outputs[0], mixer.inputs[1]); link(transparent.outputs[0], mixer.inputs[2]); link(mixer.outputs[0], out.inputs[0])
holder = nt.nodes.new('ShaderNodeGroup'); holder.node_tree = group
material_output = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
for node in [n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED']: nt.nodes.remove(node)
nt.links.new(holder.outputs[0], material_output.inputs['Surface'])

s = bpy.context.scene.tw_fo4
s.output_folder = str(folder); s.resolution = '1024'


def run(module, target, name, sources):
    for o in bpy.context.selected_objects: o.select_set(False)
    bpy.context.view_layer.objects.active = target; target.select_set(True)
    for o in sources: o.select_set(True)
    s.asset_name = name
    t = time.perf_counter()
    bundle = module.export_stack(bpy.context, s, geometry_sources=sources or None, install=False)
    return bundle, time.perf_counter() - t


files = lambda root: {p.relative_to(root).as_posix(): p for p in root.rglob('*') if p.suffix.lower() in {'.dds', '.bgsm', '.nif', '.png'}}
for label, target, sources, policy in (('painted low only', wall, [], 'SPECULAR'), ('painted high to low', wall, [high], 'SPECULAR'),
                                       ('shader specular policy', panel, [], 'SPECULAR'), ('shader metalness policy', panel, [], 'METALNESS')):
    s.metal_policy = policy
    a, ta = run(old_export, target, 'Same', sources)
    b, tb = run(fo4_export, target, 'Same', sources)
    fa, fb = files(a), files(b)
    same = fa.keys() == fb.keys() and all(fa[k].read_bytes() == fb[k].read_bytes() for k in fa)
    differ = [k for k in fa if k in fb and fa[k].read_bytes() != fb[k].read_bytes()]
    check(f'{label}: {len(fa)} game/source files byte-identical (old {ta:.2f}s, new {tb:.2f}s)', same, (sorted(set(fa) ^ set(fb)), differ))
sys.exit(0 if ok else 1)
