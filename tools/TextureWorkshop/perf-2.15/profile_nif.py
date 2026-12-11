"""Profile NIF export (render chunks + collision) of a 25.6k-face grid, all modules included."""
import cProfile, pstats, sys, tempfile, time
from pathlib import Path
from types import SimpleNamespace
import bpy, bmesh

if '--' in sys.argv and len(sys.argv) > sys.argv.index('--') + 1:
    sys.path.insert(0, sys.argv[sys.argv.index('--') + 1])
from texture_workshop import nif_export

for o in list(bpy.data.objects): bpy.data.objects.remove(o)
me = bpy.data.meshes.new('wall'); bm = bmesh.new()
bmesh.ops.create_grid(bm, x_segments=160, y_segments=160, size=2.0)
for v in bm.verts: v.co.z = .05 * (v.co.x ** 2 - v.co.y)
bm.to_mesh(me); bm.free()
me.uv_layers.new(name='UVMap')
obj = bpy.data.objects.new('wall', me); bpy.context.scene.collection.objects.link(obj)
mat = bpy.data.materials.new('m'); mat.use_nodes = True; me.materials.append(mat)
settings = SimpleNamespace(alpha_mode='OPAQUE', alpha_threshold=128, two_sided=False, skin=False, emittance=1)
maps = {'diffuse': 'a/b_d.dds', 'normal': 'a/b_n.dds', 'smoothspec': 'a/b_s.dds'}
out = Path(tempfile.mkdtemp()) / 'w.nif'
profile = cProfile.Profile(); start = time.perf_counter()
report = profile.runcall(nif_export.export, bpy.context, obj, out, 'a/b.bgsm', maps, settings)
print('NIFTIME', round(time.perf_counter() - start, 3), report['collision']['triangles'], report['collision']['source_vertices'])
pstats.Stats(profile).sort_stats("cumulative").print_stats(28)
