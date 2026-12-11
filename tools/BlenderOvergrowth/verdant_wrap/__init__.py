"""Verdant Wrap: deterministic surface-wrapped vines and removable weathering."""

bl_info = {
    'name': 'Verdant Wrap - Vines, Moss and Dirt',
    'author': 'Taavi / Codex',
    'version': (1, 3, 0),
    'blender': (4, 1, 0),
    'location': 'Object Properties > Verdant Wrap',
    'description': 'Generate leafy vines, roots, branches and moss/dirt; bake and export them for Fallout 4',
    'category': 'Object',
}

import bisect
import json
import math
import random
import textwrap

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy_extras.io_utils import ImportHelper
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from . import game

OWNER = 'verdant_source'
TAG = 'verdant_role'
MASK = 'VerdantEligibility'
_busy = set()
APPEARANCE = {
    'Vines': ('vine_material', 'vine_image', 'vine_texture_scale'),
    'Leaves': ('leaf_material', 'leaf_image', 'leaf_texture_scale'),
    'Moss': ('moss_material', 'moss_image', 'moss_texture_scale'),
    'Roots': ('root_material', 'root_image', 'root_texture_scale'),
    'Branches': ('branch_material', 'branch_image', 'branch_texture_scale'),
}
TUBE_ROLES = {'Vines', 'Roots', 'Branches'}


class Tuned:
    """Read-through view of the settings with some values overridden (game-output budget passes)."""

    def __init__(self, base, **overrides):
        self._base, self._overrides = base, overrides

    def __getattr__(self, name):
        return self._overrides[name] if name in self._overrides else getattr(self._base, name)


def release_material(mat):
    if mat and mat.users == 0 and mat.get('verdant_generated'):
        # A selected default may itself be used as a custom preset.
        if not any(getattr(getattr(obj, 'verdant', None), fields[0], None) == mat
                   for obj in bpy.data.objects for fields in APPEARANCE.values()):
            bpy.data.materials.remove(mat)


def generated(source):
    return [o for o in bpy.data.objects if getattr(o, OWNER, None) == source]


def discard(obj):
    mesh = obj.data if obj.type == 'MESH' else None
    materials = list(mesh.materials) if mesh else []
    bpy.data.objects.remove(obj, do_unlink=True)
    if mesh and mesh.users == 0:
        bpy.data.meshes.remove(mesh)
    for material in materials:
        release_material(material)


def remove(source):
    for obj in generated(source):
        discard(obj)


class Surface:
    def __init__(self, source, context):
        if not source or source.type != 'MESH' or getattr(source, OWNER, None):
            raise ValueError('Select the original mesh object')
        if context.mode != 'OBJECT':
            raise ValueError('Switch to Object Mode first')
        if source.library or source.override_library or source.data.library:
            raise ValueError('Make the object and mesh local first')
        if abs(source.matrix_world.determinant()) < 1e-12:
            raise ValueError('Zero scale cannot produce a valid surface')
        graph = context.evaluated_depsgraph_get()
        if any(i.is_instance and i.parent and i.parent.original == source for i in graph.object_instances):
            raise ValueError('Realize geometry instances first')
        self.source = source
        self.mesh = bpy.data.meshes.new_from_object(
            source.evaluated_get(graph), preserve_all_data_layers=True, depsgraph=graph)
        try:
            if len(self.mesh.vertices) > 200000 or len(self.mesh.polygons) > 200000:
                raise ValueError('Use a mesh below 200,000 vertices/faces, or a lower-detail proxy')
            self.mesh.transform(source.matrix_world)
            if source.matrix_world.determinant() < 0:
                self.mesh.flip_normals()
            self.mesh.update()
            self.mesh.calc_loop_triangles()
            self.verts = [v.co.copy() for v in self.mesh.vertices]
            self.faces = [tuple(p.vertices) for p in self.mesh.loop_triangles if p.area > 1e-14]
            self.smooth = [self.mesh.polygons[p.polygon_index].use_smooth
                           for p in self.mesh.loop_triangles if p.area > 1e-14]
            uv = self.mesh.uv_layers.active
            self.uv_faces = [[tuple(uv.data[i].uv) for i in p.loops]
                             for p in self.mesh.loop_triangles if p.area > 1e-14] if uv else None
            if not self.faces or any(not all(math.isfinite(c) for c in v) for v in self.verts):
                raise ValueError('Mesh needs finite coordinates and nonzero-area faces')
            self.normals = [v.normal.copy().normalized() for v in self.mesh.vertices]
            used = {i for face in self.faces for i in face}
            self.lo = Vector(tuple(min(self.verts[j][i] for j in used) for i in range(3)))
            self.hi = Vector(tuple(max(self.verts[j][i] for j in used) for i in range(3)))
            self.center = (self.lo + self.hi) * 0.5
            self.extent = self.hi - self.lo
            self.size = max(self.extent)
            if self.size < 1e-7:
                raise ValueError('Mesh is too small to generate overgrowth')
            self.tree = BVHTree.FromPolygons(self.verts, self.faces, all_triangles=True)
        except Exception:
            self.close()
            raise

    def close(self):
        bpy.data.meshes.remove(self.mesh)


def material(name, color):
    mat = bpy.data.materials.new('Verdant_' + name)
    mat['verdant_generated'] = True
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    return mat


def copied_material(base):
    mat = base.copy()
    mat.name = 'Verdant_' + base.name
    mat.use_fake_user = False
    mat['verdant_generated'] = True
    mat.use_nodes = True
    return mat


def image_override(mat, image, scale, use_uv):
    """Only edit our own copy/default; never modify the selected material or image."""
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if not shader:
        raise ValueError('Image overrides need a top-level Principled BSDF; clear the image or choose another material')
    coords = nodes.new('ShaderNodeTexCoord')
    mapping = nodes.new('ShaderNodeVectorMath')
    mapping.operation = 'SCALE'
    mapping.inputs['Scale'].default_value = scale
    links.new(coords.outputs['UV' if use_uv else 'Generated'], mapping.inputs[0])
    tex = nodes.new('ShaderNodeTexImage')
    tex.name = 'Verdant Base Color Image'
    tex.label = 'Live base color override'
    tex.image = image
    tex.extension = 'REPEAT'
    if not use_uv:
        tex.projection = 'BOX'
        tex.projection_blend = 0.2
    links.new(mapping.outputs[0], tex.inputs[0])
    links.new(tex.outputs['Color'], shader.inputs['Base Color'])
    links.new(tex.outputs['Alpha'], shader.inputs['Alpha'])
    if hasattr(mat, 'surface_render_method'):
        mat.surface_render_method = 'DITHERED'
    elif hasattr(mat, 'blend_method'):
        mat.blend_method = 'HASHED'


def plant_material(name, color, size, base=None, image=None, scale=1.0, use_uv=True):
    if base:
        if not image:
            return base
        mat = copied_material(base)
        try:
            image_override(mat, image, scale, use_uv)
            return mat
        except Exception:
            release_material(mat)
            raise
    mat = material(name, color)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = nodes.get('Principled BSDF')
    shader.inputs['Roughness'].default_value = 0.76
    tex = nodes.new('ShaderNodeTexNoise')
    tex.inputs['Scale'].default_value = 18
    tex.inputs['Detail'].default_value = 3
    coords = nodes.new('ShaderNodeTexCoord')
    links.new(coords.outputs['Generated'], tex.inputs['Vector'])
    ramp = nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (*[c * 0.38 for c in color], 1)
    ramp.color_ramp.elements[1].color = (*[min(1, c * 1.4) for c in color], 1)
    links.new(tex.outputs['Fac'], ramp.inputs[0])
    links.new(ramp.outputs['Color'], shader.inputs['Base Color'])
    bump = nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.2
    bump.inputs['Distance'].default_value = size * 0.0002
    links.new(tex.outputs['Fac'], bump.inputs['Height'])
    links.new(bump.outputs[0], shader.inputs['Normal'])
    if image:
        image_override(mat, image, scale, use_uv)
    return mat


