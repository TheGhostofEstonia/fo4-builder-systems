"""Profile interactive and export paths of Texture Workshop: panel redraws, layer stacks, paint, export.

Run: blender -b --factory-startup --python benchmark_interactive.py -- <label> [alt addon parent dir]
Writes benchmark-interactive-<label>.json beside this file.
"""
import cProfile, io, json, pstats, sys, tempfile, time, traceback
from pathlib import Path
from types import SimpleNamespace
import bpy, bmesh
import numpy as np

ARGS = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
LABEL = ARGS[0] if ARGS else 'run'
if len(ARGS) > 1:
    sys.path.insert(0, ARGS[1])
OUT = Path(__file__).with_name(f'benchmark-interactive-{LABEL}.json')
LAYERS = 8
report = {'stages': [], 'draws': {}}
PROFILE_DIR = __import__('os').environ.get('TW_PROFILE_DIR')
FUNC_TIMES = {}
FUNC_TIMES_ONLY = bool(__import__('os').environ.get('TW_TIME_FUNCS'))


def stage(name, fn, repeat=1):
    profile = cProfile.Profile()
    start = time.perf_counter(); error = None; result = None
    try:
        for _ in range(repeat):
            result = fn() if FUNC_TIMES_ONLY else profile.runcall(fn)
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'; traceback.print_exc()
    seconds = (time.perf_counter() - start) / repeat
    if PROFILE_DIR:  # full profile per stage, for pstats (set TW_PROFILE_DIR)
        profile.dump_stats(str(Path(PROFILE_DIR) / (''.join(c if c.isalnum() else '_' for c in name) + '.prof')))
    stream = io.StringIO()
    if not FUNC_TIMES_ONLY:
        pstats.Stats(profile, stream=stream).sort_stats('cumulative').print_stats(r'texture_workshop', 10)
    top = [' '.join(line.split()[:5]) + ' ' + line.rsplit('texture_workshop', 1)[-1].lstrip('\\/')
           for line in stream.getvalue().splitlines() if 'texture_workshop' in line and '(' in line][:10]
    report['stages'].append({'stage': name, 'seconds': round(seconds, 4), 'repeat': repeat, 'error': error, 'top': top,
                             **({'functions': {k: round(v, 4) for k, v in FUNC_TIMES.items()}} if FUNC_TIMES else {})})
    FUNC_TIMES.clear()
    print(f'{name:44s} {seconds * 1000:10.2f} ms {error or ""}', flush=True)
    return result


def write_png(path, rgba):
    h, w = rgba.shape[:2]
    image = bpy.data.images.new(path.stem, w, h, alpha=True)
    image.pixels.foreach_set(np.ascontiguousarray(rgba, np.float32).ravel()); image.update()
    image.filepath_raw = str(path); image.file_format = 'PNG'; image.save(); bpy.data.images.remove(image)


class Layout:
    """Stand-in for UILayout: accepts every call; checks that drawn properties exist."""
    def __getattr__(self, name):
        return lambda *a, **k: Layout()

    def prop(self, data, name, **k):
        if not hasattr(data, name) and name not in data.bl_rna.properties:
            raise AttributeError(name)
        return Layout()


def draw_all(repeat=60):
    panels = [c for c in bpy.types.Panel.__subclasses__() if getattr(c, 'bl_category', '') == 'Texture Lab']
    for cls in panels:
        holder = SimpleNamespace(layout=Layout(), bl_label=cls.bl_label)
        try:
            if hasattr(cls, 'poll') and not cls.poll(bpy.context):
                continue
            start = time.perf_counter()
            for _ in range(repeat):
                cls.draw(holder, bpy.context)
            report['draws'][cls.__name__] = round((time.perf_counter() - start) / repeat * 1000, 3)
        except Exception as exc:
            report['draws'][cls.__name__] = f'{type(exc).__name__}: {exc}'
    total = sum(v for v in report['draws'].values() if isinstance(v, float))
    report['draw_total_ms'] = round(total, 3)
    print('panel draws (ms each):', json.dumps(report['draws'], indent=1), 'total', round(total, 2), flush=True)


