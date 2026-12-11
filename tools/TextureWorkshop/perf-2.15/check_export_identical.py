"""Full export_stack through 2.15.0 and the current add-on must write byte-identical game files."""
import importlib.util, sys, tempfile, time
from pathlib import Path
from types import SimpleNamespace
import bpy, bmesh
import numpy as np

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location('tw_old', HERE / 'original-2.15.0/texture_workshop/__init__.py',
                                              submodule_search_locations=[str(HERE / 'original-2.15.0/texture_workshop')])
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

s = bpy.context.scene.tw_fo4
s.output_folder = str(folder); s.resolution = '1024'


def run(module, name, sources):
    for o in bpy.context.selected_objects: o.select_set(False)
    bpy.context.view_layer.objects.active = wall; wall.select_set(True)
    for o in sources: o.select_set(True)
    s.asset_name = name
    t = time.perf_counter()
    bundle = module.export_stack(bpy.context, s, geometry_sources=sources or None, install=False)
    return bundle, time.perf_counter() - t


for label, sources in (('low only', []), ('high to low', [high])):
    a, ta = run(old_export, 'Same', sources)
    b, tb = run(fo4_export, 'Same', sources)
    files = lambda root: {p.relative_to(root).as_posix(): p for p in root.rglob('*') if p.suffix.lower() in {'.dds', '.bgsm', '.nif', '.png'}}
    fa, fb = files(a), files(b)
    same = fa.keys() == fb.keys() and all(fa[k].read_bytes() == fb[k].read_bytes() for k in fa)
    differ = [k for k in fa if k in fb and fa[k].read_bytes() != fb[k].read_bytes()]
    check(f'{label}: {len(fa)} game/source files byte-identical (old {ta:.2f}s, new {tb:.2f}s)', same, (sorted(set(fa) ^ set(fb)), differ))
sys.exit(0 if ok else 1)
