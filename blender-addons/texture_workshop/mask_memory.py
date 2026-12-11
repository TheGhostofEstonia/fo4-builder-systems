"""Keep painted-mask detail where it is visible and stop paying for it everywhere else.

Painted coverage masks are usually the largest texture cost in a Workshop scene: every layer
owns one RGBA image per material slot, sized for painting rather than for what it shows.
The optimizer measures each mask only on the faces that sample it, fills unseen texels from
visible ones, then halves the image while a GPU-style bilinear reconstruction stays within a
tolerance derived from the layer's own mask levels and opacity. Flat masks become small
constant images and layers whose mask is empty are bypassed, so renderers skip their texture
lookups. A packed full-resolution backup is kept by default; painting a layer restores its
original size before the brush touches it. Backups whose mask has been deleted are dropped
when the file is saved.
"""
import math
import bpy
import numpy as np
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty
from . import core

FULL_KEY = 'tw_full_resolution'
BACKUP_KEY = 'tw_full_backup'
BACKUP_TAG = 'tw_mask_backup'
MUTED_KEY = 'tw_auto_bypassed'
# Shader colour->value conversion (scene-linear Rec.709 luminance), as Cycles and EEVEE apply it.
LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)
RASTER_LIMIT = 2048


# ---------------------------------------------------------------- inventory
def mask_nodes(material):
    if not material or not material.use_nodes:
        return []
    return [n for n in material.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image
            and n.get('tw_material_part') in {'mask', 'detail_mask'}]


def gpu_bytes(image):
    w, h = image.size
    return w * h * (16 if image.is_float else 4)


def users_by_image():
    """{image: [(object, slot index, uv map, material, node)]} over every local mesh in the file."""
    from . import material_paint
    found = {}
    for obj in bpy.data.objects:
        if obj.type != 'MESH' or obj.library or obj.data.library:
            continue
        for index, slot in enumerate(obj.material_slots):
            for node in mask_nodes(slot.material):
                parts = material_paint.nodes_for(slot.material, node['tw_material_key'])
                uv = parts['uv'].uv_map if 'uv' in parts else ''
                found.setdefault(node.image, []).append((obj, index, uv, slot.material, node))
    return found


def scoped_images(context, scope, users):
    if scope == 'SCENE':
        objs = set(context.scene.objects)
    else:
        objs = {o for o in context.selected_objects if o.type == 'MESH'}
    return [im for im, refs in users.items() if not im.library and any(r[0] in objs for r in refs)]


def summary(images):
    return len(images), sum(gpu_bytes(im) for im in images)


# ---------------------------------------------------------------- coverage
def _slot_map(mesh, uv_name, size):
    """Per-texel material index of the triangle covering it (-1 = unused), in one UV map."""
    uvl = mesh.uv_layers.get(uv_name)
    if uvl is None:
        return None
    mesh.calc_loop_triangles()
    n = len(mesh.loop_triangles)
    out = np.full((size, size), -1, np.int16)
    if not n:
        return out
    loops = np.empty(n * 3, np.int32); mesh.loop_triangles.foreach_get('loops', loops)
    mats = np.empty(n, np.int32); mesh.loop_triangles.foreach_get('material_index', mats)
    uv = np.empty(len(mesh.loops) * 2, np.float32); uvl.data.foreach_get('uv', uv)
    tri = uv.reshape(-1, 2)[loops.reshape(-1, 3)].astype(np.float64) * size
    # Sub-texel triangles (bevels, small trim) only need their corner and centre texels.
    span = tri.max(axis=1) - tri.min(axis=1)
    small = (span <= 2.0).all(axis=1)
    pts = np.concatenate((tri[small].reshape(-1, 2), tri[small].mean(axis=1)), axis=0)
    owner = np.concatenate((np.repeat(mats[small], 3), mats[small]))
    ix = np.clip(pts.astype(np.int64), 0, size - 1)
    out[ix[:, 1], ix[:, 0]] = owner
    _rasterize_large(out, tri[~small], mats[~small], size)
    return out


