"""Headless checks for Texture Workshop 2.13.2: optimiser backups of deleted masks are dropped on save.

Run: blender -b --factory-startup --python test_orphan_backups.py   (uses the installed add-on; writes test_orphan_backups.json)
"""
import json, sys, tempfile, traceback
from pathlib import Path
import bpy, bmesh
import numpy as np

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'test_orphan_backups.json'
sys.path.insert(0, str(Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons'))
results = []


def check(name, cond, detail=''):
    results.append({'test': name, 'pass': bool(cond), 'detail': str(detail)})


def fill(image, values):
    rgba = np.ones((*values.shape, 4), np.float32); rgba[..., :3] = values[..., None]
    image.pixels.foreach_set(rgba.ravel()); image.update(); image.pack()


def pixels(image):
    w, h = image.size
    px = np.empty(w * h * 4, np.float32); image.pixels.foreach_get(px)
    return px


def painted_plane(name, value):
    """1 m plane with one Workshop layer whose 1K mask holds a smooth gradient (optimised, so backed up)."""
    me = bpy.data.meshes.new(name); bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=8, y_segments=8, size=0.5)
    bm.to_mesh(me); bm.free()
    obj = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(obj)
    mat = bpy.data.materials.new(name + ' base'); mat.use_nodes = True; me.materials.append(mat)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = obj; obj.select_set(True)
    uv = paint_uv.prepare_for_paint(bpy.context, obj)
    mat = core.owned_material(obj)
    material_paint.add_layer(obj, mat, {'color': SRC}, uv, 'test-' + name, name, 1024)
    mask = material_paint.nodes_for(mat, 'test-' + name)['mask'].image
    y, x = np.mgrid[0:1024, 0:1024] / 1024.0
    fill(mask, (value + 0.2 * np.sin(x * 3.1) * np.cos(y * 1.6)).astype(np.float32))
    return obj, mat, mask


def backups():
    return sorted(im.name for im in bpy.data.images if im.get(mask_memory.BACKUP_TAG))


try:
    import texture_workshop
    from texture_workshop import mask_memory, material_paint, paint_uv, core
    if not hasattr(bpy.types.Scene, 'tw_fo4'):
        texture_workshop.register()
    check('addon version 2.13.2', tuple(texture_workshop.bl_info['version']) >= (2, 13, 2), texture_workshop.bl_info['version'])
    name = mask_memory.drop_orphan_backups_on_save.__name__
    count = lambda: sum(getattr(h, '__name__', '') == name for h in bpy.app.handlers.save_pre)
    check('save handler registered once', count() == 1, count())
    mask_memory.unregister(); mask_memory.register()
    check('re-registering keeps one handler', count() == 1, count())
    check('handler survives file loads', hasattr(mask_memory.drop_orphan_backups_on_save, '_bpy_persistent'))

    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    SRC = bpy.data.images.new('src color', 64, 64); SRC.pack()
    keep_obj, keep_mat, keep_mask = painted_plane('keep', 0.5)
    gone_obj, gone_mat, gone_mask = painted_plane('gone', 0.3)
    original = pixels(keep_mask).copy()
    mask_memory.optimize(bpy.context, 'SCENE', 1.0, 32, True, True)
    keep_backup = keep_mask.get(mask_memory.BACKUP_KEY)
    gone_backup = gone_mask.get(mask_memory.BACKUP_KEY)
    check('both masks optimised with backups', keep_mask.size[0] < 1024 and gone_mask.size[0] < 1024
          and keep_backup in backups() and gone_backup in backups(), (tuple(keep_mask.size), tuple(gone_mask.size), backups()))
    check('no orphans while every mask is used', mask_memory.orphan_backups() == [], mask_memory.orphan_backups())

    # A painting copy that still names a backup keeps it alive after the original mask goes.
    shared_owner = bpy.data.images.new('painting copy', 32, 32); shared_owner.use_fake_user = True
    shared_owner[mask_memory.BACKUP_KEY] = gone_backup

    bpy.data.objects.remove(gone_obj); bpy.data.materials.remove(gone_mat)
    check('deleted mask has no users', gone_mask.users == 0, gone_mask.users)
    check('backup still named by a copy is kept', mask_memory.orphan_backups() == [], mask_memory.orphan_backups())
    bpy.data.images.remove(shared_owner)
    orphans = [im.name for im in mask_memory.orphan_backups()]
    check('backup of the deleted mask is an orphan', orphans == [gone_backup], orphans)

    path = Path(tempfile.mkdtemp()) / 'orphan_test.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    check('save drops only the orphan', backups() == [keep_backup], backups())

    bpy.ops.wm.open_mainfile(filepath=str(path))
    check('reloaded file keeps the live backup', backups() == [keep_backup], backups())
    mask = next(im for im in bpy.data.images if im.get(mask_memory.BACKUP_KEY) == keep_backup)
    mask_memory.ensure_paintable(mask)
    check('live mask still restores exactly', tuple(mask.size) == (1024, 1024) and np.array_equal(pixels(mask), original),
          tuple(mask.size))
    check('restore used and removed its backup', backups() == [], backups())
    check('purge on a clean file is a no-op', mask_memory.purge_orphan_backups() == 0)
except Exception:
    results.append({'test': 'exception', 'pass': False, 'detail': traceback.format_exc()})

OUT.write_text(json.dumps(results, indent=2))
print('ORPHAN_BACKUP_TESTS', sum(r['pass'] for r in results), '/', len(results))
sys.exit(0 if all(r['pass'] for r in results) else 1)
