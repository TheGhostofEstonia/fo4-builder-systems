"""Vectorised replacement candidate for mask_memory._slot_map's large-triangle loop.

Same float64 expressions as the original per-triangle code, processed in batches.
Overlaps keep the original order: the last covering triangle wins, after small ones.
"""
import math
import numpy as np

BATCH_ELEMENTS = 1 << 22


def rasterize_large(out, tri, mats, size):
    """Write `mats` of triangles `tri` (n,3,2 texel coords, float64) into `out` like the loop did."""
    n = len(tri)
    if not n:
        return
    lo, hi = tri.min(axis=1), tri.max(axis=1)
    x0 = np.maximum(np.floor(lo[:, 0]).astype(int), 0); y0 = np.maximum(np.floor(lo[:, 1]).astype(int), 0)
    x1 = np.minimum(np.ceil(hi[:, 0]).astype(int), size - 1); y1 = np.minimum(np.ceil(hi[:, 1]).astype(int), size - 1)
    a, b = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    det = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    keep = np.flatnonzero((x1 >= x0) & (y1 >= y0) & (np.abs(det) >= 1e-12))
    if not keep.size:
        return
    w, h = x1 - x0 + 1, y1 - y0 + 1
    # Bucket by power-of-two box size so each batch broadcasts over a small padded box.
    bw = 1 << np.ceil(np.log2(w[keep])).astype(int)
    bh = 1 << np.ceil(np.log2(h[keep])).astype(int)
    winner = np.full(size * size, -1, np.int64)
    for key in np.unique(bh * (size * 2) + bw):
        group = keep[(bh * (size * 2) + bw) == key]
        Hb, Wb = int(key // (size * 2)), int(key % (size * 2))
        step = max(1, BATCH_ELEMENTS // (Hb * Wb))
        for start in range(0, len(group), step):
            g = group[start:start + step]
            yy = y0[g, None, None] + np.arange(Hb)[None, :, None]
            xx = x0[g, None, None] + np.arange(Wb)[None, None, :]
            t0 = tri[g, 0]
            dx = xx + 0.5 - t0[:, 0, None, None]; dy = yy + 0.5 - t0[:, 1, None, None]
            d = det[g, None, None]
            v = (dx * b[g, 1, None, None] - dy * b[g, 0, None, None]) / d
            u = (a[g, 0, None, None] * dy - a[g, 1, None, None] * dx) / d
            e = 0.5 / np.sqrt(np.abs(d))
            inside = ((yy <= y1[g, None, None]) & (xx <= x1[g, None, None])
                      & (v >= -e) & (u >= -e) & (v + u <= 1 + e))
            which, ry, rx = np.nonzero(inside)
            np.maximum.at(winner, (y0[g][which] + ry) * size + (x0[g][which] + rx), g[which])
    hit = winner >= 0
    out.reshape(-1)[hit] = mats[winner[hit]]


def reference_large(out, tri, mats, size):
    """The original loop, verbatim, for equivalence checks."""
    for t, m in zip(tri, mats):
        x0, y0 = np.maximum(np.floor(t.min(axis=0)).astype(int), 0)
        x1, y1 = np.minimum(np.ceil(t.max(axis=0)).astype(int), size - 1)
        if x1 < x0 or y1 < y0:
            continue
        yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
        a, b = t[1] - t[0], t[2] - t[0]
        det = a[0] * b[1] - a[1] * b[0]
        if abs(det) < 1e-12:
            continue
        dx = xx + 0.5 - t[0][0]; dy = yy + 0.5 - t[0][1]
        v = (dx * b[1] - dy * b[0]) / det; w = (a[0] * dy - a[1] * dx) / det
        e = 0.5 / math.sqrt(abs(det))
        inside = (v >= -e) & (w >= -e) & (v + w <= 1 + e)
        out[y0:y1 + 1, x0:x1 + 1][inside] = m


if __name__ == '__main__':
    import time
    rng = np.random.default_rng(7)
    for size, count, spread in ((256, 3000, 30), (1024, 20000, 12), (512, 50, 600)):
        centres = rng.random((count, 1, 2)) * size
        tri = centres + (rng.random((count, 3, 2)) - .5) * spread   # overlapping, some off-image
        tri[::97] = tri[::97, :1]                                   # degenerate
        mats = rng.integers(0, 5, count)
        ref = np.full((size, size), -1, np.int16); new = ref.copy()
        t = time.perf_counter(); reference_large(ref, tri, mats, size); t_ref = time.perf_counter() - t
        t = time.perf_counter(); rasterize_large(new, tri, mats, size); t_new = time.perf_counter() - t
        print(size, count, 'identical' if np.array_equal(ref, new) else f'DIFFER {int((ref != new).sum())}',
              f'loop {t_ref:.3f}s vector {t_new:.3f}s')
