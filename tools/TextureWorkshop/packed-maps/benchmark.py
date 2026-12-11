"""Profile Texture Workshop operations on 4K inputs.

Run: blender -b --python benchmark.py -- <label>   (writes benchmark-<label>.json)
"""
import cProfile, io, json, pstats, sys, tempfile, time, traceback
from pathlib import Path
from types import SimpleNamespace
import bpy, bmesh
import numpy as np

ARGS = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
LABEL = ARGS[0] if ARGS else 'run'
if len(ARGS) > 1:  # optional folder holding an alternative texture_workshop package
    sys.path.insert(0, ARGS[1])
OUT = Path(__file__).with_name(f'benchmark-{LABEL}.json')
SIZE = 4096
report = {'size': SIZE, 'stages': []}


def stage(name, fn):
    profile = cProfile.Profile()
    start = time.perf_counter()
    error = None
    try:
        result = profile.runcall(fn)
    except Exception as exc:  # recorded, not fatal: expected refusals are part of the timing
        result, error = None, f'{type(exc).__name__}: {exc}'
    seconds = time.perf_counter() - start
    stream = io.StringIO()
    pstats.Stats(profile, stream=stream).sort_stats('cumulative').print_stats(r'texture_workshop', 8)
    top = [' '.join(line.split()[:5]) + ' ' + line.rsplit('texture_workshop', 1)[-1].lstrip('\\/')
           for line in stream.getvalue().splitlines() if 'texture_workshop' in line and '(' in line][:8]
    report['stages'].append({'stage': name, 'seconds': round(seconds, 3), 'error': error, 'top': top})
    print(f'{name:38s} {seconds:8.3f}s {error or ""}', flush=True)
    return result


def write_png(path, rgba):
    h, w = rgba.shape[:2]
    image = bpy.data.images.new(path.stem, w, h, alpha=True)
    image.colorspace_settings.name = 'Non-Color'
    image.pixels.foreach_set(np.ascontiguousarray(rgba, np.float32).ravel()); image.update()
    image.filepath_raw = str(path); image.file_format = 'PNG'; image.save()
    bpy.data.images.remove(image)


try:
    import texture_workshop
    from texture_workshop import library, core, material_paint, mask_memory, paint_uv, uv_audit, blending
    if not hasattr(bpy.types.Scene, 'tw_settings'):
        texture_workshop.register()
    report['version'] = list(texture_workshop.bl_info['version'])
    report['module'] = texture_workshop.__file__
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
    rng = np.random.default_rng(4)
    folder = Path(tempfile.mkdtemp(prefix='tw-bench-'))
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] / SIZE
    base = np.ones((SIZE, SIZE, 4), np.float32)
    base[..., 0], base[..., 1], base[..., 2] = .4 + .2 * xx, .35 + .1 * yy, .3
    write_png(folder / 'Brick_BaseColor_4K.png', base)                      # opaque: worst case for alpha detection
    write_png(folder / 'Brick_ORM_4K.png', base[..., [2, 1, 0, 3]])
    write_png(folder / 'Brick_Normal_DX_4K.png', np.dstack([np.full((SIZE, SIZE), .5)] * 2 + [np.ones((SIZE, SIZE))] * 2))
    write_png(folder / 'Brick_Height_4K.png', np.dstack([rng.random((SIZE, SIZE))] * 3 + [np.ones((SIZE, SIZE))]))
    decal = base.copy(); decal[..., 3] = (np.hypot(xx - .5, yy - .5) < .4)
    write_png(folder / 'Sign_Color_4K.png', decal)

    records, _ = stage('scan folder', lambda: library.discover(folder))
    sets = {r['name']: r['maps'] for r in records}
    item = SimpleNamespace(name='Brick', source_folder='brick', **{r: sets['brick'].get(r, '') for r in core.ROLES})
    maps = stage('load 4K texture set', lambda: core.load_maps(item))
    stage('reload cached texture set', lambda: core.load_maps(item))
    stage('build PBR material', lambda: core.pbr_material(maps, 'Brick'))
    stage('coverage AUTO on opaque 4K', lambda: core.coverage_mode({'color': maps['color']}, 'AUTO'))
    sign = core.load_maps(SimpleNamespace(name='Sign', source_folder='sign', **{r: sets['sign'].get(r, '') for r in core.ROLES}))
    stage('coverage AUTO on alpha 4K', lambda: core.coverage_mode(sign, 'AUTO'))
    stage('stencil DARK from 4K', lambda: core.make_stencil({'color': maps['color']}, 'DARK', 'Brick'))
    stage('stencil ALPHA from 4K', lambda: core.make_stencil(sign, 'ALPHA', 'Sign'))

    me = bpy.data.meshes.new('wall'); bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=160, y_segments=160, size=2.0)
    bm.to_mesh(me); bm.free()
    obj = bpy.data.objects.new('wall', me); bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj; obj.select_set(True)
    stage('prepare paint UV (25k faces)', lambda: paint_uv.prepare_for_paint(bpy.context, obj))
    stage('paint layer 2K canvas', lambda: material_paint.prepare(bpy.context, item, 'Custom', 2048))
    stage('update painted layer', lambda: material_paint.prepare(bpy.context, item, 'Custom', 2048, update_only=True))
    mask = next(n.image for n in obj.active_material.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image and n.image.get('tw_material_mask'))
    w, h = mask.size
    px = np.zeros((h, w, 4), np.float32); px[..., 3] = 1
    px[: h // 2, :, :3] = 1
    mask.pixels.foreach_set(px.ravel()); mask.update()
    stage('optimise masks', lambda: mask_memory.optimize(bpy.context, 'SCENE', 1.0, 32, True, True))
    uv_name = obj.data.uv_layers.active.name
    stage('UV audit', lambda: uv_audit.measure(obj, uv_name, 2048, 2048))
    stage('vertex blend overlay', lambda: blending.build(bpy.context, maps, 'Overlay'))
    stage('pack workshop images', core.pack_workshop_images)
    stage('pack workshop images again', core.pack_workshop_images)
except Exception:
    report['error'] = traceback.format_exc()
    print(report['error'])

report['total_seconds'] = round(sum(s['seconds'] for s in report['stages']), 3)
OUT.write_text(json.dumps(report, indent=2))
print('total', report['total_seconds'])