def weather_material(role, color, coverage, patch_scale, seed, size,
                     base=None, image=None, scale=1.0, use_uv=False):
    mat = copied_material(base) if base else material(role, color)
    if hasattr(mat, 'surface_render_method'):
        mat.surface_render_method = 'DITHERED'
    elif hasattr(mat, 'blend_method'):
        mat.blend_method = 'HASHED'
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    output = next((n for n in nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None)
    if not output:
        output = nodes.new('ShaderNodeOutputMaterial')
    shader = nodes.get('Principled BSDF')
    if not base:
        shader.inputs['Roughness'].default_value = 0.98
    if image:
        try:
            image_override(mat, image, scale, use_uv)
        except Exception:
            release_material(mat)
            raise
    surface = output.inputs['Surface']
    if surface.is_linked:
        base_surface = surface.links[0].from_socket
    else:
        fallback = nodes.new('ShaderNodeBsdfPrincipled')
        fallback.inputs['Base Color'].default_value = mat.diffuse_color
        base_surface = fallback.outputs[0]
    coords = nodes.new('ShaderNodeTexCoord')
    mapping = nodes.new('ShaderNodeVectorMath')
    mapping.operation = 'ADD'
    mapping.inputs[1].default_value = (seed * 0.313, seed * 0.173, seed * 0.479)
    links.new(coords.outputs['Generated'], mapping.inputs[0])
    noise = nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = patch_scale
    noise.inputs['Detail'].default_value = 4
    noise.inputs['Roughness'].default_value = 0.7
    links.new(mapping.outputs[0], noise.inputs['Vector'])
    eligibility = nodes.new('ShaderNodeAttribute')
    eligibility.attribute_name = MASK
    # Density is a noise threshold. The tiny overshoot allows a fully opaque
    # result at 100% coverage with the directional bias disabled.
    density = nodes.new('ShaderNodeMath')
    density.operation = 'MULTIPLY'
    density.inputs[1].default_value = coverage * 1.001
    links.new(eligibility.outputs['Fac'], density.inputs[0])
    contrast = nodes.new('ShaderNodeMapRange')
    contrast.inputs['From Min'].default_value = 0.25
    contrast.inputs['From Max'].default_value = 0.75
    links.new(noise.outputs['Fac'], contrast.inputs['Value'])
    mask = nodes.new('ShaderNodeMath')
    mask.operation = 'LESS_THAN'
    links.new(contrast.outputs['Result'], mask.inputs[0])
    links.new(density.outputs[0], mask.inputs[1])
    tint = nodes.new('ShaderNodeValToRGB')
    tint.color_ramp.elements[0].color = (*[c * 0.35 for c in color], 1)
    tint.color_ramp.elements[1].color = (*[min(c * 1.6, 1) for c in color], 1)
    links.new(noise.outputs['Fac'], tint.inputs[0])
    if not base and not image:
        links.new(tint.outputs[0], shader.inputs['Base Color'])
    fine = nodes.new('ShaderNodeTexNoise')
    fine.inputs['Scale'].default_value = 160 if role == 'Moss' else 90
    fine.inputs['Detail'].default_value = 3
    links.new(mapping.outputs[0], fine.inputs[0])
    bump = nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.6 if role == 'Moss' else 0.3
    bump.inputs['Distance'].default_value = size * (0.0012 if role == 'Moss' else 0.0004)
    links.new(fine.outputs['Fac'], bump.inputs['Height'])
    if not base:
        links.new(bump.outputs[0], shader.inputs['Normal'])
    transparent = nodes.new('ShaderNodeBsdfTransparent')
    mix = nodes.new('ShaderNodeMixShader')
    mix.name = 'Verdant Coverage Mask'
    links.new(mask.outputs[0], mix.inputs[0])
    links.new(transparent.outputs[0], mix.inputs[1])
    links.new(base_surface, mix.inputs[2])
    links.new(mix.outputs[0], output.inputs['Surface'])
    return mat


def layer_material(settings, role, size, use_uv):
    if settings.game_output and role in game.FOLIAGE_ROLES:
        return game.atlas_material(settings.seed, int(settings.atlas_size))
    if role in APPEARANCE:
        mat_prop, image_prop, scale_prop = APPEARANCE[role]
        args = dict(base=getattr(settings, mat_prop), image=getattr(settings, image_prop),
                    scale=getattr(settings, scale_prop), use_uv=use_uv)
    else:
        args = {}
    if role in TUBE_ROLES or role == 'Leaves':
        color = {'Vines': (0.095, 0.052, 0.019), 'Leaves': (0.07, 0.22, 0.022),
                 'Roots': (0.075, 0.035, 0.012), 'Branches': (0.13, 0.065, 0.025)}[role]
        return plant_material(role, color, size, **args)
    moss = role == 'Moss'
    return weather_material(role, (0.12, 0.22, 0.024) if moss else (0.14, 0.065, 0.022),
                            settings.moss_coverage if moss else settings.dirt_coverage,
                            settings.patch_scale, settings.seed + (0 if moss else 191), size, **args)


def refresh_appearance(source, role):
    """Swap material slots only: no mesh rebuild and no loss of manual geometry edits."""
    changes = []
    try:
        for obj in generated(source):
            if obj.get(TAG) == role:
                mat = layer_material(source.verdant, role, obj.get('verdant_size', max(source.dimensions)),
                                     bool(obj.data.uv_layers))
                changes.append((obj, mat))
    except Exception:
        for _, mat in changes:
            release_material(mat)
        raise
    for obj, mat in changes:
        old = list(obj.data.materials)
        obj.data.materials.clear()
        obj.data.materials.append(mat)
        for previous in old:
            release_material(previous)
        obj.update_tag()


def appearance_changed(settings, role):
    if settings.id_data.as_pointer() in _busy:
        return
    try:
        refresh_appearance(settings.id_data, role)
    except Exception as exc:
        settings.status = str(exc)
        print('Verdant Wrap:', exc)


def vines_appearance_changed(self, context):
    appearance_changed(self, 'Vines')


def leaves_appearance_changed(self, context):
    appearance_changed(self, 'Leaves')


def moss_appearance_changed(self, context):
    appearance_changed(self, 'Moss')


def roots_appearance_changed(self, context):
    appearance_changed(self, 'Roots')


def branches_appearance_changed(self, context):
    appearance_changed(self, 'Branches')


def mesh_object(surface, role, vertices, faces, mat, pending, vertex_uvs=None, face_uvs=None, atlas=False):
    mesh = bpy.data.meshes.new('Verdant_' + role)
    obj = bpy.data.objects.new(surface.source.name + '_Verdant_' + role, mesh)
    pending.append(obj)
    bpy.context.scene.collection.objects.link(obj)
    inv = surface.source.matrix_world.inverted()
    mesh.from_pydata([inv @ Vector(v) for v in vertices], [], faces)
    mesh.update()
    mesh.materials.append(mat)
    if vertex_uvs is not None or face_uvs is not None:
        uv = mesh.uv_layers.new(name='UVMap')
        for polygon in mesh.polygons:
            coords = (face_uvs[polygon.index] if face_uvs is not None else
                      [vertex_uvs[i] for i in polygon.vertices])
            seam = role in TUBE_ROLES and max(c[0] for c in coords) - min(c[0] for c in coords) > 0.5
            for loop, co in zip(polygon.loop_indices, coords):
                co = (co[0] + (1 if seam and co[0] < 0.5 else 0), co[1])
                uv.data[loop].uv = game.bark_uv(co) if atlas and role in TUBE_ROLES else co
    for index, p in enumerate(mesh.polygons):
        p.use_smooth = True if role in TUBE_ROLES or role == 'Leaves' else surface.smooth[index]
    obj.parent = surface.source
    obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.matrix_basis = Matrix.Identity(4)
    setattr(obj, OWNER, surface.source)
    obj[TAG] = role
    obj['verdant_size'] = surface.size
    obj.hide_select = True
    return obj


def wrap_paths(surface, settings):
    rng = random.Random(settings.seed)
    axis = {'X': 0, 'Y': 1, 'Z': 2}.get(settings.axis)
    if axis is None:
        axis = max((2, 1, 0), key=lambda i: surface.extent[i])
    a, b = [i for i in range(3) if i != axis]
    radial_size = math.hypot(surface.extent[a], surface.extent[b]) * 0.7 + surface.size * 0.1
    count = settings.samples
    paths = []
    for vine in range(settings.vine_count):
        phase = (vine / settings.vine_count) * math.tau + rng.uniform(-0.6, 0.6)
        height_start = rng.uniform(0.0, 0.12)
        height_end = rng.uniform(0.88, 1.0)
        turn_count = settings.turns * rng.uniform(0.82, 1.18)
        path = []
        for i in range(count + 1):
            t = i / count
            angle = phase + t * math.tau * turn_count + 0.13 * math.sin(t * 15 + phase)
            direction = Vector((0, 0, 0))
            direction[a], direction[b] = math.cos(angle), math.sin(angle)
            query = surface.center + direction * radial_size
            query[axis] = surface.lo[axis] + surface.extent[axis] * (height_start + t * (height_end - height_start))
            pos, normal, _, _ = surface.tree.ray_cast(query, -direction, radial_size * 2.1)
            # Open/flat surfaces may not intersect a radial ray; project to the nearest surface.
            if pos is None:
                pos, normal, _, _ = surface.tree.find_nearest(query)
            if pos is None:
                continue
            step = max(surface.size / count, radial_size * math.tau * turn_count / count)
            if path:
                gap = (pos - path[-1][0]).length
                if gap > step * 3.0:
                    if len(path) > 2:
                        paths.append(path)
                    path = []
                elif gap < surface.size * 0.0002:
                    continue
            path.append((pos.copy(), normal.copy().normalized()))
        if len(path) > 2:
            paths.append(path)
    return paths


def add_tube(path, radius, sides, verts, faces, uvs, lift=1.7, tip_radius=0.35, taper_lift=False):
    start = len(verts)
    distance = 0.0
    for i, (pos, normal) in enumerate(path):
        if i:
            distance += (pos - path[i - 1][0]).length
        tangent = path[min(i + 1, len(path) - 1)][0] - path[max(0, i - 1)][0]
        tangent.normalize()
        u = normal - tangent * normal.dot(tangent)
        if u.length < 1e-7:
            u = tangent.orthogonal()
        u.normalize()
        v = tangent.cross(u).normalized()
        taper = 1.0 - (1.0 - tip_radius) * (i / max(1, len(path) - 1)) ** 1.7
        center = pos + normal * radius * lift * (taper if taper_lift else 1.0)
        for side in range(sides):
            angle = side * math.tau / sides
            verts.append(center + (u * math.cos(angle) + v * math.sin(angle)) * radius * taper)
            uvs.append((side / sides, distance / (math.tau * radius)))
        if i:
            for side in range(sides):
                n = (side + 1) % sides
                curr = start + i * sides
                prev = curr - sides
                faces.append((prev + side, prev + n, curr + n, curr + side))
    faces.append(tuple(start + j for j in reversed(range(sides))))
    end = start + (len(path) - 1) * sides
    faces.append(tuple(end + j for j in range(sides)))


def add_leaf(base, direction, normal, length, verts, faces, uvs):
    # A closed, pointed blade: no alpha cards or external textures needed.
    d = direction.normalized()
    n = normal - d * normal.dot(d)
    if n.length < 1e-7:
        n = d.orthogonal()
    n.normalize()
    side = d.cross(n).normalized()
    outline = []
    for sign, stations in ((1, (0, 0.16, 0.32, 0.52, 0.72, 0.88, 1)),
                           (-1, (0.88, 0.72, 0.52, 0.32, 0.16))):
        for t in stations:
            width = math.sin(math.pi * t) ** 0.85 * length * 0.31
            outline.append(base + d * length * t + side * sign * width + n * length * 0.035 * math.sin(t * math.pi))
            uvs.append((0.5 + sign * width / (length * 0.62), t))
    start = len(verts)
    verts.extend(outline)
    top = len(verts)
    verts.append(base + d * length * 0.48 + n * length * 0.10)
    bottom = len(verts)
    verts.append(base + d * length * 0.48 - n * length * 0.015)
    uvs.extend(((0.5, 0.48), (0.5, 0.48)))
    for j in range(len(outline)):
        nxt = (j + 1) % len(outline)
        faces.append((top, start + j, start + nxt))
        faces.append((bottom, start + nxt, start + j))


def scatter_leaves(surface, settings, path, radius, rng, leaves, lift=1.7):
    distances = [0.0]
    for i in range(1, len(path)):
        distances.append(distances[-1] + (path[i][0] - path[i - 1][0]).length)
    spacing = surface.size * settings.leaf_spacing
    at = spacing * rng.uniform(0.1, 0.9)
    alternate = 1
    while settings.leaves and at < distances[-1]:
        if leaves['count'] >= 20000:
            raise ValueError('Leaf budget exceeded (20,000); increase Leaf Spacing')
        index = min(len(path) - 1, max(1, bisect.bisect_left(distances, at)))
        amount = (at - distances[index - 1]) / max(1e-9, distances[index] - distances[index - 1])
        pos = path[index - 1][0].lerp(path[index][0], amount)
        normal = path[index - 1][1].lerp(path[index][1], amount).normalized()
        tangent = (path[index][0] - path[index - 1][0]).normalized()
        if abs(normal.dot(tangent)) > 0.95:
            normal = tangent.orthogonal().normalized()
        lateral = normal.cross(tangent).normalized() * alternate
        direction = (lateral * 0.83 + tangent * rng.uniform(0.15, 0.6) + normal * 0.42).normalized()
        length = surface.size * settings.leaf_size * rng.uniform(0.7, 1.25)
        if settings.game_output:
            game.add_leaf_card(pos + normal * radius * lift, direction, normal, length,
                               leaves['vertices'], leaves['faces'], leaves['uvs'], rng.randrange(game.LEAF_VARIANTS))
        else:
            add_leaf(pos + normal * radius * lift, direction, normal, length,
                     leaves['vertices'], leaves['faces'], leaves['uvs'])
        leaves['count'] += 1
        alternate *= -1
        at += spacing * rng.uniform(0.75, 1.25)


def make_vines(surface, settings, pending, leaves):
    paths = wrap_paths(surface, settings)
    if not paths:
        raise ValueError('Could not trace vine paths; try another Wrap Axis or more Path Samples')
    rng = random.Random(settings.seed + 719)
    stemverts, stemfaces, stemuvs = [], [], []
    radius = surface.size * settings.stem_radius
    for path in paths:
        add_tube(game.thin(path, getattr(settings, 'path_stride', 1)), radius, settings.stem_sides,
                 stemverts, stemfaces, stemuvs)
        scatter_leaves(surface, settings, path, radius, rng, leaves)
    mesh_object(surface, 'Vines', stemverts, stemfaces,
                layer_material(settings, 'Vines', surface.size, True), pending, vertex_uvs=stemuvs,
                atlas=settings.game_output)
    return len(paths)


def surface_seeds(surface, count, rng, lower):
    """Area-weighted points in the lower/upper part of the evaluated world mesh."""
    candidates, cumulative = [], []
    total = 0.0
    height = max(surface.extent.z, surface.size * 0.01)
    fallback = []
    for face in surface.faces:
        a, b, c = (surface.verts[i] for i in face)
        cross = (b - a).cross(c - a)
        area = cross.length * 0.5
        if area <= 1e-14:
            continue
        normal = cross.normalized()
        z = ((a.z + b.z + c.z) / 3 - surface.lo.z) / height
        item = (a, b, c, normal, area)
        fallback.append(item)
        if (lower and z <= 0.45 and normal.z > -0.6) or (not lower and z >= 0.3 and normal.z > -0.5):
            candidates.append(item)
    for item in candidates or fallback:
        total += item[4]
        cumulative.append(total)
    pool = candidates or fallback
    for _ in range(count):
        a, b, c, normal, _ = pool[min(len(pool) - 1, bisect.bisect_left(cumulative, rng.random() * total))]
        u = math.sqrt(rng.random())
        v = rng.random()
        yield a * (1 - u) + b * (u * (1 - v)) + c * (u * v), normal.copy()


def root_path(surface, settings, start, normal, radial, length, radius, phase):
    ground = surface.lo.z + surface.size * settings.root_ground_offset
    steps = settings.woody_samples
    step = length / steps
    path = [(start.copy(), normal.copy())]
    pos = start.copy()
    clinging = True
    for i in range(steps):
        sway = Vector((-radial.y, radial.x, 0)) * math.sin(phase + i * 0.45) * settings.woody_variation * 0.4
        if pos.z <= ground + step:
            direction = (radial + sway).normalized()
            candidate = pos + direction * step
            candidate.z = ground
            new_normal = Vector((0, 0, 1))
            hit, _, _, distance = surface.tree.ray_cast(pos + normal * radius * 1.7,
                                                       direction, step)
            if hit is not None and distance > surface.size * 1e-6:
                break
        else:
            wanted = Vector((0, 0, -1)) + radial * settings.root_spread + sway
            direction = wanted - normal * wanted.dot(normal) if clinging else wanted
            if direction.length < 1e-7:
                direction = radial + Vector((0, 0, -0.5))
            direction.normalize()
            candidate = pos + direction * step
            new_normal = normal.copy()
            if clinging:
                nearest, n, _, distance = surface.tree.find_nearest(candidate - normal * step * 0.2)
                if nearest is not None and distance < step * 1.5 and (nearest - pos).length > step * 0.1:
                    candidate, new_normal = nearest, n
                else:
                    clinging = False
                    candidate = pos + wanted.normalized() * step
            candidate.z = max(candidate.z, ground)
        if (candidate - pos).length < surface.size * 1e-7:
            break
        path.append((candidate.copy(), new_normal.normalized()))
        pos, normal = path[-1]
    return path


def free_branch_path(surface, settings, start, normal, heading, length, radius, rng):
    path = [(start.copy(), normal.copy())]
    step = length / settings.woody_samples
    direction = heading.normalized()
    for _ in range(settings.woody_samples):
        noise = Vector(tuple(rng.uniform(-1, 1) for _ in range(3)))
        direction = (direction * 0.9 + heading * 0.06 + Vector((0, 0, settings.branch_upward * 0.10))
                     + noise * settings.woody_variation * 0.09).normalized()
        pos = path[-1][0]
        hit, _, _, _ = surface.tree.ray_cast(pos, direction, step + radius * 0.5)
        if hit is not None:
            break
        path.append((pos + direction * step, normal.copy()))
    return path


def make_wood(surface, settings, role, pending, leaves):
    root = role == 'Roots'
    rng = random.Random(settings.seed + (4021 if root else 8107))
    count = settings.root_count if root else settings.branch_count
    radius = surface.size * (settings.root_radius if root else settings.branch_radius)
    length = surface.size * (settings.root_length if root else settings.branch_length)
    forks = settings.root_forks if root else settings.branch_forks
    paths = []
    for start, normal in surface_seeds(surface, count, rng, lower=root):
        radial = Vector((start.x - surface.center.x, start.y - surface.center.y, 0))
        if radial.length < surface.size * 0.001:
            angle = rng.random() * math.tau
            radial = Vector((math.cos(angle), math.sin(angle), 0))
        radial.normalize()
        if root:
            outward = Vector((normal.x, normal.y, 0))
            if outward.length > 0.1 and radial.dot(outward.normalized()) < 0.2:
                radial = outward.normalized()
        variation = 1 + rng.uniform(-0.3, 0.3) * settings.woody_variation
        if root:
            path = root_path(surface, settings, start, normal, radial, length * variation, radius, rng.random() * math.tau)
        else:
            heading = (normal * 0.8 + Vector((0, 0, 0.3 + settings.branch_upward * 0.6)) + radial * 0.2).normalized()
            path = free_branch_path(surface, settings, start + normal * radius * 0.7,
                                    normal, heading, length * variation, radius, rng)
        if len(path) < 3:
            continue
        if root:
            path[0] = (path[0][0] - normal * radius * 0.35, normal.copy())
        paths.append((path, radius))
        for j in range(forks):
            index = max(1, min(len(path) - 2, int((0.3 + 0.45 * (j + 1) / (forks + 1)) * len(path))))
            origin, frame = path[index]
            child_radius = radius * rng.uniform(0.38, 0.55)
            child_length = length * rng.uniform(0.28, 0.5)
            angle = (1 if j % 2 else -1) * rng.uniform(0.5, 1.1)
            if root:
                lateral = Vector((radial.x * math.cos(angle) - radial.y * math.sin(angle),
                                  radial.x * math.sin(angle) + radial.y * math.cos(angle), 0))
                parent_taper = 1 - 0.955 * (index / (len(path) - 1)) ** 1.7
                child = root_path(surface, settings, origin + frame * (radius * parent_taper - child_radius) * 1.05,
                                  frame, lateral, child_length, child_radius, rng.random() * math.tau)
            else:
                tangent = (path[index + 1][0] - path[index - 1][0]).normalized()
                lateral = tangent.cross(frame)
                if lateral.length < 1e-7:
                    lateral = tangent.orthogonal()
                heading = (tangent * 0.6 + lateral.normalized() * math.sin(angle)
                           + Vector((0, 0, settings.branch_upward * 0.3))).normalized()
                child = free_branch_path(surface, settings, origin, frame, heading, child_length, child_radius, rng)
            if len(child) >= 3:
                paths.append((child, child_radius))
    if not paths:
        raise ValueError(f'No {role.lower()} could grow; adjust length, seed, or ground height')
    vertices, faces, uvs = [], [], []
    for path, r in paths:
        add_tube(game.thin(path, getattr(settings, 'path_stride', 1)), r, settings.woody_sides, vertices, faces, uvs,
                 lift=1.05 if root else 0.0, tip_radius=0.045 if root else 0.10, taper_lift=root)
        if not root and settings.branch_leaves:
            scatter_leaves(surface, settings, path, r, rng, leaves, lift=0.0)
    obj = mesh_object(surface, role, vertices, faces, layer_material(settings, role, surface.size, True),
                      pending, vertex_uvs=uvs, atlas=settings.game_output)
    obj['verdant_path_count'] = len(paths)
    return len(paths)


def make_weather(surface, settings, role, pending):
    moss = role == 'Moss'
    coverage = settings.moss_coverage if moss else settings.dirt_coverage
    if coverage == 0:
        return
    offset = surface.size * settings.surface_offset * (2.0 if moss else 1.0)
    vertices = [p + n * offset for p, n in zip(surface.verts, surface.normals)]
    mat = layer_material(settings, role, surface.size, bool(surface.uv_faces))
    obj = mesh_object(surface, role, vertices, surface.faces, mat, pending, face_uvs=surface.uv_faces)
    attr = obj.data.attributes.new(MASK, 'FLOAT', 'POINT')
    height_range = max(surface.extent.z, surface.size * 0.01)
    # Vertex normals and height are world-based, independent of source rotation/scale.
    for index, (point, normal) in enumerate(zip(surface.verts, surface.normals)):
        if moss:
            preference = 0.42 + 0.58 * max(0.0, normal.z)
            value = 1.0 - settings.moss_upward * (1.0 - preference)
        else:
            height = min(1.0, max(0.0, (point.z - surface.lo.z) / height_range))
            preference = 0.28 + 0.72 * (1.0 - height) ** 0.65
            value = 1.0 - settings.dirt_lower * (1.0 - preference)
        attr.data[index].value = value


def grow(surface, settings, pending):
    """Vines, roots, branches and their leaves. Returns (vines, roots, branches, leaves)."""
    paths, roots, branches = 0, 0, 0
    leaves = {'vertices': [], 'faces': [], 'uvs': [], 'count': 0}
    if settings.vines:
        paths = make_vines(surface, settings, pending, leaves)
    if settings.roots:
        roots = make_wood(surface, settings, 'Roots', pending, leaves)
    if settings.branches:
        branches = make_wood(surface, settings, 'Branches', pending, leaves)
    if leaves['vertices']:
        mesh_object(surface, 'Leaves', leaves['vertices'], leaves['faces'],
                    layer_material(settings, 'Leaves', surface.size, True), pending, vertex_uvs=leaves['uvs'])
    return paths, roots, branches, leaves['count']


def grow_within_budget(surface, settings, pending):
    """Game output: leaf cards and thin stems, thinned further until the foliage fits the triangle budget.

    Each pass that is over budget scales leaf spacing and stem path stride by the overshoot,
    so leaves and stem segments shrink together. Returns (counts, triangles, passes).
    """
    budget = settings.game_triangle_budget
    spacing, stride = 1.0, game.PATH_STRIDE
    for attempt in range(6):
        tuned = Tuned(settings, leaf_spacing=min(0.4, settings.leaf_spacing * spacing),
                      stem_sides=settings.game_stem_sides, woody_sides=settings.game_stem_sides,
                      path_stride=stride)
        batch = []
        try:
            counts = grow(surface, tuned, batch)
        except Exception:
            for obj in batch:
                discard(obj)
            raise
        tris = sum(game.triangles(obj) for obj in batch)
        if tris <= budget or attempt == 5:
            pending.extend(batch)
            return counts, tris, attempt + 1
        for obj in batch:
            discard(obj)
        factor = tris / budget * 1.05
        spacing *= factor
        stride = max(stride + 1, math.ceil(stride * factor))


def rebuild(source, context):
    settings = source.verdant
    if not settings.enabled:
        remove(source)
        settings.status = 'Overgrowth disabled'
        return []
    surface = Surface(source, context)
    pending = []
    old = generated(source)
    try:
        budget_note = ''
        if settings.game_output:
            (paths, roots, branches, leaf_count), tris, passes = grow_within_budget(surface, settings, pending)
            over = tris > settings.game_triangle_budget
            budget_note = (f' Game foliage {tris:,} of {settings.game_triangle_budget:,} triangles'
                           + (' (OVER BUDGET: raise Leaf Spacing or lower counts)' if over else '')
                           + f' after {passes} pass{"es" if passes > 1 else ""}.')
        else:
            paths, roots, branches, leaf_count = grow(surface, settings, pending)
        if settings.moss:
            make_weather(surface, settings, 'Moss', pending)
        if settings.dirt:
            make_weather(surface, settings, 'Dirt', pending)
        for obj in old:
            discard(obj)
        settings.status = (f'{len(pending)} layers; {paths} vines; {roots} roots; {branches} branches; '
                           f'{leaf_count} leaves.{budget_note} Rebuild after edits.')
        return pending
    except Exception:
        for obj in pending:
            discard(obj)
        raise
    finally:
        surface.close()


def bake_game(source, context):
    """Bake source + moss/dirt onto a game copy of the source with its own UVs; write _d/_n/_s PNGs."""
    settings = source.verdant
    if not settings.enabled or not settings.game_output:
        raise ValueError('Enable Automatic Overgrowth and Game Output first')
    if context.mode != 'OBJECT':
        raise ValueError('Switch to Object Mode first')
    folder, name, rel = game.asset_paths(settings, source)
    layers = {o[TAG]: o for o in generated(source)}
    if 'GameBase' in layers:
        discard(layers.pop('GameBase'))
    base = game.game_base(source, context, OWNER, TAG)
    try:
        written = game.bake_surface(source, context, settings, base, layers, rel, folder)
    except Exception:
        discard(base)
        raise
    preview = bpy.data.images.load(str(written['base_d']), check_existing=False)
    base.data.materials.append(game.shader_material(
        f'Verdant_{name}_Game', rel['base_bgsm'],
        {'Diffuse': rel['base_d'], 'Normal': rel['base_n'], 'Specular': rel['base_s']}, preview))
    base.data.materials[0]['verdant_generated'] = True
    settings.status = f'Baked {settings.bake_size} px surface for {name}. Export next.'
    return written


def export_game(source, context):
    """Write the game NIF (Auto Collision root/BSX/collision + baked base + foliage), two LOD NIFs,
    two BGSMs and the textures. Returns the report dict."""
    settings = source.verdant
    layers = {o[TAG]: o for o in generated(source)}
    base = layers.get('GameBase')
    foliage = [layers[r] for r in game.FOLIAGE_ROLES if r in layers]
    if not settings.game_output or not foliage:
        raise ValueError('Enable Game Output and rebuild so there is game foliage to export')
    if not base:
        raise ValueError('Bake the surface first (Bake Surface)')
    pyn, _ = game.nifly()
    collision = game.auto_collision()
    if not source.f4ac.enabled:
        raise ValueError('Enable Automatic Collision on this object; foliage is left out of it automatically')
    folder, name, rel = game.asset_paths(settings, source)
    pngs = {key: folder / (rel[key] + '.png') for key in ('base_d', 'base_n', 'base_s')}
    if not all(path.exists() for path in pngs.values()):
        raise ValueError('Baked textures are missing; run Bake Surface again')
    # Textures: baked base (already written) and the leaf/bark atlas.
    color, normal, spec = game.atlas_arrays(int(settings.atlas_size), settings.seed)
    for key, array, non_color in (('atlas_d', color, False), ('atlas_n', normal, True), ('atlas_s', spec, True)):
        pngs[key] = game.save_png(folder, rel[key], array, non_color)
    texconv = bpy.path.abspath(settings.texconv_path) if settings.texconv_path else ''
    dds = {key: game.to_dds(texconv, path, key) for key, path in pngs.items()}
    # Materials.
    for key, data in (('base_bgsm', game.base_bgsm(rel)), ('foliage_bgsm', game.foliage_bgsm(rel))):
        path = folder / rel[key]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    base_textures = {'Diffuse': rel['base_d'], 'Normal': rel['base_n'], 'Specular': rel['base_s']}
    atlas_textures = {'Diffuse': rel['atlas_d'], 'Normal': rel['atlas_n'], 'Specular': rel['atlas_s']}
    export_mat = game.shader_material('.verdant_export', rel['base_bgsm'], base_textures)
    saved_materials = list(base.data.materials)
    temp_meshes = []
    report = {'asset': name, 'textures_dds': all(dds.values()), 'nifs': {}}
    try:
        base.data.materials.clear()
        base.data.materials.append(export_mat)
        # Full mesh: Auto Collision writes root, BSX and collision from the source surface only.
        main = folder / rel['mesh']
        main.parent.mkdir(parents=True, exist_ok=True)
        # Each NIF is built and validated at a temporary path; the last good file is replaced only then.
        with game.staged_nif(main) as staged:
            collision.export_nif(source, context, str(staged), visible=base)
            foliage_mesh = game.world_mesh(foliage, name + '_Foliage')
            temp_meshes.append(foliage_mesh)
            tris = game.append_shape(pyn, staged, name + '_Foliage', foliage_mesh, rel['foliage_bgsm'],
                                     atlas_textures, game.FOLIAGE_SHADER_FLAGS, alpha=True)
            report['nifs'][rel['mesh']] = game.validate(pyn, staged, True, tris)
        # LOD chain: decimated base, every n-th leaf card, decimated stems; no collision.
        base_world = game.world_mesh([base], name + '_LODBase')
        cards = [o for o in foliage if o[TAG] == 'Leaves']
        stems = [o for o in foliage if o[TAG] != 'Leaves']
        temp_meshes.append(base_world)
        for index, ratio in enumerate(game.LOD_RATIOS):
            lod_base = game.decimated(base_world, ratio, context)
            parts = []
            if cards:
                card_mesh = game.world_mesh(cards, '.cards')
                parts.append((game.thinned_cards(card_mesh, ratio), Matrix.Identity(4)))
                temp_meshes.append(card_mesh)
            if stems:
                stem_mesh = game.world_mesh(stems, '.stems')
                parts.append((game.decimated(stem_mesh, ratio, context), Matrix.Identity(4)))
                temp_meshes.append(stem_mesh)
            lod_foliage = game.merged(parts, f'{name}_lod_{index}_Foliage')
            temp_meshes += [lod_base, lod_foliage] + [m for m, _ in parts]
            path = folder / rel['lods'][index]
            path.parent.mkdir(parents=True, exist_ok=True)
            obj = game.visible_object(context, f'{name}_lod_{index}', lod_base, export_mat)
            with game.staged_nif(path) as staged:
                try:
                    game.export_plain(context, obj, staged, f'{name}_lod_{index}')
                finally:
                    bpy.data.objects.remove(obj, do_unlink=True)
                tris = game.append_shape(pyn, staged, f'{name}_lod_{index}_Foliage', lod_foliage,
                                         rel['foliage_bgsm'], atlas_textures, game.FOLIAGE_SHADER_FLAGS, alpha=True)
                report['nifs'][rel['lods'][index]] = game.validate(pyn, staged, False, tris)
    finally:
        base.data.materials.clear()
        for mat in saved_materials:
            base.data.materials.append(mat)
        bpy.data.materials.remove(export_mat)
        for mesh in temp_meshes:
            if mesh.name in bpy.data.meshes and mesh.users == 0:
                bpy.data.meshes.remove(mesh)
    report['materials'] = [rel['base_bgsm'], rel['foliage_bgsm']]
    report['textures'] = {key: str(path) for key, path in pngs.items()}
    settings.game_report = json.dumps(report)
    full = report['nifs'][rel['mesh']]['shapes']
    settings.status = (f"Exported {name}: " + ', '.join(f"{k} {v['triangles']:,} tris" for k, v in full.items())
                       + f"; LODs {', '.join(str(sum(s['triangles'] for s in report['nifs'][p]['shapes'].values())) for p in rel['lods'])} tris"
                       + ('' if report['textures_dds'] else '. Convert the PNG textures to DDS (see README).'))
    return report


def toggled(self, context):
    source = self.id_data
    key = source.as_pointer()
    if key in _busy:
        return
    _busy.add(key)
    try:
        rebuild(source, context)
    except Exception as exc:
        self.status = str(exc)
        self.enabled = bool(generated(source))
        print('Verdant Wrap:', exc)
    finally:
        _busy.discard(key)


class VERDANT_Settings(bpy.types.PropertyGroup):
    enabled: BoolProperty(name='Automatic Overgrowth', default=False, update=toggled,
                          description='Generate the selected layers now; uncheck to remove them')
    vines: BoolProperty(name='Vines', default=True, update=toggled)
    leaves: BoolProperty(name='Leaves', default=True, update=toggled)
    moss: BoolProperty(name='Moss', default=True, update=toggled)
    dirt: BoolProperty(name='Dirt', default=True, update=toggled)
    roots: BoolProperty(name='Roots', default=False, update=toggled,
                        description='Grow tapered roots down the surface and outward at its base')
    branches: BoolProperty(name='Branches', default=False, update=toggled,
                           description='Grow forked branches outward and upward from the surface')
    vine_material: PointerProperty(name='Vines Material', type=bpy.types.Material, update=vines_appearance_changed)
    leaf_material: PointerProperty(name='Leaves Material', type=bpy.types.Material, update=leaves_appearance_changed)
    moss_material: PointerProperty(name='Moss Material', type=bpy.types.Material, update=moss_appearance_changed)
    root_material: PointerProperty(name='Roots Material', type=bpy.types.Material, update=roots_appearance_changed)
    branch_material: PointerProperty(name='Branches Material', type=bpy.types.Material, update=branches_appearance_changed)
    vine_image: PointerProperty(name='Vines Base Color Image', type=bpy.types.Image, update=vines_appearance_changed)
    leaf_image: PointerProperty(name='Leaves Base Color Image', type=bpy.types.Image, update=leaves_appearance_changed)
    moss_image: PointerProperty(name='Moss Base Color Image', type=bpy.types.Image, update=moss_appearance_changed)
    root_image: PointerProperty(name='Roots Base Color Image', type=bpy.types.Image, update=roots_appearance_changed)
    branch_image: PointerProperty(name='Branches Base Color Image', type=bpy.types.Image, update=branches_appearance_changed)
    vine_texture_scale: FloatProperty(name='Texture Scale', default=1, min=0.01, max=100, update=vines_appearance_changed)
    leaf_texture_scale: FloatProperty(name='Texture Scale', default=1, min=0.01, max=100, update=leaves_appearance_changed)
    moss_texture_scale: FloatProperty(name='Texture Scale', default=1, min=0.01, max=100, update=moss_appearance_changed)
    root_texture_scale: FloatProperty(name='Texture Scale', default=1, min=0.01, max=100, update=roots_appearance_changed)
    branch_texture_scale: FloatProperty(name='Texture Scale', default=1, min=0.01, max=100, update=branches_appearance_changed)
    seed: IntProperty(name='Random Seed', default=7, min=0, max=1000000)
    vine_count: IntProperty(name='Vine Count', default=6, min=1, max=64)
    turns: FloatProperty(name='Wrap Turns', default=1.5, min=0.1, max=12)
    axis: EnumProperty(name='Wrap Axis', items=[('Z', 'Z / Vertical', ''), ('X', 'X', ''),
                       ('Y', 'Y', ''), ('AUTO', 'Longest Axis', '')], default='Z')
    samples: IntProperty(name='Path Samples', default=220, min=40, max=1000,
                         description='More samples follow corners and small details more closely')
    stem_radius: FloatProperty(name='Stem Radius', default=0.0025, min=0.0002, max=0.03,
                               subtype='FACTOR', description='Fraction of the evaluated object longest dimension')
    stem_sides: IntProperty(name='Stem Sides', default=6, min=3, max=12)
    leaf_size: FloatProperty(name='Leaf Size', default=0.055, min=0.005, max=0.25,
                             subtype='FACTOR', description='Fraction of object size')
    leaf_spacing: FloatProperty(name='Leaf Spacing', default=0.04, min=0.008, max=0.4,
                                subtype='FACTOR', description='Fraction of object size')
    root_count: IntProperty(name='Root Count', default=8, min=1, max=64)
    root_length: FloatProperty(name='Root Length', default=0.7, min=0.05, max=2.0, subtype='FACTOR')
    root_radius: FloatProperty(name='Root Radius', default=0.009, min=0.0005, max=0.04, subtype='FACTOR')
    root_forks: IntProperty(name='Forks per Root', default=2, min=0, max=4)
    root_spread: FloatProperty(name='Outward Spread', default=0.6, min=0, max=2.0)
    root_ground_offset: FloatProperty(name='Ground Height Offset', default=0, min=-1, max=1,
                                      subtype='FACTOR', description='Offset from the object minimum world Z, as a fraction of object size')
    branch_count: IntProperty(name='Branch Count', default=5, min=1, max=64)
    branch_length: FloatProperty(name='Branch Length', default=0.42, min=0.05, max=2, subtype='FACTOR')
    branch_radius: FloatProperty(name='Branch Radius', default=0.006, min=0.0005, max=0.04, subtype='FACTOR')
    branch_forks: IntProperty(name='Forks per Branch', default=2, min=0, max=4)
    branch_upward: FloatProperty(name='Upward Growth', default=0.6, min=0, max=1, subtype='FACTOR')
    branch_leaves: BoolProperty(name='Leaves on Branches', default=True,
                                description='Uses the main Leaves toggle, leaf settings and Leaves material')
    woody_samples: IntProperty(name='Samples per Woody Path', default=32, min=8, max=128)
    woody_sides: IntProperty(name='Woody Tube Sides', default=8, min=3, max=12)
    woody_variation: FloatProperty(name='Growth Variation', default=0.6, min=0, max=1, subtype='FACTOR')
    moss_coverage: FloatProperty(name='Moss Coverage', default=0.68, min=0, max=1, subtype='FACTOR')
    dirt_coverage: FloatProperty(name='Dirt Coverage', default=0.55, min=0, max=1, subtype='FACTOR')
    moss_upward: FloatProperty(name='Moss Upward Bias', default=0.7, min=0, max=1, subtype='FACTOR')
    dirt_lower: FloatProperty(name='Dirt Lower Bias', default=0.8, min=0, max=1, subtype='FACTOR')
    patch_scale: FloatProperty(name='Patch Frequency', default=9, min=1, max=100)
    surface_offset: FloatProperty(name='Surface Offset', default=0.0006, min=0.00005, max=0.01,
                                  subtype='FACTOR', description='Fraction of object size; increase if surfaces flicker')
    game_output: BoolProperty(name='Game Output', default=False, update=toggled,
                              description='Fallout 4 mode: alpha-tested leaf cards, thin stems and one shared atlas, '
                                          'kept within the triangle budget')
    game_triangle_budget: IntProperty(name='Foliage Triangle Budget', default=6000, min=100, max=60000,
                                      description='Leaves and stems together; leaf spacing and stem detail are reduced to fit')
    game_stem_sides: IntProperty(name='Game Stem Sides', default=4, min=3, max=8)
    atlas_size: EnumProperty(name='Atlas Size', default='1024',
                             items=[(v, v, '') for v in ('512', '1024', '2048')])
    bake_size: EnumProperty(name='Bake Size', default='1024',
                            items=[(v, v, '') for v in ('512', '1024', '2048', '4096')])
    normal_convention: EnumProperty(name='Normal Map Green', default='DIRECTX', items=[
        ('DIRECTX', 'DirectX (Y-)', 'Assumed Fallout 4 convention; not confirmed against game files'),
        ('OPENGL', 'OpenGL (Y+)', 'Blender convention')])
    game_folder: StringProperty(name='Output Folder', subtype='DIR_PATH',
                                description='A Data folder or a staging copy of one; Meshes, Materials and Textures go inside')
    game_name: StringProperty(name='Asset Name', description='File name for the NIF, BGSMs and textures; defaults to the object name')
    texconv_path: StringProperty(name='texconv.exe', subtype='FILE_PATH',
                                 description='Optional Microsoft texconv; when set, PNG textures are also written as DDS')
    game_report: StringProperty(default='', options={'HIDDEN'})
    status: StringProperty(default='Select a mesh and enable Automatic Overgrowth', options={'HIDDEN'})


class VERDANT_OT_rebuild(bpy.types.Operator):
    bl_idname = 'object.verdant_rebuild'
    bl_label = 'Rebuild Overgrowth'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        try:
            if not context.object or not context.object.verdant.enabled:
                raise ValueError('Enable Automatic Overgrowth first')
            rebuild(context.object, context)
        except Exception as exc:
            if context.object:
                context.object.verdant.status = str(exc)
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class VERDANT_OT_select(bpy.types.Operator):
    bl_idname = 'object.verdant_select_generated'
    bl_label = 'Select Generated Meshes'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        objects = generated(context.object)
        if not objects:
            return {'CANCELLED'}
        for obj in context.selected_objects:
            obj.select_set(False)
        for obj in objects:
            obj.hide_select = False
            obj.select_set(True)
        context.view_layer.objects.active = objects[0]
        return {'FINISHED'}


class VERDANT_OT_game_bake(bpy.types.Operator):
    bl_idname = 'object.verdant_game_bake'
    bl_label = 'Bake Surface'
    bl_description = 'Bake the source with its moss and dirt into diffuse, normal and smoothness maps on new UVs'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        try:
            bake_game(context.object, context)
        except Exception as exc:
            context.object.verdant.status = str(exc)
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class VERDANT_OT_game_export(bpy.types.Operator):
    bl_idname = 'object.verdant_game_export'
    bl_label = 'Export Fallout 4 Asset'
    bl_description = 'Write the NIF with collision, two LOD NIFs, BGSM materials and textures'
    bl_options = {'REGISTER'}

    def execute(self, context):
        try:
            export_game(context.object, context)
        except Exception as exc:
            context.object.verdant.status = str(exc)
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, context.object.verdant.status)
        return {'FINISHED'}


