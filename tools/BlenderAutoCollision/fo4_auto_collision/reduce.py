"""Collider reduction, convex decomposition and the checks that accept or reject them.

All meshes here are in the source object's local space. Nothing in this module
touches the source object or the generated collider; it returns new mesh data.
"""

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

PROBE_GRID = 40          # rays per side, per axis, for the opening check
SAMPLE_LIMIT = 20000     # surface points used for each direction of the deviation measure
SEARCH_STEPS = 7         # binary-search steps over the decimation ratio
VOXEL_STEPS_MAX = 200    # voxel proxy never uses more than this many voxels along the diagonal
HULL_VERTEX_LIMIT = 32   # vertices per convex piece for CoACD/V-HACD (about 60 triangles each)


# ---------------------------------------------------------------------------
# Measurement
# ---------------------------------------------------------------------------

def mesh_bvh(mesh):
    return BVHTree.FromPolygons([v.co for v in mesh.vertices],
                                [p.vertices for p in mesh.polygons], all_triangles=True)


def surface_samples(mesh, limit=SAMPLE_LIMIT):
    """Vertices and face centres, thinned evenly to at most limit points."""
    points = [v.co.copy() for v in mesh.vertices] + [p.center.copy() for p in mesh.polygons]
    step = max(1, len(points) // limit)
    return points[::step]


def distance_to(points, bvh, limit=None):
    """Largest distance from any of points to the surface in bvh.

    With limit, stop as soon as the distance exceeds it: the result is then only
    known to be greater than limit, not exact.
    """
    worst = 0.0
    for point in points:
        hit = bvh.find_nearest(point)
        worst = max(worst, hit[3] if hit[0] is not None else float('inf'))
        if limit is not None and worst > limit:
            break
    return worst


def deviation(mesh_a, bvh_a, samples_b, bvh_b, limit=None):
    """Largest distance from either surface to the other (sampled two-sided Hausdorff).

    samples_b are surface_samples() of the mesh in bvh_b, computed once by the caller.
    With limit, a result above limit is a lower bound only (see distance_to); a result
    within limit is exact.
    """
    worst = distance_to(surface_samples(mesh_a), bvh_b, limit)
    if limit is not None and worst > limit:
        return worst
    return max(worst, distance_to(samples_b, bvh_a, limit))


class OpeningProbe:
    """Axis-aligned ray grid over the source, classified once and replayed on each candidate.

    A ray is an opening when it and four neighbours offset by the allowed error all
    pass through the source untouched: the gap is wider than the error. It is solid
    when all five hit. Rays near an edge (mixed results) are not judged.
    """

    def __init__(self, mesh, bvh, error):
        corners = [v.co for v in mesh.vertices]
        low = Vector([min(c[i] for c in corners) for i in range(3)])
        high = Vector([max(c[i] for c in corners) for i in range(3)])
        margin = max((high - low).length * 0.01, error)
        self.rays = []      # (origin, direction, length, expected_clear)
        for axis in range(3):
            u, v = [i for i in range(3) if i != axis]
            direction = Vector([1.0 if i == axis else 0.0 for i in range(3)])
            length = high[axis] - low[axis] + 2 * margin
            for a in range(PROBE_GRID):
                for b in range(PROBE_GRID):
                    origin = Vector(low)
                    origin[axis] = low[axis] - margin
                    origin[u] = low[u] + (a + 0.5) * (high[u] - low[u]) / PROBE_GRID
                    origin[v] = low[v] + (b + 0.5) * (high[v] - low[v]) / PROBE_GRID
                    results = set()
                    for du, dv in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
                        shifted = Vector(origin)
                        shifted[u] += du * error
                        shifted[v] += dv * error
                        results.add(bvh.ray_cast(shifted, direction, length)[0] is None)
                    if len(results) == 1:
                        self.rays.append((origin, direction, length, results.pop()))
        self.openings = sum(1 for ray in self.rays if ray[3])

    def check(self, bvh):
        """(blocked openings, leaks through solid walls) for a candidate collider."""
        blocked = leaks = 0
        for origin, direction, length, expected_clear in self.rays:
            clear = bvh.ray_cast(origin, direction, length)[0] is None
            if expected_clear and not clear:
                blocked += 1
            elif clear and not expected_clear:
                leaks += 1
        return blocked, leaks


# ---------------------------------------------------------------------------
# Mesh helpers
# ---------------------------------------------------------------------------

def is_closed(mesh):
    """True when every edge joins exactly two faces (a watertight surface)."""
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        return bool(bm.edges) and all(len(e.link_faces) == 2 for e in bm.edges)
    finally:
        bm.free()


def with_modifiers(mesh, context, setup):
    """Apply modifiers to a temporary object holding a copy of mesh; return the result as new mesh data.

    setup(obj) adds the modifiers. The temporary object and copy are always removed.
    """
    temp = bpy.data.objects.new('.f4ac_temp', mesh.copy())
    context.scene.collection.objects.link(temp)
    try:
        setup(temp)
        depsgraph = context.evaluated_depsgraph_get()
        depsgraph.update()
        return bpy.data.meshes.new_from_object(temp.evaluated_get(depsgraph), depsgraph=depsgraph)
    finally:
        copy = temp.data
        bpy.data.objects.remove(temp, do_unlink=True)
        bpy.data.meshes.remove(copy)


def mesh_from(name, verts, faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    mesh.update()
    return mesh


# ---------------------------------------------------------------------------
# Reduced collider: smallest decimation that stays within the error and keeps openings
# ---------------------------------------------------------------------------

def reduced_mesh(base, context, error, use_voxel, probe, base_bvh, clean):
    """Return (mesh, info). base is the cleaned full-detail collider; it is not modified.

    Candidates: an optional voxel proxy (closed meshes only), then the base itself.
    For each, binary-search the decimation ratio; a candidate passes when its
    deviation from base is within error and the opening probe finds no change.
    The base at ratio 1 always passes, so a result always exists.
    """
    base_samples = surface_samples(base)   # base never changes: sample it once for every candidate
    target = bpy.data.objects.new('.f4ac_target', base)
    context.scene.collection.objects.link(target)
    sources = []
    try:
        if use_voxel and is_closed(base):
            size = max(error, diagonal(base) / VOXEL_STEPS_MAX)

            def voxel(obj):
                mod = obj.modifiers.new('Voxel proxy', 'REMESH')
                mod.mode = 'VOXEL'
                mod.voxel_size = size
            proxy = with_modifiers(base, context, voxel)
            if proxy.polygons:
                sources.append(('voxel', proxy))
            else:
                bpy.data.meshes.remove(proxy)
        sources.append(('decimate', base))

        best = None
        for method, start in sources:
            def candidate(ratio):
                def setup(obj):
                    if ratio < 0.99999:
                        mod = obj.modifiers.new('Reduce', 'DECIMATE')
                        mod.ratio = ratio
                        mod.use_collapse_triangulate = True
                    if method == 'voxel' or ratio < 0.99999:
                        wrap = obj.modifiers.new('Return to surface', 'SHRINKWRAP')
                        wrap.wrap_method = 'NEAREST_SURFACEPOINT'
                        wrap.target = target
                mesh = with_modifiers(start, context, setup)
                clean(mesh)
                bvh = mesh_bvh(mesh)
                # Above error the candidate is rejected and its deviation is never reported,
                # so the measure may stop early; an accepted candidate's deviation is exact.
                dev = deviation(mesh, bvh, base_samples, base_bvh, limit=error)
                blocked, leaks = probe.check(bvh)
                return mesh, {'method': method, 'ratio': round(ratio, 4), 'max_deviation': dev,
                              'blocked_openings': blocked, 'leaks': leaks,
                              'passed': dev <= error and blocked == 0 and leaks == 0}

            low, high = max(12 / max(len(start.polygons), 12), 0.002), 1.0
            for step in range(SEARCH_STEPS + 1):
                ratio = high if step == 0 else (low * high) ** 0.5  # first try full ratio, then geometric bisection
                try:
                    mesh, info = candidate(ratio)
                except ValueError:  # cleanup found no usable triangles
                    low = ratio
                    continue
                if info['passed'] and (best is None or len(mesh.polygons) < len(best[0].polygons)):
                    previous, best = best, (mesh, info)
                    if previous:
                        bpy.data.meshes.remove(previous[0])
                else:
                    bpy.data.meshes.remove(mesh)
                if step:
                    if info['passed']:
                        high = ratio
                    else:
                        low = ratio
                elif not info['passed']:
                    break   # even the full-ratio candidate fails: this method cannot help
        return best
    finally:
        bpy.data.objects.remove(target, do_unlink=True)
        for method, mesh in sources:
            if method == 'voxel':
                bpy.data.meshes.remove(mesh)


def diagonal(mesh):
    corners = [v.co for v in mesh.vertices]
    return (Vector([max(c[i] for c in corners) - min(c[i] for c in corners) for i in range(3)])).length


# ---------------------------------------------------------------------------
# Convex decomposition, merged into one compressed mesh
# ---------------------------------------------------------------------------

def decomposition_backend():
    """Name of the best available decomposition library: 'coacd', 'vhacd' or 'builtin'."""
    for module, name in (('coacd', 'coacd'), ('vhacdx', 'vhacd')):
        try:
            __import__(module)
            return name
        except ImportError:
            continue
    return 'builtin'


def convex_hulls(mesh, max_hulls, error, backend):
    """List of (verts, faces) convex pieces approximating mesh."""
    verts = [tuple(v.co) for v in mesh.vertices]
    faces = [tuple(p.vertices) for p in mesh.polygons]
    if backend == 'coacd':
        import coacd
        import numpy
        coacd.set_log_level('error')
        parts = coacd.run_coacd(coacd.Mesh(numpy.array(verts), numpy.array(faces)),
                                max_convex_hull=max_hulls, decimate=True,
                                max_ch_vertex=HULL_VERTEX_LIMIT)
        return [(v.tolist(), f.tolist()) for v, f in parts]
    if backend == 'vhacd':
        import numpy
        import vhacdx
        parts = vhacdx.compute_vhacd(numpy.array(verts, dtype=numpy.float64),
                                     numpy.array(faces, dtype=numpy.uint32), maxConvexHulls=max_hulls,
                                     maxNumVerticesPerCH=HULL_VERTEX_LIMIT)
        return [(v.tolist(), f.tolist()) for v, f in parts]
    return split_hulls(verts, faces, max_hulls, error)


def hull(points):
    """(verts, faces) of the convex hull of points, or None when degenerate."""
    bm = bmesh.new()
    try:
        for p in points:
            bm.verts.new(p)
        result = bmesh.ops.convex_hull(bm, input=list(bm.verts))
        unused = set(result['geom_unused']) | set(result['geom_interior'])
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if v in unused], context='VERTS')
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        if len(bm.faces) < 4:
            return None
        bm.verts.index_update()
        return [tuple(v.co) for v in bm.verts], [tuple(v.index for v in f.verts) for f in bm.faces]
    finally:
        bm.free()


