"""Optimize every painted mask in the open Workshop scene and prove the renders are unchanged.

Runs inside a live session (never saves; reload the file afterwards to discard the optimisation).
GPU render; peak memory comes from Cycles render statistics. Writes verify_scene.json and PNGs here.
"""
import json, time, sys, traceback
from pathlib import Path
import bpy
import numpy as np

W = Path('D:/SteamLibrary/steamapps/common/Fallout 4/Tools/TextureWorkshop/texture-performance')
import re
STATS = {}
_last = ['']


def _stats(text):
    _last[0] = text


bpy.app.handlers.render_stats.append(_stats)
report = {'file': bpy.data.filepath}


def render(cam, name):
    sc = bpy.context.scene
    sc.camera = bpy.data.objects[cam]
    sc.render.filepath = str(W / name)
    saved = []
    for win in bpy.context.window_manager.windows:
        for a in win.screen.areas:
            if a.type == 'VIEW_3D' and a.spaces.active.shading.type in {'MATERIAL', 'RENDERED'}:
                saved.append((a.spaces.active, a.spaces.active.shading.type)); a.spaces.active.shading.type = 'SOLID'
    hidden = [o for o in bpy.data.collections['Collection'].objects if not o.hide_render]
    for o in hidden: o.hide_render = True
    t = time.time()
    try:
        bpy.ops.render.render(write_still=True)
    finally:
        for o in hidden: o.hide_render = False
        for sp, ty in saved: sp.shading.type = ty
    m = re.search(r'Peak[: ]+([0-9.]+)\s*([MG])', _last[0])
    STATS[name] = {'seconds': round(time.time() - t, 1), 'stats': _last[0],
                   'peak_mb': (float(m.group(1)) * (1024 if m.group(2) == 'G' else 1)) if m else None}
    return STATS[name]['seconds']


def load(name):
    im = bpy.data.images.load(str(W / name), check_existing=False)
    w, h = im.size
    px = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(px)
    bpy.data.images.remove(im)
    return px.reshape(h, w, 4)[..., :3]


def compare(a, b, name):
    d = np.abs(a - b)
    mse = float((d ** 2).mean())
    heat = np.clip(d.max(axis=-1) * 10, 0, 1)
    im = bpy.data.images.new(name, heat.shape[1], heat.shape[0])
    rgba = np.ones((*heat.shape, 4), np.float32); rgba[..., 0] = heat; rgba[..., 1] = heat; rgba[..., 2] = heat
    im.pixels.foreach_set(rgba.ravel()); im.filepath_raw = str(W / name); im.file_format = 'PNG'; im.save()
    return {'psnr_db': round(10 * np.log10(1.0 / max(mse, 1e-12)), 2), 'max_step': round(float(d.max()) * 255, 1),
            'pixels_over_2_steps_pct': round(float((d.max(axis=-1) > 2 / 255).mean()) * 100, 3)}


try:
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = 32
    sc.cycles.use_denoising = True
    sc.cycles.seed = 7
    sc.render.resolution_percentage = 50
    from texture_workshop import mask_memory
    cams = [('TR_Camera_GarbageRear', 'rear'), ('TR_Camera_Garbage', 'wide')]
    report['before_s'] = {n: render(c, f'before_{n}.png') for c, n in cams}
    t = time.time()
    result = mask_memory.optimize(bpy.context, 'SCENE', 1.0, 32, True, True)
    report['optimize'] = dict(result, seconds=round(time.time() - t, 1))
    report['after_s'] = {n: render(c, f'after_{n}.png') for c, n in cams}
    report['compare'] = {n: compare(load(f'before_{n}.png'), load(f'after_{n}.png'), f'diff_{n}.png') for _, n in cams}
    sizes = {}
    for im in bpy.data.images:
        if im.get('tw_material_mask') and im.users and not im.get('tw_mask_backup'):
            sizes[im.size[0]] = sizes.get(im.size[0], 0) + 1
    report['mask_sizes_after'] = dict(sorted(sizes.items()))
    # Exact restore check on the largest optimized masks.
    opt = sorted([im for im in bpy.data.images if im.get(mask_memory.FULL_KEY)], key=lambda i: -i.get(mask_memory.FULL_KEY)[0])[:3]
    exact = []
    for im in opt:
        b = bpy.data.images.get(im.get(mask_memory.BACKUP_KEY, ''))
        w, h = b.size
        ref = np.empty(w * h * 4, np.float32); b.pixels.foreach_get(ref)
        mask_memory.restore(im)
        got = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(got)
        exact.append((im.name, bool(np.array_equal(ref, got))))
    report['exact_restore'] = exact
except Exception:
    report['error'] = traceback.format_exc()

report['render_stats'] = STATS
bpy.app.handlers.render_stats.remove(_stats)
(W / 'verify_scene.json').write_text(json.dumps(report, indent=2))
result = {k: report.get(k) for k in ('optimize', 'compare', 'error')}