class VERDANT_OT_load_image(bpy.types.Operator, ImportHelper):
    bl_idname = 'object.verdant_load_image'
    bl_label = 'Load Base Color Image'
    bl_options = {'REGISTER', 'UNDO'}
    filter_glob: StringProperty(default='*.png;*.jpg;*.jpeg;*.tga;*.tif;*.tiff;*.bmp;*.exr;*.webp', options={'HIDDEN'})
    role: EnumProperty(items=[(r, r, '') for r in APPEARANCE], options={'HIDDEN'})
    source_name: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        source = getattr(context, 'verdant_owner', None) or context.object
        self.source_name = source.name if source else ''
        return ImportHelper.invoke(self, context, event)

    def execute(self, context):
        source = bpy.data.objects.get(self.source_name) if self.source_name else context.object
        if not source or source.type != 'MESH' or getattr(source, OWNER, None):
            self.report({'ERROR'}, 'Select the original mesh')
            return {'CANCELLED'}
        try:
            image = bpy.data.images.load(bpy.path.abspath(self.filepath), check_existing=True)
            setattr(source.verdant, APPEARANCE[self.role][1], image)
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class VERDANT_OT_reset_appearance(bpy.types.Operator):
    bl_idname = 'object.verdant_reset_appearance'
    bl_label = 'Restore Default Appearance'
    bl_description = 'Clear this material and image override and restore the procedural default'
    bl_options = {'REGISTER', 'UNDO'}
    role: EnumProperty(items=[(r, r, '') for r in APPEARANCE], options={'HIDDEN'})

    def execute(self, context):
        source = getattr(context, 'verdant_owner', None) or context.object
        if not source or source.type != 'MESH' or getattr(source, OWNER, None):
            return {'CANCELLED'}
        key = source.as_pointer()
        _busy.add(key)
        try:
            material_prop, image_prop, scale_prop = APPEARANCE[self.role]
            setattr(source.verdant, material_prop, None)
            setattr(source.verdant, image_prop, None)
            setattr(source.verdant, scale_prop, 1.0)
            refresh_appearance(source, self.role)
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        finally:
            _busy.discard(key)
        return {'FINISHED'}


