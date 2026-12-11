"""Profile pack_compressed_mesh on the 160x160 Havok-scale grid (pure Python, no Blender needed)."""
import cProfile, importlib.util, math, pstats, sys, time
from pathlib import Path
path = Path(sys.argv[1])
import os, types
pyn = Path(os.environ['APPDATA']) / 'Blender Foundation/Blender/5.2/scripts/addons/io_scene_nifly/pyn'
package = types.ModuleType('pyn_probe'); package.__path__ = [str(path.parent), str(pyn)]; sys.modules['pyn_probe'] = package
spec = importlib.util.spec_from_file_location('pyn_probe.bhk_autopack', path); mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
n, size = 160, 2.0
verts = [(size * (i / n - .5) / 0.0142875, size * (j / n - .5) / 0.0142875,
          (.05 * ((size * (i / n - .5)) ** 2 - size * (j / n - .5)) + .01 * math.sin(9 * size * (i / n - .5))) / 0.0142875)
         for j in range(n + 1) for i in range(n + 1)]
tris = []
for j in range(n):
    for i in range(n):
        a = j * (n + 1) + i; tris += [(a, a + 1, a + n + 2), (a, a + n + 2, a + n + 1)]
if '--flat' in sys.argv: verts = [(x, y, 0.0) for x, y, z in verts]
best = min((lambda t: (mod.pack_compressed_mesh(verts, tris), time.perf_counter() - t)[1])(time.perf_counter()) for _ in range(3))
print('PACK best of 3:', round(best, 3), 's')
if '--profile' in sys.argv:
    p = cProfile.Profile(); p.runcall(mod.pack_compressed_mesh, verts, tris)
    pstats.Stats(p).sort_stats('tottime').print_stats(int(os.environ.get('TOP', 14)))