def hull_error(piece_faces, verts, hull_mesh):
    """How far the hull surface strays from the triangles it wraps."""
    tree = BVHTree.FromPolygons(verts, piece_faces, all_triangles=True)
    hv, hf = hull_mesh
    samples = list(hv) + [tuple(sum(hv[i][k] for i in f) / 3 for k in range(3)) for f in hf]
    return max((tree.find_nearest(Vector(p))[3] or 0.0) for p in samples)


def split_hulls(verts, faces, max_hulls, error):
    """Built-in fallback: hull each connected part, then split the worst piece in half
    along its longest axis until every hull is within error or max_hulls is reached.

    Simpler than CoACD/V-HACD and blind to how a piece is best cut; it exists so the
    mode works without extra libraries.
    """
    parts = connected_parts(faces)
    pieces = []  # [hull error, faces, hull]
    for part in parts:
        h = hull([verts[i] for f in part for i in f])
        if h:
            pieces.append([hull_error(part, verts, h), part, h])
    while pieces and len(pieces) < max_hulls:
        pieces.sort(key=lambda p: p[0], reverse=True)
        worst, part, _ = pieces[0]
        if worst <= error or len(part) < 2:
            break
        centres = [Vector([sum(verts[i][k] for i in f) / 3 for k in range(3)]) for f in part]
        spans = [max(c[k] for c in centres) - min(c[k] for c in centres) for k in range(3)]
        axis = spans.index(max(spans))
        cut = sorted(c[axis] for c in centres)[len(centres) // 2]
        halves = ([f for f, c in zip(part, centres) if c[axis] < cut],
                  [f for f, c in zip(part, centres) if c[axis] >= cut])
        if not all(halves):
            break
        new = []
        for half in halves:
            h = hull([verts[i] for f in half for i in f])
            if h:
                new.append([hull_error(half, verts, h), half, h])
        pieces = new + pieces[1:]
    return [p[2] for p in pieces]


def connected_parts(faces):
    """Faces grouped by shared vertices (union-find)."""
    parent = {}

    def find(i):
        while parent.setdefault(i, i) != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for f in faces:
        for i in f[1:]:
            parent[find(i)] = find(f[0])
    groups = {}
    for f in faces:
        groups.setdefault(find(f[0]), []).append(f)
    return list(groups.values())


def merge_hulls(name, hulls):
    """One mesh holding every hull: FO4 static bodies take a single compressed mesh."""
    verts, faces = [], []
    for hv, hf in hulls:
        offset = len(verts)
        verts.extend(hv)
        faces.extend(tuple(i + offset for i in f) for f in hf)
    return mesh_from(name, verts, faces)