class VERDANT_PT_appearance(bpy.types.Panel):
    bl_label = 'Live Materials and Textures'
    bl_idname = 'VERDANT_PT_appearance'
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'object'
    bl_parent_id = 'VERDANT_PT_panel'
    bl_order = 0

    @classmethod
    def poll(cls, context):
        return context.object and context.object.type == 'MESH' and not getattr(context.object, OWNER, None)

    def draw(self, context):
        source = context.object
        settings = source.verdant
        layout = self.layout
        layout.label(text='Drop material/image datablocks into the slots', icon='INFO')
        for role in ('Leaves', 'Vines', 'Roots', 'Branches', 'Moss'):
            material_prop, image_prop, scale_prop = APPEARANCE[role]
            if role in {'Roots', 'Branches'} and not getattr(settings, role.lower()) and not (
                    getattr(settings, material_prop) or getattr(settings, image_prop)):
                continue
            box = layout.box()
            box.context_pointer_set('verdant_owner', source)
            row = box.row()
            row.label(text=role, icon='MATERIAL')
            row.operator(VERDANT_OT_reset_appearance.bl_idname, text='', icon='LOOP_BACK').role = role
            box.label(text='Material')
            row = box.row()
            row.scale_y = 1.4
            row.prop(settings, material_prop, text='', icon='MATERIAL')
            box.label(text='Base Color Image')
            row = box.row(align=True)
            row.scale_y = 1.4
            row.prop(settings, image_prop, text='', icon='IMAGE_DATA')
            row.operator(VERDANT_OT_load_image.bl_idname, text='', icon='FILE_FOLDER').role = role
            if getattr(settings, image_prop):
                box.prop(settings, scale_prop)
        layout.label(text='Updates immediately; rebuild keeps your choices')


