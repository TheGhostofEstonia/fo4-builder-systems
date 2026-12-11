"""Installed mask_memory._rasterize_large must match the original per-triangle loop exactly."""
import sys
sys.path.insert(0, r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\TextureWorkshop\packed-maps')
import numpy as np
from slot_map_candidate import reference_large
from texture_workshop import mask_memory

rng = np.random.default_rng(11)
ok = True
for size, count, spread in ((256, 3000, 30), (1024, 20000, 12), (512, 50, 600), (64, 400, 5)):
    tri = rng.random((count, 1, 2)) * size + (rng.random((count, 3, 2)) - .5) * spread
    tri[::53] = tri[::53, :1]
    mats = rng.integers(0, 7, count)
    ref = np.full((size, size), -1, np.int16); new = ref.copy()
    reference_large(ref, tri, mats, size); mask_memory._rasterize_large(new, tri, mats, size)
    same = np.array_equal(ref, new); ok &= same
    print('SLOTMAP', size, count, 'identical' if same else f'DIFFER {(ref != new).sum()}')
sys.exit(0 if ok else 1)
