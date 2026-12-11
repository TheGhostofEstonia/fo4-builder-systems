"""Mask optimise / save / restore through 2.15.1 and the current add-on must leave identical data.

Clean packed masks take the no-reencode backup path; a mask with unsaved strokes (dirty) takes
the encode path. Compared: every mask's size, pixels and keys, every backup's pixels, mute
states, after optimising, after saving and reloading, and after restoring.
"""
import importlib.util, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
import bpy, bmesh
import numpy as np

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location('tw_old', HERE / 'original-2.15.1/texture_workshop/__init__.py',
                                              submodule_search_locations=[str(HERE / 'original-2.15.1/texture_workshop')])
old = importlib.util.module_from_spec(spec); sys.modules['tw_old'] = old; spec.loader.exec_module(old)
from tw_old import mask_memory as old_memory
import texture_workshop
from texture_workshop import mask_memory, material_paint, core
texture_workshop.register()
ok = True


def check(name, cond, detail=''):
    global ok; ok &= bool(cond); print(('PASS ' if cond else 'FAIL ') + name, '' if cond else detail, flush=True)


folder = Path(tempfile.mkdtemp(prefix='tw-maskcmp-'))
for o in list(bpy.data.objects): bpy.data.objects.remove(o)
for i in range(5):
    im = bpy.data.images.new('t', 64, 64); px = np.ones((64, 64, 4), np.float32); px[..., :3] = (.2 * i, .5, .3)
    im.pixels.foreach_set(px.ravel()); im.update(); im.filepath_raw = str(folder / f'L{i}_BaseColor.png'); im.file_format = 'PNG'; im.save(); bpy.data.images.remove(im)
me = bpy.data.meshes.new('wall'); bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=40, y_segments=40, size=1.0); bm.to_mesh(me); bm.free()
wall = bpy.data.objects.new('wall', me); bpy.context.scene.collection.objects.link(wall)
me.materials.append(bpy.data.materials.new('Base'))
for o in bpy.context.selected_objects: o.select_set(False)
bpy.context.view_layer.objects.active = wall; wall.select_set(True)
masks = []
for i in range(5):
    item = SimpleNamespace(name=f'l{i}', source_folder='.', **{r: '' for r in core.ROLES}); item.color = str(folder / f'L{i}_BaseColor.png')
    masks.append(material_paint.prepare(bpy.context, item, 'CUSTOM', 1024)[1].image)
bpy.ops.object.mode_set(mode='OBJECT')
yy, xx = np.mgrid[0:1024, 0:1024] / 1024
shapes = [np.zeros((1024, 1024)), np.ones((1024, 1024)), (xx < .4).astype(float), .5 + .5 * np.sin(xx * 9) * np.cos(yy * 7), (yy > .7) * .6]
for i, (image, value) in enumerate(zip(masks, shapes)):
    px = np.ones((1024, 1024, 4), np.float32); px[..., :3] = value[..., None]
    image.pixels.foreach_set(px.ravel()); image.update()
    if i != 3: image.pack()            # mask 3 keeps unsaved strokes: dirty, stale packed bytes
check('fixture: clean and dirty masks', [im.is_dirty for im in masks] == [False, False, False, True, False], [im.is_dirty for im in masks])
source = folder / 'scene.blend'; bpy.ops.wm.save_as_mainfile(filepath=str(source), copy=True)


def pixels(image):
    w, h = image.size; px = np.empty(w * h * 4, np.float32); image.pixels.foreach_get(px); return px


def state():
    images = sorted((im for im in bpy.data.images if im.get('tw_material_mask') or im.get(mask_memory.BACKUP_TAG)), key=lambda im: im.name)
    mutes = sorted((m.name, n.name, n.mute, bool(n.get(mask_memory.MUTED_KEY))) for m in bpy.data.materials if m.node_tree for n in m.node_tree.nodes if n.type == 'MIX_SHADER')
    return [(im.name, tuple(im.size), sorted((k, str(im[k])) for k in im.keys()), im.use_fake_user, bool(im.packed_file), pixels(im)) for im in images], mutes


def same(a, b):
    (ia, ma), (ib, mb) = a, b
    return ma == mb and len(ia) == len(ib) and all(x[:5] == y[:5] and np.array_equal(x[5], y[5]) for x, y in zip(ia, ib))


def run(module):
    bpy.ops.wm.open_mainfile(filepath=str(source))
    texture_workshop.register() if not hasattr(bpy.types.Scene, 'tw_settings') else None
    for o in bpy.context.selected_objects: o.select_set(False)
    obj = bpy.data.objects['wall']; bpy.context.view_layer.objects.active = obj; obj.select_set(True)
    dirty = bpy.data.images[masks_names[3]]
    px = np.ones((1024, 1024, 4), np.float32); px[..., :3] = shapes[3][..., None]; dirty.pixels.foreach_set(px.ravel()); dirty.update()
    before = {n: pixels(bpy.data.images[n]) for n in masks_names}
    stats = module.optimize(bpy.context, 'SCENE', 1.0, 32, True, True)
    optimised = state()
    saved = folder / f'{module.__name__}.blend'; bpy.ops.wm.save_as_mainfile(filepath=str(saved)); bpy.ops.wm.open_mainfile(filepath=str(saved))
    reloaded = state()
    for name in masks_names: module.restore(bpy.data.images[name])
    restored = state()
    exact = all(np.array_equal(pixels(bpy.data.images[n]), before[n]) for n in masks_names)
    return stats, optimised, reloaded, restored, exact


masks_names = [im.name for im in masks]
a, b = run(old_memory), run(mask_memory)
check(f'optimise stats identical {b[0]}', a[0] == b[0], (a[0], b[0]))
for index, label in ((1, 'after optimise'), (2, 'after save + reload'), (3, 'after restore')):
    check(f'masks, backups and mutes identical {label} ({len(b[index][0])} images)', same(a[index], b[index]),
          [(x[0], y[0], x[1:5], y[1:5]) for x, y in zip(a[index][0], b[index][0]) if x[:5] != y[:5] or not np.array_equal(x[5], y[5])][:4])
check('restore returns every mask to its exact painted pixels', a[4] and b[4], (a[4], b[4]))
sys.exit(0 if ok else 1)