class VERDANT_PT_panel(bpy.types.Panel):
    bl_label = 'Verdant Wrap'
    bl_idname = 'VERDANT_PT_panel'
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'object'

    @classmethod
    def poll(cls, context):
        return context.object and context.object.type == 'MESH'

    def draw(self, context):
        layout = self.layout
        obj = context.object
        if getattr(obj, OWNER, None):
            layout.label(text='Generated ' + obj.get(TAG, 'mesh'))
            layout.label(text='Select the original object for settings')
            return
        s = obj.verdant
        layout.prop(s, 'enabled')
        row = layout.row(align=True)
        for name in ('vines', 'leaves', 'moss', 'dirt'):
            row.prop(s, name, toggle=True)
        row = layout.row(align=True)
        for name in ('roots', 'branches'):
            row.prop(s, name, toggle=True)
        layout.prop(s, 'seed')
        for line in textwrap.wrap(s.status, 44):
            layout.label(text=line)
        row = layout.row()
        row.enabled = s.enabled and context.mode == 'OBJECT'
        row.operator(VERDANT_OT_rebuild.bl_idname, icon='FILE_REFRESH')
        layout.operator(VERDANT_OT_select.bl_idname, icon='RESTRICT_SELECT_OFF')
        layout.label(text='Use Material Preview to see moss/dirt masks', icon='INFO')


