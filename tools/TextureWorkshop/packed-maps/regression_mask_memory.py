"""Headless checks for Texture Workshop 2.13 mask memory optimisation.

Run: blender -b --python test_mask_memory.py   (uses the installed add-on; writes test_mask_memory.json)
"""
import json, math, sys, traceback
from pathlib import Path
import bpy, bmesh
import numpy as np

OUT = Path(__file__).with_suffix('.json')
results = []


def check(name, cond, detail=''):
    results.append({'test': name, 'pass': bool(cond), 'detail': str(detail)})


def fill(image, values):
    rgba = np.ones((*values.shape, 4), np.float32); rgba[..., :3] = values[..., None]
    image.pixels.foreach_set(rgba.ravel()); image.update(); image.pack()


def pixels(image):
    w, h = image.size
    px = np.empty(w * h * 4, np.float32); image.pixels.foreach_get(px)
    return px.reshape(h, w, 4)


try:
    import texture_workshop
    from texture_workshop import mask_memory, material_paint, paint_uv, core
    check('addon version 2.14+', tuple(texture_workshop.bl_info['version'])[:2] >= (2, 14), texture_workshop.bl_info['version'])
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    # 2 m x 1 m grid; right 10 % of faces use a second material slot.
    me = bpy.data.meshes.new('grid'); bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=20, y_segments=10, size=1.0)
    bmesh.ops.scale(bm, vec=(1.0, 0.5, 1.0), verts=bm.verts)
    for f in bm.faces:
        f.material_index = 1 if f.calc_center_median().x > 0.8 else 0
    bm.to_mesh(me); bm.free()
    obj = bpy.data.objects.new('grid', me); bpy.context.scene.collection.objects.link(obj)
    for k in range(2):
        m = bpy.data.materials.new(f'base{k}'); m.use_nodes = True; me.materials.append(m)
    bpy.context.view_layer.objects.active = obj; obj.select_set(True)
    uv_name = paint_uv.prepare_for_paint(bpy.context, obj)
    me = obj.data                       # preparation swaps in a new mesh datablock
    check('paint uv prepared', uv_name in me.uv_layers, uv_name)

    src = bpy.data.images.new('src color', 64, 64); src.pack()
    layers = {}
    for label in ('smooth', 'flat', 'empty', 'noise'):
        obj.active_material_index = 0
        mat = core.owned_material(obj)
        key = 'test-' + label
        material_paint.add_layer(obj, mat, {'color': src}, uv_name, key, label, 1024)
        layers[label] = material_paint.nodes_for(mat, key)
    y, x = np.mgrid[0:1024, 0:1024] / 1024.0
    fill(layers['smooth']['mask'].image, (0.3 + 0.4 * np.sin(x * math.pi) * np.cos(y * math.pi * 0.5)).astype(np.float32))
    fill(layers['flat']['mask'].image, np.full((1024, 1024), 0.6, np.float32))
    fill(layers['empty']['mask'].image, np.zeros((1024, 1024), np.float32))
    rng = np.random.default_rng(3)
    fill(layers['noise']['mask'].image, rng.random((1024, 1024)).astype(np.float32))
    originals = {k: pixels(v['mask'].image).copy() for k, v in layers.items()}

    # Auto canvas: 2 m^2 of surface at 2 mm/texel needs > 1K, at 20 mm/texel far less.
    fine = mask_memory.auto_resolution(obj, uv_name, 0.002)
    coarse = mask_memory.auto_resolution(obj, uv_name, 0.02)
    check('auto resolution scales with texel size', fine >= 1024 and coarse <= 256 and fine > coarse, (fine, coarse))

    r = mask_memory.optimize(bpy.context, 'SCENE', 1.0, 32, True, True)
    check('optimize reports memory saving', r['after_mb'] < r['before_mb'], r)
    sm = layers['smooth']['mask'].image
    check('smooth mask reduced', sm.size[0] < 1024 and sm.get(mask_memory.FULL_KEY), tuple(sm.size))
    # Reconstruction error on visible texels stays within ~1 step.
    seen = mask_memory.Coverage(bpy.context).seen([(obj, 0, uv_name, None, None)], 1024, 1024)
    rec = mask_memory.bilinear_up(mask_memory.mask_values(sm), (1024, 1024))
    ref = originals['smooth'][..., :3] @ mask_memory.LUMA
    err = np.abs(rec - ref)[seen]
    check('smooth mask within tolerance', np.percentile(err, 99) <= 1.0 / 255 + 1e-6, float(np.percentile(err, 99)) * 255)
    check('flat mask is tiny constant', tuple(layers['flat']['mask'].image.size) == (32, 32)
          and abs(float(mask_memory.mask_values(layers['flat']['mask'].image).mean()) - 0.6) < 0.01,
          tuple(layers['flat']['mask'].image.size))
    check('empty layer bypassed', layers['empty']['mix'].mute and layers['empty']['mix'].get(mask_memory.MUTED_KEY))
    check('noise mask kept at full size', tuple(layers['noise']['mask'].image.size) == (1024, 1024),
          tuple(layers['noise']['mask'].image.size))
    check('backups stored', all(bpy.data.images.get(v['mask'].image.get(mask_memory.BACKUP_KEY, ''))
                                for k, v in layers.items() if k != 'noise'))

    mask_memory.ensure_paintable(sm)
    check('paint resume restores exact pixels', tuple(sm.size) == (1024, 1024)
          and np.array_equal(pixels(sm), originals['smooth']) and mask_memory.FULL_KEY not in sm)
    check('paint size of optimized mask is full', mask_memory.paint_size(layers['flat']['mask'].image) == 1024)
    restored = mask_memory.restore(layers['empty']['mask'].image)
    check('restore re-enables bypassed layer', restored and not layers['empty']['mix'].mute)

    # A second optimisation without backups still restores to the painting size (resampled).
    r2 = mask_memory.optimize(bpy.context, 'SCENE', 1.0, 32, False, True)
    check('optimize without backups', not bpy.data.images.get(sm.get(mask_memory.BACKUP_KEY, '')), r2)
    mask_memory.restore(sm)
    check('resampled restore returns to full size', tuple(sm.size) == (1024, 1024), tuple(sm.size))

    # Slot-aware coverage: slot 1 covers ~10 % of faces; its mask is judged only there.
    obj.active_material_index = 1
    mat1 = core.owned_material(obj)
    material_paint.add_layer(obj, mat1, {'color': src}, uv_name, 'test-slot1', 'slot1', 1024)
    p1 = material_paint.nodes_for(mat1, 'test-slot1')
    seen1 = mask_memory.Coverage(bpy.context).seen([(obj, 1, uv_name, mat1, p1['mask'])], 1024, 1024)
    check('slot coverage is partial', 0.01 < seen1.mean() < 0.3, float(seen1.mean()))
    noise = rng.random((1024, 1024)).astype(np.float32)
    v = np.where(seen1, 0.42, noise)         # visible region flat, rest noisy
    fill(p1['mask'].image, v.astype(np.float32))
    mask_memory.optimize(bpy.context, 'SCENE', 1.0, 32, True, True)
    check('noise outside its faces is ignored', tuple(p1['mask'].image.size) == (32, 32), tuple(p1['mask'].image.size))

    # Identical masks on two slots share one image; painting gives each material its own copy back.
    detail = (rng.random((1024, 1024)) > 0.5).astype(np.float32)
    shared = []
    for slot in (0, 1):
        obj.active_material_index = slot
        m = core.owned_material(obj)
        material_paint.add_layer(obj, m, {'color': src}, uv_name, 'test-dup', 'dup', 1024)
        p = material_paint.nodes_for(m, 'test-dup'); fill(p['mask'].image, detail); shared.append((m, p))
    r3 = mask_memory.optimize(bpy.context, 'SCENE', 1.0, 32, True, True)
    a, b = shared[0][1]['mask'], shared[1][1]['mask']
    check('identical masks shared', a.image == b.image and r3['shared'] >= 1, r3)
    mask_memory.ensure_paintable(b.image)
    own = material_paint.own_mask(shared[1][0], b)
    check('painting un-shares a mask', own.image != a.image and tuple(own.image.size) == (1024, 1024)
          and np.array_equal(pixels(own.image), pixels(a.image)))
except Exception:
    results.append({'test': 'exception', 'pass': False, 'detail': traceback.format_exc()})

OUT.write_text(json.dumps(results, indent=2))
print('MASK_MEMORY_TESTS', sum(r['pass'] for r in results), '/', len(results))
sys.exit(0 if all(r['pass'] for r in results) else 1)
