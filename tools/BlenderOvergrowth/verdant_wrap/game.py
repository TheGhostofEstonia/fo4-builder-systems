"""Fallout 4 output for Verdant Wrap: leaf atlas, surface bake, BGSM files, LOD chain and NIF export.

Layout facts used here were checked against vanilla Fallout 4 files (Fern01, HedgeRow,
BlastedForestVines, TreesBlasted, BrickBrownstone BGSMs; Fern01.nif and
BlastedForestVinesCluster01.nif): BGSM version 2 field order, texture paths relative to
Textures with forward slashes, NiAlphaProperty flags 4844 with the BGSM's test reference,
and the foliage shader flags.
"""

import contextlib
import importlib
import math
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

FOLIAGE_ROLES = ('Vines', 'Leaves', 'Roots', 'Branches')
LEAF_VARIANTS = 4                  # 2 x 2 leaf sprites in the left half of the atlas
BARK_U = (0.5 + 1 / 64, 1 - 1 / 64)  # bark strip in the right half, inset against filtering bleed
PATH_STRIDE = 4                    # game mode keeps every 4th path sample for stem tubes
LOD_RATIOS = (0.4, 0.1)            # _lod_0 and _lod_1 relative to the full game mesh
ALPHA_TEST_REF = 128               # Fern01.BGSM uses 128
NIF_ALPHA_FLAGS = 4844             # alpha test, as on vanilla foliage shapes
FOLIAGE_SHADER_FLAGS = (0x80400201, 0x00000011)  # Fern01.nif: flags 2 = Z write + double sided
BASE_SHADER_FLAGS = (0x80400201, 0x00000001)     # same, single sided


# ---------------------------------------------------------------------------
# Leaf atlas: generated texture shared by every foliage mesh in game mode
# ---------------------------------------------------------------------------