def _rasterize_large(out, tri, mats, size):
    """Barycentric coverage with half a texel of edge slack, batched over triangles.

    Triangles are bucketed by power-of-two bounding box and broadcast in bounded batches.
    Where triangles overlap, the later one wins, as in a sequential per-triangle loop.
    """
    if not len(tri):
        return
    lo, hi = tri.min(axis=1), tri.max(axis=1)
    x0 = np.maximum(np.floor(lo[:, 0]).astype(int), 0); y0 = np.maximum(np.floor(lo[:, 1]).astype(int), 0)
    x1 = np.minimum(np.ceil(hi[:, 0]).astype(int), size - 1); y1 = np.minimum(np.ceil(hi[:, 1]).astype(int), size - 1)
    a, b = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    det = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    keep = np.flatnonzero((x1 >= x0) & (y1 >= y0) & (np.abs(det) >= 1e-12))
    if not keep.size:
        return
    bw = 1 << np.ceil(np.log2(x1[keep] - x0[keep] + 1)).astype(int)
    bh = 1 << np.ceil(np.log2(y1[keep] - y0[keep] + 1)).astype(int)
    bucket = bh * (size * 2) + bw
    winner = np.full(size * size, -1, np.int64)
    for key in np.unique(bucket):
        group = keep[bucket == key]
        Hb, Wb = int(key // (size * 2)), int(key % (size * 2))
        step = max(1, (1 << 22) // (Hb * Wb))   # bound each batch to ~4M texels
        for start in range(0, len(group), step):
            g = group[start:start + step]
            yy = y0[g, None, None] + np.arange(Hb)[None, :, None]
            xx = x0[g, None, None] + np.arange(Wb)[None, None, :]
            dx = xx + 0.5 - tri[g, 0, 0, None, None]; dy = yy + 0.5 - tri[g, 0, 1, None, None]
            d = det[g, None, None]
            v = (dx * b[g, 1, None, None] - dy * b[g, 0, None, None]) / d
            w = (a[g, 0, None, None] * dy - a[g, 1, None, None] * dx) / d
            e = 0.5 / np.sqrt(np.abs(d))
            inside = ((yy <= y1[g, None, None]) & (xx <= x1[g, None, None])
                      & (v >= -e) & (w >= -e) & (v + w <= 1 + e))
            which, ry, rx = np.nonzero(inside)
            np.maximum.at(winner, (y0[g][which] + ry) * size + (x0[g][which] + rx), g[which])
    hit = winner >= 0
    out.reshape(-1)[hit] = mats[winner[hit]]


def _dilate(mask, steps):
    for _ in range(steps):
        grown = mask.copy()
        grown[1:] |= mask[:-1]; grown[:-1] |= mask[1:]
        grown[:, 1:] |= mask[:, :-1]; grown[:, :-1] |= mask[:, 1:]
        mask = grown
    return mask


class Coverage:
    """Caches per-object slot maps; evaluated meshes include bevel/solidify faces that sample masks."""

    def __init__(self, context):
        self.depsgraph = context.evaluated_depsgraph_get()
        self.cache = {}

    def slot_map(self, obj, uv_name, size):
        key = (obj.name, uv_name, size)
        if key not in self.cache:
            mesh, owner = obj.data, None
            try:
                owner = obj.evaluated_get(self.depsgraph)
                mesh = owner.to_mesh()
            except RuntimeError:
                owner = None
            try:
                self.cache[key] = _slot_map(mesh, uv_name, size)
            finally:
                if owner is not None:
                    owner.to_mesh_clear()
        return self.cache[key]

    def seen(self, refs, width, height):
        """Texels any user face can sample, at the image size (conservatively dilated)."""
        if width != height:
            return np.ones((height, width), bool)
        rs = min(width, RASTER_LIMIT)
        seen = np.zeros((rs, rs), bool)
        for obj, slot, uv, _, _ in refs:
            smap = self.slot_map(obj, uv, rs)
            if smap is None:
                return np.ones((height, width), bool)
            seen |= smap == slot
        if rs != width:
            f = width // rs
            seen = np.repeat(np.repeat(seen, f, 0), f, 1)
            return _dilate(seen, f + 1)
        return _dilate(seen, 1)

    def clear(self):
        self.cache.clear()


# ---------------------------------------------------------------- analysis
def mask_values(image):
    w, h = image.size
    px = np.empty(w * h * 4, np.float32)
    image.pixels.foreach_get(px)
    return px.reshape(h, w, 4)[..., :3] @ LUMA


def fill_unseen(values, seen):
    """Push-pull fill: unseen texels take nearby visible values so filtering never pulls in junk."""
    if seen.all():
        return values
    if not seen.any():
        return np.full_like(values, float(values.mean()))
    vals, wts = [np.where(seen, values, 0.0).astype(np.float32)], [seen.astype(np.float32)]
    while min(vals[-1].shape) > 1:
        a, b = vals[-1], wts[-1]
        h, w = a.shape
        if h % 2 or w % 2:
            a = np.pad(a, ((0, h % 2), (0, w % 2))); b = np.pad(b, ((0, h % 2), (0, w % 2)))
            h, w = a.shape
        vals.append(a.reshape(h // 2, 2, w // 2, 2).sum(axis=(1, 3)))
        wts.append(b.reshape(h // 2, 2, w // 2, 2).sum(axis=(1, 3)))
    filled = vals[-1] / np.maximum(wts[-1], 1e-12)
    for a, b in zip(reversed(vals[:-1]), reversed(wts[:-1])):
        up = np.repeat(np.repeat(filled, 2, 0), 2, 1)[:a.shape[0], :a.shape[1]]
        filled = np.where(b > 0, a / np.maximum(b, 1e-12), up)
    return np.where(seen, values, filled[:values.shape[0], :values.shape[1]]).astype(np.float32)


def box_down(values, f):
    h, w = values.shape
    return values.reshape(h // f, f, w // f, f).mean(axis=(1, 3))


def bilinear_up(small, shape):
    """Linear texture filtering at texel centres with clamped edges (image extension EXTEND)."""
    H, W = shape
    h, w = small.shape

    def axis(n_out, n_in):
        x = (np.arange(n_out, dtype=np.float64) + 0.5) * (n_in / n_out) - 0.5
        f = np.floor(x)
        i0 = np.clip(f.astype(np.int64), 0, n_in - 1)
        i1 = np.clip(f.astype(np.int64) + 1, 0, n_in - 1)
        return i0, i1, (x - f).astype(np.float32)

    y0, y1, ty = axis(H, h)
    x0, x1, tx = axis(W, w)
    rows = small[y0] * (1 - ty)[:, None] + small[y1] * ty[:, None]
    return rows[:, x0] * (1 - tx)[None, :] + rows[:, x1] * tx[None, :]


def tolerance_for(refs, steps):
    """Visible coverage error budget: tighter when mask levels stretch values or opacity boosts them."""
    tol = steps / 255.0
    best = tol * 4
    for _, _, _, material, node in refs:
        from . import material_paint
        parts = material_paint.nodes_for(material, node['tw_material_key'])
        width, gain = 1.0, 1.0
        surface = parts.get('surface')
        if surface is not None and node.get('tw_material_part') == 'mask':
            black = surface.inputs.get('Mask black point')
            white = surface.inputs.get('Mask white point')
            if black is not None and white is not None and not black.is_linked and not white.is_linked:
                width = max(abs(white.default_value - black.default_value), 1e-3)
        opacity = parts.get('opacity')
        if opacity is not None and not opacity.inputs[1].is_linked:
            gain = max(opacity.inputs[1].default_value, 0.05)
        best = min(best, tol * width / gain)
    return max(best, 0.25 / 255.0)


def plan(values, seen, tol, min_size):
    """Return how to store a mask: 'flat' constant, or the largest power-of-two reduction."""
    h, w = values.shape
    visible = values[seen]
    if visible.size == 0:
        return {'kind': 'unseen', 'value': float(values.mean()), 'factor': max(w, h) // min_size}
    lo, hi = np.percentile(visible, (0.5, 99.5))
    if hi - lo <= tol:
        return {'kind': 'flat', 'value': float(np.median(visible)), 'factor': max(w, h) // min_size}
    filled = fill_unseen(values, seen)
    best, f = 1, 2
    while w % f == 0 and h % f == 0 and min(w, h) // f >= min_size:
        err = np.abs(bilinear_up(box_down(filled, f), (h, w))[seen] - visible)
        if np.percentile(err, 99.0) > tol or float(err.mean()) > tol * 0.25:
            break
        best, f = f, f * 2
    return {'kind': 'detail', 'factor': best, 'filled': filled}


# ---------------------------------------------------------------- apply / restore
def _set_gray(image, values):
    h, w = values.shape
    rgba = np.empty((h, w, 4), np.float32)
    rgba[..., :3] = np.clip(values, 0.0, 1.0)[..., None]
    rgba[..., 3] = 1.0
    if tuple(image.size) != (w, h):
        image.scale(w, h)
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    image.pack()


def _backup(image):
    """Exact pixel copy of the mask as it is now.

    A clean packed mask's packed bytes are its current pixels, so Image.copy keeps them
    without encoding another PNG. With unsaved strokes (dirty) the packed bytes are stale
    and Image.copy would resurrect them, so the live pixels are copied and packed afresh.
    """
    if image.packed_file and not image.is_dirty and image.source == 'FILE' and not image.is_float:
        copy = image.copy()
        for key in list(copy.keys()):  # tags such as tw_material_mask belong to the mask only
            del copy[key]
        copy.name = image.name[:48] + ' | full'
    else:
        w, h = image.size
        px = np.empty(w * h * 4, np.float32)
        image.pixels.foreach_get(px)
        copy = bpy.data.images.new(image.name[:48] + ' | full', width=w, height=h, alpha=False)
        copy.colorspace_settings.name = image.colorspace_settings.name
        copy.pixels.foreach_set(px)
        copy.update(); copy.pack()
    copy.use_fake_user = True
    copy[BACKUP_TAG] = True
    return copy


def orphan_backups():
    """Backups no saved mask names any more, so nothing can restore from them.

    The fake user that keeps a backup through saves also keeps it after its mask is gone
    (object or material deleted). A mask counts while it has users: one without users is not
    written to the file, so its backup would be unreachable after reloading.
    """
    wanted = {im.get(BACKUP_KEY) for im in bpy.data.images if im.users and not im.get(BACKUP_TAG)}
    return [im for im in bpy.data.images if im.get(BACKUP_TAG) and not im.library and im.name not in wanted]


def purge_orphan_backups():
    orphans = orphan_backups()
    for im in orphans:
        bpy.data.images.remove(im)
    return len(orphans)


@persistent
def drop_orphan_backups_on_save(*_):
    purge_orphan_backups()


def apply(image, result, refs, min_size, keep_backup, bypass_empty, tol):
    w, h = image.size
    if result['kind'] == 'detail' and result['factor'] == 1:
        return False
    if keep_backup and not bpy.data.images.get(image.get(BACKUP_KEY, '')):
        image[BACKUP_KEY] = _backup(image).name
    if FULL_KEY not in image:
        image[FULL_KEY] = [w, h]
    if result['kind'] == 'detail':
        _set_gray(image, box_down(result['filled'], result['factor']))
    else:
        side = max(min_size, 1)
        _set_gray(image, np.full((side, side), result['value'], np.float32))
        if bypass_empty and result['value'] <= tol:
            for _, _, _, material, node in refs:
                if node.get('tw_material_part') != 'mask':
                    continue
                from . import material_paint
                mix = material_paint.nodes_for(material, node['tw_material_key']).get('mix')
                if mix is not None and not mix.mute:
                    mix.mute = True
                    mix[MUTED_KEY] = True
    return True


def restore(image):
    """Return a mask to its painting resolution: exact from the backup, otherwise resampled."""
    full = image.get(FULL_KEY)
    if not full:
        return False
    w, h = int(full[0]), int(full[1])
    backup = bpy.data.images.get(image.get(BACKUP_KEY, ''))
    if backup is not None and tuple(backup.size) == (w, h):
        px = np.empty(w * h * 4, np.float32)
        backup.pixels.foreach_get(px)
        image.scale(w, h)
        image.pixels.foreach_set(px)
        # Painting copies of a shared mask may still need the same backup.
        if not any(im != image and im.get(BACKUP_KEY) == backup.name for im in bpy.data.images):
            bpy.data.images.remove(backup)
    else:
        image.scale(w, h)
    image.update(); image.pack()
    del image[FULL_KEY]
    if BACKUP_KEY in image:
        del image[BACKUP_KEY]
    for mat in bpy.data.materials:
        for node in mask_nodes(mat):
            if node.image == image:
                from . import material_paint
                mix = material_paint.nodes_for(mat, node['tw_material_key']).get('mix')
                if mix is not None and mix.get(MUTED_KEY):
                    mix.mute = False
                    del mix[MUTED_KEY]
    return True


def ensure_paintable(image):
    """Called before painting: brushes need the full canvas, never an optimized stand-in."""
    if image is not None and image.get(FULL_KEY):
        restore(image)


def restore_object(obj):
    for slot in obj.material_slots:
        for node in mask_nodes(slot.material):
            ensure_paintable(node.image)


def paint_size(image):
    full = image.get(FULL_KEY)
    return int(full[0]) if full else core.image_size(image)[0]


def _gray8(image):
    w, h = image.size
    px = np.empty(w * h * 4, np.float32)
    image.pixels.foreach_get(px)
    return np.round(np.clip(px.reshape(-1, 4)[:, :3] @ LUMA, 0, 1) * 255).astype(np.uint8)


def share_identical(images):
    """Point every user of byte-identical masks at one image.

    Workshop masks are copy-on-write: Paint/Erase give a material its own copy of a shared mask
    before the brush starts (material_paint.own_mask), so sharing never merges future strokes.
    Only masks with the same size, colour space and painting size are merged.
    """
    import hashlib
    groups = {}
    for image in images:
        if image.library or not image.has_data:
            continue
        data = _gray8(image)
        full = tuple(image.get(FULL_KEY, ())) or tuple(image.size)
        key = (tuple(image.size), image.colorspace_settings.name, full, hashlib.sha1(data.tobytes()).hexdigest())
        groups.setdefault(key, []).append((image, data))
    merged = 0
    for members in groups.values():
        keep, keep_data = members[0]
        for image, data in members[1:]:
            if not np.array_equal(keep_data, data):
                continue
            backup = bpy.data.images.get(image.get(BACKUP_KEY, ''))
            if backup is not None and not bpy.data.images.get(keep.get(BACKUP_KEY, '')):
                keep[BACKUP_KEY] = backup.name
                backup = None
            image.user_remap(keep)
            if backup is not None and not any(im.get(BACKUP_KEY) == backup.name for im in bpy.data.images if im != image):
                bpy.data.images.remove(backup)
            if image.users == 0:
                bpy.data.images.remove(image)
            merged += 1
    return merged


def optimize(context, scope='SELECTED', steps=1.0, min_size=32, keep_backup=True, bypass_empty=True, progress=None,
             share=True):
    users = users_by_image()
    images = scoped_images(context, scope, users)
    before = summary(images)
    coverage = Coverage(context)
    stats = {'flat': 0, 'unseen': 0, 'detail': 0, 'kept': 0, 'bypassed': 0}
    images.sort(key=lambda im: users[im][0][0].name)
    last = None
    for i, image in enumerate(images):
        if progress:
            progress(i, len(images))
        refs = users[image]
        if refs[0][0].name != last:
            coverage.clear(); last = refs[0][0].name
        w, h = image.size
        if w < 2 * min_size and h < 2 * min_size:
            stats['kept'] += 1
            continue
        try:
            core.image_size(image)
        except ValueError:
            stats['kept'] += 1
            continue
        tol = tolerance_for(refs, steps)
        values = mask_values(image)
        seen = coverage.seen(refs, w, h)
        result = plan(values, seen, tol, min_size)
        if apply(image, result, refs, min_size, keep_backup, bypass_empty, tol):
            stats[result['kind']] += 1
            if result['kind'] != 'detail' and bypass_empty and result['value'] <= tol:
                stats['bypassed'] += 1
        else:
            stats['kept'] += 1
    stats['shared'] = share_identical(images) if share else 0
    after = summary(scoped_images(context, scope, users_by_image()))
    return {'images': before[0], 'before_mb': before[1] / 2 ** 20, 'after_mb': after[1] / 2 ** 20, **stats}


def auto_resolution(obj, uv_name, texel, low=256, high=4096):
    """Power-of-two canvas giving about `texel` metres per pixel on this object's paint UVs."""
    mesh = obj.data
    uvl = mesh.uv_layers.get(uv_name)
    mesh.calc_loop_triangles()
    n = len(mesh.loop_triangles)
    if uvl is None or not n:
        return 2048
    verts = np.empty(n * 3, np.int32); mesh.loop_triangles.foreach_get('vertices', verts)
    loops = np.empty(n * 3, np.int32); mesh.loop_triangles.foreach_get('loops', loops)
    co = np.empty(len(mesh.vertices) * 3, np.float32); mesh.vertices.foreach_get('co', co)
    co = co.reshape(-1, 3).astype(np.float64) @ np.array(obj.matrix_world.to_3x3(), dtype=np.float64).T
    p = co[verts.reshape(-1, 3)]
    area = 0.5 * np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum()
    uv = np.empty(len(mesh.loops) * 2, np.float32); uvl.data.foreach_get('uv', uv)
    q = uv.reshape(-1, 2)[loops.reshape(-1, 3)].astype(np.float64)
    a, b = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
    fill = 0.5 * np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum()
    if area <= 0 or fill <= 0:
        return 2048
    pixels = math.sqrt(area / min(fill, 1.0)) / max(texel, 1e-5)
    return int(min(max(2 ** math.ceil(math.log2(max(pixels, 1.0))), low), high))


# ---------------------------------------------------------------- operators / panel
SCOPES = [('SELECTED', 'Selected objects', 'Masks used by the selected meshes (measured on every object that uses them)'),
          ('SCENE', 'Whole scene', 'Every painted mask used in this scene')]


class TW_OT_OptimizeMasks(bpy.types.Operator):
    bl_idname = 'tw.optimize_masks'; bl_label = 'Optimize painted masks'
    bl_description = ('Shrink painted masks to the smallest size that looks the same on their faces; flat masks become '
                      'tiny and empty layers are bypassed. Full-resolution backups are kept by default')
    bl_options = {'REGISTER'}
    scope: EnumProperty(name='Scope', items=SCOPES, default='SELECTED')
    tolerance: FloatProperty(name='Tolerance', default=1.0, min=0.25, max=8.0,
                             description='Allowed visible coverage change, in 8-bit steps (99th percentile)')
    min_size: IntProperty(name='Smallest mask', default=32, min=8, max=1024)
    keep_backup: BoolProperty(name='Keep full-resolution backups', default=True,
                              description='Store a packed copy so masks can be restored exactly; uses file space, not GPU memory')
    bypass_empty: BoolProperty(name='Bypass empty layers', default=True,
                               description='Hide layers whose mask is empty so renderers skip their texture lookups')
    share: BoolProperty(name='Share identical masks', default=True,
                        description='Use one image for byte-identical masks; painting still gives each material its own copy')

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        wm = context.window_manager
        wm.progress_begin(0, 100)
        try:
            r = optimize(context, self.scope, self.tolerance, self.min_size, self.keep_backup, self.bypass_empty,
                         progress=lambda i, n: wm.progress_update(int(100 * i / max(n, 1))), share=self.share)
        except (ValueError, RuntimeError) as error:
            self.report({'ERROR'}, str(error)); return {'CANCELLED'}
        finally:
            wm.progress_end()
        context.scene.tw_settings.status = (f"Masks: {r['before_mb']:.0f} MB -> {r['after_mb']:.0f} MB "
                                            f"({r['detail']} reduced, {r['flat'] + r['unseen']} flat, {r['shared']} shared, "
                                            f"{r['bypassed']} empty layers bypassed, {r['kept']} unchanged).")
        self.report({'INFO'}, context.scene.tw_settings.status)
        return {'FINISHED'}


class TW_OT_RestoreMasks(bpy.types.Operator):
    bl_idname = 'tw.restore_masks'; bl_label = 'Restore full-resolution masks'
    bl_description = 'Return optimized masks to their painting size (exact when a backup exists) and re-enable bypassed layers'
    bl_options = {'REGISTER'}
    scope: EnumProperty(name='Scope', items=SCOPES, default='SELECTED')

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        users = users_by_image()
        count = sum(restore(im) for im in scoped_images(context, self.scope, users))
        self.report({'INFO'}, f'{count} masks restored to full resolution.')
        return {'FINISHED'}


class TW_OT_PurgeMaskBackups(bpy.types.Operator):
    bl_idname = 'tw.purge_mask_backups'; bl_label = 'Delete mask backups'
    bl_description = 'Permanently delete the full-resolution copies kept by the optimizer to shrink the .blend file'
    bl_options = {'REGISTER'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        backups = [im for im in bpy.data.images if im.get(BACKUP_TAG)]
        names = {im.name for im in backups}
        for im in bpy.data.images:
            if im.get(BACKUP_KEY) in names:
                del im[BACKUP_KEY]
        for im in backups:
            bpy.data.images.remove(im)
        self.report({'INFO'}, f'{len(backups)} backups deleted; optimized masks can still be resampled to full size.')
        return {'FINISHED'}


class TW_PT_MaskMemory(bpy.types.Panel):
    bl_label = 'Texture memory'; bl_parent_id = 'TW_PT_main'
    bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = 'Texture Lab'; bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        col = self.layout
        obj = context.active_object
        if obj and obj.type == 'MESH':
            images = {n.image for s in obj.material_slots for n in mask_nodes(s.material)}
            count, size = summary(images)
            col.label(text=f'{obj.name}: {count} masks, {size / 2 ** 20:.0f} MB', icon='IMAGE_DATA')
        images = {n.image for m in bpy.data.materials if m.users for n in mask_nodes(m)}
        count, size = summary(images)
        reduced = sum(1 for im in images if im.get(FULL_KEY))
        col.label(text=f'All painted masks: {count}, {size / 2 ** 20:.0f} MB ({reduced} optimized)')
        backups = [im for im in bpy.data.images if im.get(BACKUP_TAG)]
        if backups:
            col.label(text=f'{len(backups)} full-resolution backups in file')
        col.operator('tw.optimize_masks', icon='MOD_DECIM')
        col.operator('tw.restore_masks', icon='LOOP_BACK')
        if backups:
            col.operator('tw.purge_mask_backups', icon='TRASH')
        col.label(text='Painting a layer restores its full size.', icon='INFO')


CLASSES = (TW_OT_OptimizeMasks, TW_OT_RestoreMasks, TW_OT_PurgeMaskBackups, TW_PT_MaskMemory)


def _remove_save_handler():
    # Matched by name: an add-on reload leaves the previous module's function in the list.
    handlers = bpy.app.handlers.save_pre
    for h in [h for h in handlers if getattr(h, '__name__', '') == drop_orphan_backups_on_save.__name__]:
        handlers.remove(h)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    _remove_save_handler()
    bpy.app.handlers.save_pre.append(drop_orphan_backups_on_save)


def unregister():
    _remove_save_handler()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