class VERDANT_PT_game(bpy.types.Panel):
    bl_label = 'Fallout 4 Output'
    bl_idname = 'VERDANT_PT_game'
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'object'
    bl_parent_id = 'VERDANT_PT_panel'
    bl_order = 2
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return VERDANT_PT_appearance.poll(context)

    def draw(self, context):
        layout = self.layout
        s = context.object.verdant
        layout.prop(s, 'game_output')
        if not s.game_output:
            layout.label(text='Turn on for leaf cards, atlas and budget', icon='INFO')
            return
        for name in ('game_triangle_budget', 'game_stem_sides', 'atlas_size', 'bake_size',
                     'normal_convention', 'game_folder', 'game_name', 'texconv_path'):
            layout.prop(s, name)
        row = layout.row()
        row.enabled = s.enabled and context.mode == 'OBJECT'
        row.operator(VERDANT_OT_game_bake.bl_idname, icon='RENDER_STILL')
        row = layout.row()
        row.enabled = s.enabled and context.mode == 'OBJECT'
        row.operator(VERDANT_OT_game_export.bl_idname, icon='EXPORT')
        layout.label(text='Needs PyNifly 29.1 and Auto Collision 1.1', icon='INFO')


class VERDANT_PT_generation(bpy.types.Panel):
    bl_label = 'Generation Settings'
    bl_idname = 'VERDANT_PT_generation'
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'object'
    bl_parent_id = 'VERDANT_PT_panel'
    bl_order = 1
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return VERDANT_PT_appearance.poll(context)

    def draw(self, context):
        layout = self.layout
        s = context.object.verdant
        if s.vines:
            box = layout.box()
            for name in ('vine_count', 'turns', 'axis', 'stem_radius', 'samples', 'stem_sides'):
                box.prop(s, name)
        if s.leaves and (s.vines or (s.branches and s.branch_leaves)):
            box = layout.box()
            box.label(text='Leaves')
            box.prop(s, 'leaf_size')
            box.prop(s, 'leaf_spacing')
        if s.roots:
            box = layout.box()
            box.label(text='Roots')
            for name in ('root_count', 'root_length', 'root_radius', 'root_forks', 'root_spread', 'root_ground_offset'):
                box.prop(s, name)
        if s.branches:
            box = layout.box()
            box.label(text='Branches')
            for name in ('branch_count', 'branch_length', 'branch_radius', 'branch_forks', 'branch_upward', 'branch_leaves'):
                box.prop(s, name)
        if s.roots or s.branches:
            box = layout.box()
            for name in ('woody_samples', 'woody_sides', 'woody_variation'):
                box.prop(s, name)
        if s.moss or s.dirt:
            box = layout.box()
            if s.moss:
                box.prop(s, 'moss_coverage')
                box.prop(s, 'moss_upward')
            if s.dirt:
                box.prop(s, 'dirt_coverage')
                box.prop(s, 'dirt_lower')
            box.prop(s, 'patch_scale')
            box.prop(s, 'surface_offset')


CLASSES = (VERDANT_Settings, VERDANT_OT_rebuild, VERDANT_OT_select,
           VERDANT_OT_load_image, VERDANT_OT_reset_appearance, VERDANT_OT_game_bake, VERDANT_OT_game_export,
           VERDANT_PT_panel, VERDANT_PT_appearance, VERDANT_PT_generation, VERDANT_PT_game)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Object.verdant = PointerProperty(type=VERDANT_Settings)
    setattr(bpy.types.Object, OWNER, PointerProperty(type=bpy.types.Object))


def unregister():
    del bpy.types.Object.verdant
    delattr(bpy.types.Object, OWNER)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == '__main__':
    register()