def leaf_cell(variant):
    """(u0, v0, width, height) of a leaf sprite in the atlas."""
    return (variant % 2) * 0.25, (variant // 2) * 0.5, 0.25, 0.5


def atlas_arrays(size, seed):
    """Diffuse (RGBA), normal and smoothness/specular arrays, rows bottom to top as Blender stores pixels."""
    import numpy as np
    rng = np.random.default_rng(seed)
    v, u = (np.mgrid[0:size, 0:size] + 0.5) / size
    color = np.zeros((size, size, 4), np.float32)
    # Leaves: four silhouettes matching add_leaf's outline, each with its own width and tint.
    for variant in range(LEAF_VARIANTS):
        u0, v0, w, h = leaf_cell(variant)
        lu, lv = (u - u0) / w, (v - v0) / h
        inside = (lu >= 0) & (lu < 1) & (lv >= 0) & (lv < 1)
        half = np.sin(np.pi * np.clip(lv, 0, 1)) ** 0.85 * 0.46 * (0.82 + 0.18 * (variant % 3) / 2)
        offset = np.abs(lu - 0.5)
        leaf = inside & (offset < half) & (lv > 0.02) & (lv < 0.98)
        tint = np.array((0.09, 0.25, 0.03)) * rng.uniform(0.8, 1.2, 3)
        shade = 0.75 + 0.25 * np.cos(lv * 9 + variant) * np.cos(lu * 7)
        vein = (offset < 0.018) | (np.abs(offset - np.abs(lv - 0.35) * 0.6) < 0.01) & (offset < half * 0.8)
        for k in range(3):
            channel = tint[k] * shade * np.where(vein, 0.7, 1.0)
            color[..., k] = np.where(leaf, channel, color[..., k])
        color[..., 3] = np.where(leaf, 1.0, color[..., 3])
    # Bark: periodic in v (period 1) so stem tubes can repeat along their length.
    bark = u >= 0.5
    ridges = 0.5 + 0.5 * np.sin(2 * np.pi * (v * 6 + 0.25 * np.sin(2 * np.pi * u * 4)))
    grain = 0.75 + 0.25 * ridges
    for k, base in enumerate((0.13, 0.07, 0.03)):
        color[..., k] = np.where(bark, base * grain, color[..., k])
    color[..., 3] = np.where(bark, 1.0, color[..., 3])
    normal = np.zeros((size, size, 4), np.float32)
    normal[...] = (0.5, 0.5, 1.0, 1.0)              # flat
    spec = np.zeros((size, size, 4), np.float32)
    spec[...] = (0.15, 0.2, 0.0, 1.0)               # R specular, G smoothness
    return color, normal, spec


def image_from_array(name, array, non_color=False, alpha=True):
    size = array.shape[0]
    image = bpy.data.images.get(name)
    if image and tuple(image.size) != (size, size):
        bpy.data.images.remove(image)
        image = None
    if not image:
        image = bpy.data.images.new(name, size, size, alpha=alpha)
    if non_color:
        image.colorspace_settings.name = 'Non-Color'
    image.pixels.foreach_set(array.ravel())
    image.update()
    return image


def atlas_material(seed, size):
    """Preview material (alpha clipped) using the generated atlas; shared by all foliage objects."""
    name = f'Verdant_Atlas_{seed}_{size}'
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    color, _, _ = atlas_arrays(size, seed)
    image = image_from_array(name, color)
    mat = bpy.data.materials.new(name)
    mat['verdant_generated'] = True
    mat['verdant_atlas'] = True
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = nodes.get('Principled BSDF')
    tex = nodes.new('ShaderNodeTexImage')
    tex.image = image
    tex.interpolation = 'Closest'
    links.new(tex.outputs['Color'], shader.inputs['Base Color'])
    links.new(tex.outputs['Alpha'], shader.inputs['Alpha'])
    if hasattr(mat, 'surface_render_method'):
        mat.surface_render_method = 'DITHERED'
    if hasattr(mat, 'blend_method'):
        mat.blend_method = 'CLIP'
    if hasattr(mat, 'use_backface_culling'):
        mat.use_backface_culling = False
    return mat


def add_leaf_card(base, direction, normal, length, verts, faces, uvs, variant):
    """One alpha-tested quad (2 triangles) instead of a closed 24-triangle leaf."""
    d = direction.normalized()
    n = normal - d * normal.dot(d)
    if n.length < 1e-7:
        n = d.orthogonal()
    side = d.cross(n.normalized()).normalized() * length * 0.5
    tip = d * length
    start = len(verts)
    verts.extend((base - side, base + side, base + tip + side, base + tip - side))
    u0, v0, w, h = leaf_cell(variant)
    uvs.extend(((u0, v0), (u0 + w, v0), (u0 + w, v0 + h), (u0, v0 + h)))
    faces.append((start, start + 1, start + 2, start + 3))


def bark_uv(co):
    """Map a tube UV (u around 0..1, v along) into the atlas bark strip."""
    return BARK_U[0] + (BARK_U[1] - BARK_U[0]) * min(1.0, max(0.0, co[0])), co[1]


def thin(path, stride):
    """Every stride-th path sample, always keeping the last one."""
    if stride <= 1 or len(path) <= 3:
        return path
    kept = path[::stride]
    if kept[-1] is not path[-1]:
        kept.append(path[-1])
    return kept if len(kept) >= 2 else path


def triangles(obj):
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def asset_paths(settings, source):
    """Data-relative and absolute paths for one asset, all derived from Output Folder + Asset Name."""
    folder = Path(bpy.path.abspath(settings.game_folder)) if settings.game_folder else None
    if not folder or not folder.is_dir():
        raise ValueError('Choose an existing Output Folder (a Data folder or a staging copy of one)')
    name = bpy.path.clean_name(settings.game_name or source.name)
    rel = {
        'mesh': f'Meshes/Verdant/{name}.nif',
        'lods': [f'Meshes/LOD/Verdant/{name}_lod_{i}.nif' for i in range(len(LOD_RATIOS))],
        'base_bgsm': f'Materials/Verdant/{name}.bgsm',
        'foliage_bgsm': f'Materials/Verdant/{name}_Foliage.bgsm',
    }
    for key, suffix in (('base', ''), ('atlas', '_Foliage')):
        for kind in ('d', 'n', 's'):
            rel[f'{key}_{kind}'] = f'Textures/Verdant/{name}{suffix}_{kind}'  # no extension
    return folder, name, rel


def game_texture(rel):
    """Texture path as a BGSM stores it: relative to Textures, forward slashes, .dds."""
    return rel.split('/', 1)[1] + '.dds'


def nif_texture(rel):
    """Texture path as a NIF texture set stores it (vanilla: 'textures\\...\\x_d.dds')."""
    return rel.replace('/', '\\') + '.dds'


# ---------------------------------------------------------------------------
# BGSM version 2: one field table drives both reading and writing
# ---------------------------------------------------------------------------

BGSM_FIELDS = [
    ('signature', '4s'), ('version', 'I'), ('tile_flags', 'I'), ('uv', '4f'), ('alpha', 'f'),
    ('blend0', 'B'), ('blend1', 'I'), ('blend2', 'I'), ('alpha_test_ref', 'B'), ('alpha_test', '?'),
    ('z_write', '?'), ('z_test', '?'), ('ssr', '?'), ('wetness_ssr', '?'), ('decal', '?'),
    ('two_sided', '?'), ('decal_no_fade', '?'), ('non_occluder', '?'), ('refraction', '?'),
    ('refraction_falloff', '?'), ('refraction_power', 'f'), ('environment_mapping', '?'),
    ('environment_mask_scale', 'f'), ('grayscale_to_palette', '?'),
    ('diffuse', 's'), ('normal', 's'), ('smooth_spec', 's'), ('greyscale', 's'), ('envmap', 's'),
    ('glow', 's'), ('inner_layer', 's'), ('wrinkles', 's'), ('displacement', 's'),
    ('editor_alpha_ref', '?'), ('rim_lighting', '?'), ('rim_power', 'f'), ('backlight_power', 'f'),
    ('subsurface', '?'), ('subsurface_rolloff', 'f'), ('specular', '?'), ('specular_color', '3f'),
    ('specular_mult', 'f'), ('smoothness', 'f'), ('fresnel_power', 'f'), ('wetness', '6f'),
    ('root_material', 's'), ('aniso_lighting', '?'), ('emit', '?'), ('emit_color', '3f'),
    ('emit_mult', 'f'), ('model_space_normals', '?'), ('external_emittance', '?'), ('back_lighting', '?'),
    ('receive_shadows', '?'), ('hide_secret', '?'), ('cast_shadows', '?'), ('dissolve_fade', '?'),
    ('assume_shadowmask', '?'), ('glowmap', '?'), ('envmap_window', '?'), ('envmap_eye', '?'),
    ('hair', '?'), ('hair_tint', '3f'), ('tree', '?'), ('facegen', '?'), ('skin_tint', '?'),
    ('tessellate', '?'), ('tessellation', '5f'), ('grayscale_to_palette_scale', 'f'), ('skew_specular_alpha', '?'),
]

# Defaults taken from vanilla Fern01.BGSM (textures cleared).
BGSM_DEFAULTS = {
    'signature': b'BGSM', 'version': 2, 'tile_flags': 3, 'uv': (0.0, 0.0, 1.0, 1.0), 'alpha': 1.0,
    'blend0': 0, 'blend1': 6, 'blend2': 7, 'alpha_test_ref': 128, 'alpha_test': False, 'z_write': True,
    'z_test': True, 'ssr': False, 'wetness_ssr': False, 'decal': False, 'two_sided': False,
    'decal_no_fade': False, 'non_occluder': False, 'refraction': False, 'refraction_falloff': False,
    'refraction_power': 0.0, 'environment_mapping': False, 'environment_mask_scale': 1.0,
    'grayscale_to_palette': False, 'diffuse': '', 'normal': '', 'smooth_spec': '', 'greyscale': '',
    'envmap': '', 'glow': '', 'inner_layer': '', 'wrinkles': '', 'displacement': '',
    'editor_alpha_ref': False, 'rim_lighting': False, 'rim_power': 2.0, 'backlight_power': 0.0,
    'subsurface': False, 'subsurface_rolloff': 0.3, 'specular': True, 'specular_color': (1.0, 1.0, 1.0),
    'specular_mult': 1.0, 'smoothness': 1.0, 'fresnel_power': 5.0, 'wetness': (-1.0,) * 6,
    'root_material': 'Template/defaultTemplate_wet.bgsm', 'aniso_lighting': False, 'emit': False,
    'emit_color': (1.0, 1.0, 1.0), 'emit_mult': 1.0, 'model_space_normals': False,
    'external_emittance': False, 'back_lighting': False, 'receive_shadows': False, 'hide_secret': False,
    'cast_shadows': True, 'dissolve_fade': False, 'assume_shadowmask': False, 'glowmap': False,
    'envmap_window': False, 'envmap_eye': False, 'hair': False, 'hair_tint': (128 / 255,) * 3,
    'tree': False, 'facegen': False, 'skin_tint': False, 'tessellate': False, 'tessellation': (0.0,) * 5,
    'grayscale_to_palette_scale': 0.502, 'skew_specular_alpha': False,
}


def _present(name, values):
    return name != 'emit_color' or values['emit']   # the emit colour is stored only when emit is on


def read_bgsm(raw):
    """Field dict of a version 2 BGSM; raises when the bytes do not match the layout exactly."""
    values, at = {}, 0
    for name, kind in BGSM_FIELDS:
        if not _present(name, values):
            continue
        if kind == 's':
            length, = struct.unpack_from('<I', raw, at)
            values[name] = raw[at + 4:at + 4 + length].rstrip(b'\0').decode('latin1')
            at += 4 + length
        else:
            data = struct.unpack_from('<' + kind, raw, at)
            values[name] = data if len(data) > 1 else data[0]
            at += struct.calcsize('<' + kind)
    if values.get('version') != 2 or at != len(raw):
        raise ValueError(f'Not a version 2 BGSM layout (read {at} of {len(raw)} bytes)')
    return values


def write_bgsm(values):
    fields = dict(BGSM_DEFAULTS, **values)
    out = b''
    for name, kind in BGSM_FIELDS:
        if not _present(name, fields):
            continue
        value = fields[name]
        if kind == 's':
            data = value.encode('latin1') + b'\0'
            out += struct.pack('<I', len(data)) + data
        else:
            out += struct.pack('<' + kind, *(value if isinstance(value, tuple) else (value,)))
    return out


def base_bgsm(rel):
    """Opaque material for the baked base mesh."""
    return write_bgsm({'diffuse': game_texture(rel['base_d']), 'normal': game_texture(rel['base_n']),
                       'smooth_spec': game_texture(rel['base_s']), 'specular_mult': 0.5,
                       'smoothness': 1.0})


def foliage_bgsm(rel):
    """Alpha-tested, two-sided atlas material; flags follow Fern01.BGSM."""
    return write_bgsm({'diffuse': game_texture(rel['atlas_d']), 'normal': game_texture(rel['atlas_n']),
                       'smooth_spec': game_texture(rel['atlas_s']), 'alpha_test': True,
                       'alpha_test_ref': ALPHA_TEST_REF, 'two_sided': True, 'non_occluder': True,
                       'subsurface': True, 'specular_mult': 0.3,
                       'root_material': 'Template/LeafTemplate_Wet.bgsm'})


# ---------------------------------------------------------------------------
# Surface bake: source + moss/dirt into diffuse, normal and smoothness/specular
# ---------------------------------------------------------------------------

def game_base(source, context, owner, tag):
    """Copy of the evaluated source with one new non-overlapping UV map, parented like other layers."""
    graph = context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(source.evaluated_get(graph), depsgraph=graph)
    while mesh.uv_layers:
        mesh.uv_layers.remove(mesh.uv_layers[0])
    mesh.materials.clear()
    mesh.uv_layers.new(name='UVMap')
    obj = bpy.data.objects.new(source.name + '_Verdant_GameBase', mesh)
    context.scene.collection.objects.link(obj)
    obj.parent = source
    obj.matrix_parent_inverse = Matrix.Identity(4)
    setattr(obj, owner, source)
    obj[tag] = 'GameBase'
    with selected_only(context, [obj], obj):
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(island_margin=0.01)
        bpy.ops.uv.pack_islands(rotate=True, margin=0.005)   # fill the square; smart project leaves gaps
        bpy.ops.object.mode_set(mode='OBJECT')
    obj.hide_select = True
    return obj


class selected_only:
    """Context manager: select exactly objects, make active current, then restore the user's selection."""

    def __init__(self, context, objects, active):
        self.context, self.objects, self.active = context, objects, active

    def __enter__(self):
        layer = self.context.view_layer
        self.saved = ([o for o in self.context.selected_objects], layer.objects.active,
                      {o: o.hide_select for o in self.objects})
        for o in self.context.selected_objects:
            o.select_set(False)
        for o in self.objects:
            o.hide_select = False
            o.select_set(True)
        layer.objects.active = self.active

    def __exit__(self, *exc):
        selected, active, hidden = self.saved
        for o in self.context.selected_objects:
            o.select_set(False)
        for o, value in hidden.items():
            if o.name in bpy.data.objects:
                o.hide_select = value
        for o in selected:
            if o.name in self.context.view_layer.objects:
                o.select_set(True)
        self.context.view_layer.objects.active = active


def bake_target_material(image):
    mat = bpy.data.materials.new('.verdant_bake_target')
    mat.use_nodes = True
    node = mat.node_tree.nodes.new('ShaderNodeTexImage')
    node.image = image
    mat.node_tree.nodes.active = node
    return mat


def bake_pass(context, target, sources, kind, image, extrusion, **options):
    """Selected-to-active bake from sources into image on target's single material."""
    mat = bake_target_material(image)
    target.data.materials.clear()
    target.data.materials.append(mat)
    try:
        with selected_only(context, list(sources) + [target], target):
            bpy.ops.object.bake(type=kind, use_selected_to_active=True, cage_extrusion=extrusion,
                                margin=8, target='IMAGE_TEXTURES', use_clear=True, **options)
    finally:
        target.data.materials.clear()
        bpy.data.materials.remove(mat)


def coverage_materials(shell):
    """Temporary (colour, mask) materials for a moss/dirt shell, built from its own coverage network."""
    original = shell.data.materials[0]
    pair = []
    for kind in ('color', 'mask'):
        mat = original.copy()
        mat.name = f'.verdant_bake_{kind}'
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        mix = nodes.get('Verdant Coverage Mask')
        output = next(n for n in nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output)
        if kind == 'color':
            links.new(mix.inputs[2].links[0].from_socket, output.inputs['Surface'])
        else:
            emit = nodes.new('ShaderNodeEmission')
            links.new(mix.inputs[0].links[0].from_socket, emit.inputs['Color'])
            links.new(emit.outputs[0], output.inputs['Surface'])
        pair.append(mat)
    return pair


def pixels(image):
    import numpy as np
    data = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(data)
    return data.reshape(image.size[1], image.size[0], 4)


def bake_surface(source, context, settings, base, layers, rel, folder):
    """Bake source appearance and moss/dirt coverage onto base; write _d/_n/_s PNGs. Returns their paths."""
    import numpy as np
    size = int(settings.bake_size)
    scene = context.scene
    saved = (scene.render.engine, scene.cycles.samples, scene.render.bake.use_selected_to_active)
    scratch = []

    def blank(name, non_color, fill):
        image = bpy.data.images.new(name, size, size, alpha=True)
        if non_color:
            image.colorspace_settings.name = 'Non-Color'
        image.generated_color = fill
        scratch.append(image)
        return image

    try:
        scene.render.engine = 'CYCLES'
        scene.cycles.samples = 4
        span = max(source.dimensions) or 1.0
        extrusion = span * 0.002
        color = blank('.verdant_color', False, (0.5, 0.5, 0.5, 1))
        rough = blank('.verdant_rough', True, (0.8, 0.8, 0.8, 1))
        normal = blank('.verdant_normal', True, (0.5, 0.5, 1, 1))
        bake_pass(context, base, [source], 'DIFFUSE', color, extrusion, pass_filter={'COLOR'})
        bake_pass(context, base, [source], 'ROUGHNESS', rough, extrusion)
        bake_pass(context, base, [source], 'NORMAL', normal, extrusion, normal_space='TANGENT',
                  normal_g='NEG_Y' if settings.normal_convention == 'DIRECTX' else 'POS_Y')
        d = pixels(color)
        r = pixels(rough)[..., 0]
        spec = np.full(r.shape, 0.4, np.float32)
        for role in ('Dirt', 'Moss'):           # dirt first, moss painted over it
            shell = layers.get(role)
            if not shell:
                continue
            reach = span * settings.surface_offset * 2.5 + extrusion   # moss sits at 2x the offset
            tint, cover = blank('.verdant_tint', False, (0, 0, 0, 1)), blank('.verdant_cover', True, (0, 0, 0, 1))
            original = shell.data.materials[0]
            color_mat, mask_mat = coverage_materials(shell)
            try:
                shell.data.materials[0] = color_mat
                bake_pass(context, base, [shell], 'DIFFUSE', tint, reach, pass_filter={'COLOR'})
                shell.data.materials[0] = mask_mat
                bake_pass(context, base, [shell], 'EMIT', cover, reach)
            finally:
                shell.data.materials[0] = original
                bpy.data.materials.remove(color_mat)
                bpy.data.materials.remove(mask_mat)
            a = np.clip(pixels(cover)[..., :1], 0, 1)
            d[..., :3] = d[..., :3] * (1 - a) + pixels(tint)[..., :3] * a
            r = r * (1 - a[..., 0]) + 0.98 * a[..., 0]
            spec = spec * (1 - a[..., 0]) + 0.05 * a[..., 0]
        d[..., 3] = 1.0
        s = np.zeros_like(d)
        s[..., 0], s[..., 1], s[..., 3] = spec, 1.0 - r, 1.0
        written = {}
        for key, array, non_color in (('base_d', d, False), ('base_n', pixels(normal), True), ('base_s', s, True)):
            written[key] = save_png(folder, rel[key], array, non_color)
        return written
    finally:
        scene.render.engine, scene.cycles.samples, scene.render.bake.use_selected_to_active = saved
        for image in scratch:
            bpy.data.images.remove(image)


def save_png(folder, rel, array, non_color):
    path = folder / (rel + '.png')
    path.parent.mkdir(parents=True, exist_ok=True)
    image = bpy.data.images.new('.verdant_out', array.shape[1], array.shape[0], alpha=True)
    try:
        if non_color:
            image.colorspace_settings.name = 'Non-Color'
        image.pixels.foreach_set(array.ravel())
        image.filepath_raw = str(path)
        image.file_format = 'PNG'
        image.save()
    finally:
        bpy.data.images.remove(image)
    return path


def to_dds(texconv, png, rel_key):
    """Convert one PNG with Microsoft texconv; returns the DDS path or None when texconv is not set."""
    if not texconv:
        return None
    fmt = 'BC7_UNORM' if rel_key.endswith('_d') else 'BC5_UNORM'
    srgb = ['-srgb'] if rel_key.endswith('_d') else []
    subprocess.run([texconv, '-nologo', '-y', '-m', '0', '-f', fmt, *srgb, '-o', str(png.parent), str(png)],
                   check=True, capture_output=True)
    return png.with_suffix('.dds')


# ---------------------------------------------------------------------------
# Geometry for export
# ---------------------------------------------------------------------------

def merged(parts, name):
    """One mesh from (mesh, matrix) pairs, transformed and keeping each part's active UV map."""
    bm = bmesh.new()
    try:
        uv_layer = bm.loops.layers.uv.new('UVMap')
        for data, matrix in parts:
            part = bmesh.new()
            part.from_mesh(data)
            part.transform(matrix)
            source_uv = part.loops.layers.uv.active
            mapping = {}
            for v in part.verts:
                mapping[v] = bm.verts.new(v.co)
            for f in part.faces:
                try:
                    new = bm.faces.new([mapping[v] for v in f.verts])
                except ValueError:   # duplicate face (decimation can leave one); skip it
                    continue
                new.smooth = f.smooth
                if source_uv:
                    for a, b in zip(f.loops, new.loops):
                        b[uv_layer].uv = a[source_uv].uv
            part.free()
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        return mesh
    finally:
        bm.free()


def world_mesh(objects, name):
    """Every object's geometry in world space (the space Auto Collision exports in)."""
    return merged([(obj.data, obj.matrix_world) for obj in objects], name)


def shape_arrays(mesh):
    """(verts, tris, uvs, normals) split per unique vertex/UV pair, as NIF shapes need."""
    mesh.calc_loop_triangles()
    uv = mesh.uv_layers.active
    index, verts, uvs, normals, tris = {}, [], [], [], []
    for tri in mesh.loop_triangles:
        corners = []
        for loop, vert in zip(tri.loops, tri.vertices):
            co = tuple(uv.data[loop].uv) if uv else (0.0, 0.0)
            normal = tuple(mesh.vertices[vert].normal) if tri.use_smooth else tuple(tri.normal)
            key = (vert, round(co[0], 6), round(co[1], 6), normal if not tri.use_smooth else None)
            if key not in index:
                index[key] = len(verts)
                verts.append(tuple(mesh.vertices[vert].co))
                uvs.append((co[0], 1.0 - co[1]))   # NIF V runs top to bottom
                normals.append(normal)
            corners.append(index[key])
        tris.append(tuple(corners))
    if len(verts) > 65535:
        raise ValueError(f'{len(verts):,} vertices in one shape exceeds the NIF limit of 65,535; lower the triangle budget')
    return verts, tris, uvs, normals


def thinned_cards(mesh, keep):
    """Copy of a card mesh keeping every n-th card (each card is one quad)."""
    step = max(1, round(1 / keep))
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        doomed = [f for i, f in enumerate(bm.faces) if i % step]
        bmesh.ops.delete(bm, geom=doomed, context='FACES')
        out = bpy.data.meshes.new(mesh.name + '_lod')
        bm.to_mesh(out)
        return out
    finally:
        bm.free()


def decimated(mesh, ratio, context):
    temp = bpy.data.objects.new('.verdant_lod', mesh)
    context.scene.collection.objects.link(temp)
    try:
        mod = temp.modifiers.new('LOD', 'DECIMATE')
        mod.ratio = ratio
        mod.use_collapse_triangulate = True
        graph = context.evaluated_depsgraph_get()
        graph.update()
        return bpy.data.meshes.new_from_object(temp.evaluated_get(graph), depsgraph=graph)
    finally:
        bpy.data.objects.remove(temp, do_unlink=True)


# ---------------------------------------------------------------------------
# NIF writing
# ---------------------------------------------------------------------------

def find_module(suffix, attribute):
    for name, module in tuple(sys.modules.items()):
        if module and (name == suffix or name.endswith('.' + suffix)) and hasattr(module, attribute):
            return module
    return None


def nifly():
    module = find_module('io_scene_nifly', 'bl_info')
    if not module or tuple(module.bl_info.get('version', ())) < (29, 1, 0):
        raise ValueError('Enable PyNifly 29.1.0 or newer')
    return importlib.import_module(module.__name__ + '.pyn.pynifly'), module


def auto_collision():
    module = find_module('fo4_auto_collision', 'export_nif')
    if not module or tuple(module.bl_info.get('version', ())) < (1, 1, 0):
        raise ValueError('Enable Fallout 4 Auto Collision 1.1 or newer; it writes the root, BSX flags and collision')
    return module


def shader_material(name, bgsm_rel, textures, preview=None):
    """Material whose custom properties make PyNifly write the BGSM name and texture set."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat['BS_Shader_Block_Name'] = 'BSLightingShaderProperty'
    mat['BSLSP_Shader_Name'] = bgsm_rel.replace('/', '\\')
    for slot, rel in textures.items():
        mat['BSShaderTextureSet_' + slot] = nif_texture(rel)
    if preview:
        tex = mat.node_tree.nodes.new('ShaderNodeTexImage')
        tex.image = preview
        mat.node_tree.links.new(tex.outputs['Color'], mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'])
    return mat


def append_shape(pyn, path, name, mesh, bgsm_rel, textures, flags, alpha):
    """Add one BSTriShape to an existing NIF under its root; rewrite the file only after it saves."""
    verts, tris, uvs, normals = shape_arrays(mesh)
    with pyn.NifFile(str(path)) as nif:
        shape = nif.createShapeFromData(name, verts, tris, uvs, normals,
                                        use_type=pyn.PynBufferTypes.BSTriShapeBufType, parent=nif.rootNode)
        shape.shader.name = bgsm_rel.replace('/', '\\')
        for slot, rel in textures.items():
            shape.set_texture(slot, nif_texture(rel))
        shape.shader.properties.Shader_Flags_1, shape.shader.properties.Shader_Flags_2 = flags
        shape.save_shader_attributes()
        if alpha:
            shape.has_alpha_property = True
            shape.alpha_property.properties.flags = NIF_ALPHA_FLAGS
            shape.alpha_property.properties.threshold = ALPHA_TEST_REF
            shape.save_alpha_property()
        fd, temp = tempfile.mkstemp(prefix='.verdant-', suffix='.nif', dir=Path(path).parent)
        os.close(fd)
        try:
            nif.filepath = temp
            nif.save()
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
    return len(tris)


@contextlib.contextmanager
def staged_nif(path):
    """Yield a unique temporary .nif path beside path; move it onto path only if the block succeeds.

    On any failure the temporary file is removed and the previous file at path is left untouched.
    """
    path = Path(path)
    fd, temp = tempfile.mkstemp(prefix=f'.verdant-{path.stem}-', suffix='.nif', dir=path.parent)
    os.close(fd)
    temp = Path(temp)
    temp.unlink()   # writers must create it themselves, so their "file exists" checks stay meaningful
    try:
        yield temp
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def export_plain(context, obj, path, root_name):
    """PyNifly export of one visible object under a BSFadeNode root, without collision (LOD meshes)."""
    copies = []
    try:
        root = bpy.data.objects.new(root_name, None)
        copies.append(root)
        context.scene.collection.objects.link(root)
        root['pynRoot'] = True
        root['pynBlockName'] = 'BSFadeNode'
        obj.parent = root
        with selected_only(context, [root, obj], obj):
            result = bpy.ops.export_scene.pynifly(
                filepath=str(path), target_game='FO4', intuit_defaults=False, export_modifiers=False,
                export_animations=False, write_tris=False, export_full_precision=True, blender_xf=False)
        if 'CANCELLED' in result or not path.exists() or path.stat().st_size == 0:
            raise ValueError(f'PyNifly could not write {path.name}')
    finally:
        obj.parent = None
        for o in copies:
            bpy.data.objects.remove(o, do_unlink=True)


def visible_object(context, name, mesh, mat):
    obj = bpy.data.objects.new(name, mesh)
    context.scene.collection.objects.link(obj)
    mesh.materials.clear()
    mesh.materials.append(mat)
    return obj


def validate(pyn, path, expect_collision, foliage_triangles):
    """Read a written NIF back: two shapes, BGSM names, alpha on foliage only, collision as expected."""
    with pyn.NifFile(str(path)) as nif:
        return validate_open(nif, path, expect_collision, foliage_triangles)


def validate_open(nif, path, expect_collision, foliage_triangles):
    shapes = {s.name: s for s in nif.shapes}
    if len(shapes) != 2:
        raise ValueError(f'{path.name}: expected base and foliage shapes, found {list(shapes)}')
    foliage = next(s for s in nif.shapes if s.name.endswith('Foliage'))
    base = next(s for s in nif.shapes if s is not foliage)
    if not (foliage.has_alpha_property and foliage.alpha_property.properties.threshold == ALPHA_TEST_REF):
        raise ValueError(f'{path.name}: foliage is missing its alpha test')
    if base.has_alpha_property:
        raise ValueError(f'{path.name}: base mesh should be opaque')
    if len(foliage.tris) != foliage_triangles:
        raise ValueError(f'{path.name}: foliage triangles changed on save')
    nodes = list(nif.nodes.values()) + list(nif.shapes)
    collisions = [n.collision_object for n in nodes if getattr(n, 'collision_object', None)]
    if len(collisions) != (1 if expect_collision else 0):
        raise ValueError(f'{path.name}: expected {int(expect_collision)} collision objects, found {len(collisions)}')
    return {'shapes': {s.name: {'triangles': len(s.tris), 'material': s.shader.name,
                                'alpha_test': s.has_alpha_property} for s in nif.shapes},
            'collision': bool(collisions)}
