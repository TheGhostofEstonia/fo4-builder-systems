"""New NIF chunking / collision weld must equal 2.15.0 exactly (lists, payload bytes, NIF bytes)."""
import importlib.util, json, sys, tempfile, time
from pathlib import Path
from types import SimpleNamespace
import bpy, bmesh
import numpy as np

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location('tw_old', HERE / 'original-2.15.0/texture_workshop/__init__.py',
                                              submodule_search_locations=[str(HERE / 'original-2.15.0/texture_workshop')])
old_pkg = importlib.util.module_from_spec(spec); sys.modules['tw_old'] = old_pkg; spec.loader.exec_module(old_pkg)
from tw_old import nif_export as old_export, nif_collision as old_collision
from texture_workshop import nif_export as new_export, nif_collision as new_collision
lib = new_export._library()
ok = True
timings = {}


def check(name, cond, detail=''):
    global ok; ok &= bool(cond); print(('PASS ' if cond else 'FAIL ') + name, '' if cond else detail, flush=True)


def link(name, mesh, matrix=None):
    obj = bpy.data.objects.new(name, mesh); bpy.context.scene.collection.objects.link(obj)
    if matrix: obj.matrix_world = matrix
    mat = bpy.data.materials.new(name); mat.use_nodes = True; mesh.materials.append(mat)
    return obj


def grid(name, n, wave=True, flat=False):
    me = bpy.data.meshes.new(name); bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=n, y_segments=n, size=2.0)
    if wave:
        for v in bm.verts: v.co.z = .05 * (v.co.x ** 2 - v.co.y) + .01 * np.sin(v.co.x * 9)
    bm.to_mesh(me); bm.free()
    uv = me.uv_layers.new(name='UVMap'); co = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', co)
    vi = np.empty(len(me.loops), np.int32); me.loops.foreach_get('vertex_index', vi)
    uv.data.foreach_set('uv', (co.reshape(-1, 3)[vi, :2] * .5 + .5).ravel())
    me.polygons.foreach_set('use_smooth', np.full(len(me.polygons), not flat))
    return me


def seams(name):
    bpy.ops.mesh.primitive_monkey_add(); obj = bpy.context.object
    bpy.ops.object.modifier_add(type='SUBSURF'); obj.modifiers[-1].levels = 1; bpy.ops.object.modifier_apply(modifier=obj.modifiers[-1].name)
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT'); bpy.ops.uv.smart_project(); bpy.ops.object.mode_set(mode='OBJECT')
    me = obj.data; flags = np.zeros(len(me.polygons), bool); flags[::3] = True; me.polygons.foreach_set('use_smooth', ~flags)
    me = me.copy(); bpy.data.objects.remove(obj); return me


def doubled():
    """Coincident vertices: repeated triangles, a zero-area sliver and a collapsed corner."""
    verts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 0), (1, 0, 0), (0, 1, 0), (2, 0, 0), (3, 0, 0), (4, 0, 0),
             (5, 0, 0), (5, 0, 0), (5, 1, 0), (-0.0, 2, 0), (0.0, 3, 0), (1, 2, 0)]
    faces = [(0, 1, 2), (4, 5, 3), (6, 7, 8), (9, 10, 11), (12, 14, 13), (1, 0, 2)]
    me = bpy.data.meshes.new('doubled'); me.from_pydata(verts, [], faces); me.update()
    me.uv_layers.new(name='UVMap'); return me


from mathutils import Matrix, Euler
cases = [('smooth grid', grid('a', 160), None),
         ('mirrored skewed grid', grid('b', 120), Matrix.LocRotScale((3, -2, 1), Euler((.3, .5, .7)), (1.5, -.8, 2.2))),
         ('flat + seams monkey', seams('c'), Matrix.Translation((1, 2, 3))),
         ('oversized flat grid (splits)', grid('d', 200, flat=True), None),
         ('doubled vertices', doubled(), None)]
for label, mesh, matrix in cases:
    obj = link(label, mesh, matrix); bpy.context.view_layer.update()
    for scale in (1.0, 69.99125):
        t = time.perf_counter(); a = list(old_export._chunks(obj, scale)); t_old = time.perf_counter() - t
        t = time.perf_counter(); b = list(new_export._chunks(obj, scale)); t_new = time.perf_counter() - t
        detail = {}
        for x, y in zip(a, b):
            for field, u, v in zip(('vertices', 'triangles', 'uvs', 'normals'), x, y):
                if u != v:
                    u, v = np.asarray(u, float), np.asarray(v, float)
                    diff = u != v
                    detail[field] = (int(diff.sum()), float(np.abs(u - v).max()), u[diff][:3].tolist(), v[diff][:3].tolist())
        check(f'{label} x{scale}: chunks identical ({len(a)} shape(s), {sum(len(c[0]) for c in a)} vertices)', a == b, detail)
        timings[f'{label} x{scale} chunks'] = [round(t_old, 3), round(t_new, 3)]
    chunks = list(new_export._chunks(obj, 69.99125))
    results = []
    for module in (old_collision, new_collision):
        nif = lib.NifFile(); nif.initialize('FO4', str(Path(tempfile.mkdtemp()) / 'x.nif'), 'BSFadeNode', 'x')
        t = time.perf_counter()
        try:
            result = module.add(nif, chunks, lib)
            results.append((result, b'', time.perf_counter() - t))
        except Exception as error:
            results.append((repr(error), None, time.perf_counter() - t))
    (ra, pa, ta), (rb, pb, tb) = results
    check(f'{label}: collision weld identical (skipped {ra["skipped"] if isinstance(ra, dict) else ra})', ra == rb and pa == pb, (ra, rb) if ra != rb else 'payload differs')
    timings[f'{label} collision add'] = [round(ta, 3), round(tb, 3)]

settings = SimpleNamespace(alpha_mode='OPAQUE', alpha_threshold=128, two_sided=False, skin=False, emittance=1)
maps = {'diffuse': 'a/b_d.dds', 'normal': 'a/b_n.dds', 'smoothspec': 'a/b_s.dds'}
files = []
for module in (old_export, new_export):
    obj = bpy.data.objects['smooth grid']
    target = Path(tempfile.mkdtemp()) / 'grid.nif'
    t = time.perf_counter(); report = module.export(bpy.context, obj, target, 'a/b.bgsm', maps, settings)
    timings[f'full export {module.__name__}'] = round(time.perf_counter() - t, 3)
    files.append((target.read_bytes(), report))
check('full NIF export bytes identical', files[0][0] == files[1][0])
ra, rb = files[0][1], files[1][1]
for r in (ra, rb): r.pop('module', None)
check('full NIF export report identical', json.dumps(ra, sort_keys=True, default=str) == json.dumps(rb, sort_keys=True, default=str))
print('TIMINGS', json.dumps(timings, indent=1))
sys.exit(0 if ok else 1)