try:
    import texture_workshop
    from texture_workshop import library, core, material_paint, layers, mask_memory, fo4_export, map_controls
    if not hasattr(bpy.types.Scene, 'tw_settings'):
        texture_workshop.register()
    report['version'] = list(texture_workshop.bl_info['version']); report['module'] = texture_workshop.__file__
    # TW_TIME_FUNCS="module:func,...": wall-clock totals per stage, without profiler overhead.
    import importlib, functools
    for spec in filter(None, __import__('os').environ.get('TW_TIME_FUNCS', '').split(',')):
        module_name, func_name = spec.split(':'); module = importlib.import_module(module_name); original = getattr(module, func_name)
        def timed(*a, __original=original, __label=spec, **k):
            t = time.perf_counter()
            try: return __original(*a, **k)
            finally: FUNC_TIMES[__label] = FUNC_TIMES.get(__label, 0) + time.perf_counter() - t
        setattr(module, func_name, functools.wraps(original)(timed))
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
    scene = bpy.context.scene
    folder = Path(tempfile.mkdtemp(prefix='tw-ibench-'))
    rng = np.random.default_rng(7)
    size = 1024
    yy, xx = np.mgrid[0:size, 0:size] / size
    for i in range(LAYERS):
        base = np.ones((size, size, 4), np.float32)
        base[..., 0], base[..., 1], base[..., 2] = .2 + .07 * i, .3 + .2 * xx, .4 + .2 * yy
        write_png(folder / f'Set{i}_BaseColor_1K.png', base)
        write_png(folder / f'Set{i}_Normal_DX_1K.png', np.dstack([np.full((size, size), .5)] * 2 + [np.ones((size, size))] * 2))
        write_png(folder / f'Set{i}_ORM_1K.png', base[..., [2, 1, 0, 3]])
    small = np.ones((256, 256, 4), np.float32)
    for i in range(200):
        small[..., 0] = i / 200
        write_png(folder / f'decal_{i:03d}.png', small)

    records, _ = stage('scan 224 images', lambda: library.discover(folder))
    previews = bpy.utils.previews.new()
    def load_previews():
        previews.clear()
        for record in records:
            path = record['maps'].get('color') or record['maps'].get('opacity')
            if path and path not in previews:
                previews.load(path, path, 'IMAGE')
    stage('load library previews', load_previews)
    sets = {r['name']: r for r in records}
    items = [SimpleNamespace(name=f'set{i}', source_folder=sets[f'set{i}']['folder'],
                             **{role: sets[f'set{i}']['maps'].get(role, '') for role in core.ROLES}) for i in range(LAYERS)]

    me = bpy.data.meshes.new('wall'); bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=160, y_segments=160, size=2.0); bm.to_mesh(me); bm.free()
    obj = bpy.data.objects.new('wall', me); scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj; obj.select_set(True)
    base_mat = bpy.data.materials.new('Base'); base_mat.use_nodes = True; me.materials.append(base_mat)
    for i, item in enumerate(items):
        stage(f'paint layer {i + 1} (2K canvas)', lambda item=item: material_paint.prepare(bpy.context, item, 'CUSTOM', 2048))
    mat = obj.active_material
    report['material_nodes'] = len(mat.node_tree.nodes)
    _, parts = material_paint.prepare(bpy.context, items[-1], 'CUSTOM', 2048)
    scene.tool_settings.image_paint.canvas = parts.image if hasattr(parts, 'image') else None
    key = material_paint.key(items[3], 'CUSTOM')
    obj.tw_map_controls.diffuse_enabled = True

    stage('layers.stack (8 layers)', lambda: layers.stack(mat), repeat=50)
    stage('layers.stack strict', lambda: layers.stack(mat, strict=True), repeat=50)
    stage('active_parts', lambda: layers.active_parts(bpy.context), repeat=50)
    stage('nodes_for', lambda: material_paint.nodes_for(mat, key), repeat=50)
    stage('map_controls.status', lambda: map_controls.status(obj), repeat=50)
    parts = material_paint.nodes_for(mat, key)
    opacity = parts['opacity'].inputs[1]
    stage('set layer opacity', lambda: setattr(opacity, 'default_value', rng.random()), repeat=50)
    stage('toggle layer visibility', lambda: layers.toggle_visibility(bpy.context, key), repeat=4)
    stage('move layer', lambda: layers.move(bpy.context, key, 'UP'), repeat=2)
    draw_all()
    stage('optimise masks (8 layers)', lambda: mask_memory.optimize(bpy.context, 'SCENE', 1.0, 32, True, True))

    s = scene.tw_fo4
    s.output_folder = str(folder); s.asset_name = 'BenchWall'; s.resolution = '1024'
    for o in bpy.context.selected_objects: o.select_set(False)
    bpy.context.view_layer.objects.active = obj; obj.select_set(True)
    stage('export stack 1K (low only)', lambda: fo4_export.export_stack(bpy.context, s, install=False))

    hm = bpy.data.meshes.new('high'); bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=500, y_segments=500, size=2.0)
    for v in bm.verts:
        v.co.z = .02 * np.sin(v.co.x * 20) * np.cos(v.co.y * 20)
    bm.to_mesh(hm); bm.free()
    high = bpy.data.objects.new('high', hm); scene.collection.objects.link(high)
    high.location.z = .001
    for o in bpy.context.selected_objects: o.select_set(False)
    bpy.context.view_layer.objects.active = obj; obj.select_set(True); high.select_set(True)
    s.asset_name = 'BenchWallHL'
    stage('export stack 1K high-to-low (250k faces)', lambda: fo4_export.export_stack(bpy.context, s, geometry_sources=[high], install=False))
except Exception:
    report['error'] = traceback.format_exc(); print(report['error'])

report['total_seconds'] = round(sum(s['seconds'] * s['repeat'] for s in report['stages']), 3)
OUT.write_text(json.dumps(report, indent=2))
print('total', report['total_seconds'])
