"""Rectangular trim-sheet layout, isolated Cycles baking and UV placement."""
from pathlib import Path
from types import SimpleNamespace
import json
import re
import uuid
import bpy
import bmesh
from . import core

SOURCE_UV = 'TW Source'
ATLAS_UV = 'TW Atlas'
CHANNELS = {'color': 'Base Color', 'roughness': 'Roughness', 'metallic': 'Metallic', 'opacity': 'Alpha', 'normal': None}


def region(settings):
    if not settings.regions or not 0 <= settings.index < len(settings.regions):
        raise ValueError('Add a region or choose one from the list first.')
    return settings.regions[settings.index]


def bounds(settings, r):
    """Pixel boundaries of usable content; full-width trims wrap horizontally."""
    px = 0 if r.horizontal_trim else settings.padding
    py = settings.padding
    return r.x + px, r.y + py, r.width - 2 * px, r.height - 2 * py


def validate(settings, materials=False):
    if not settings.regions:
        raise ValueError('The atlas has no regions. Add boxes or create a grid.')
    for i, r in enumerate(settings.regions):
        if min(r.x, r.y) < 0 or r.x + r.width > settings.width or r.y + r.height > settings.height:
            raise ValueError(f'{r.name}: box extends beyond the atlas.')
        if r.horizontal_trim and (r.x != 0 or r.width != settings.width):
            raise ValueError(f'{r.name}: a horizontal trim must span the full atlas width.')
        if min(bounds(settings, r)[2:]) < 2:
            raise ValueError(f'{r.name}: box is too small for the padding. Increase its size or reduce padding.')
        if materials:
            surface(r.material)
        for other in list(settings.regions)[:i]:
            if r.x < other.x + other.width and other.x < r.x + r.width and r.y < other.y + other.height and other.y < r.y + r.height:
                raise ValueError(f'Boxes overlap: {r.name} and {other.name}. Move or resize them.')


def surface(mat):
    if not mat or not mat.use_nodes:
        raise ValueError('Every region needs a node material with a Principled BSDF surface.')
    output = next((n for n in mat.node_tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None)
    links = output.inputs['Surface'].links if output else []
    if not links or links[0].from_node.type != 'BSDF_PRINCIPLED':
        raise ValueError(f'{mat.name}: use a Principled BSDF connected directly to Material Output for atlas baking.')
    return links[0].from_node, output


def add_region(s, name='New region', rect=None, material=None):
    r = s.regions.add()
    r.uid = uuid.uuid4().hex
    r.name = name
    r.x, r.y, r.width, r.height = rect or (0, 0, s.width // 2, s.height // 2)
    r.material = material
    s.index = len(s.regions) - 1
    return r


def signature(s):
    return json.dumps([s.width, s.height, s.padding, [(r.uid, r.x, r.y, r.width, r.height, r.repeat_x, r.repeat_y, r.rotation, r.horizontal_trim, r.material.name if r.material else '') for r in s.regions]])


def make_box(s, r, collection, size=6.0):
    x, y, w, h = bounds(s, r)
    # Object bounds describe the entire editable box, while bake UVs leave a gutter.
    mesh = bpy.data.meshes.new('TW Region mesh')
    mesh.from_pydata([(-.5, -.5, 0), (.5, -.5, 0), (.5, .5, 0), (-.5, .5, 0)], [], [(0, 1, 2, 3)])
    source = mesh.uv_layers.new(name=SOURCE_UV)
    target = mesh.uv_layers.new(name=ATLAS_UV)
    for loop, (u, v) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        ru, rv = rotate_uv(u, v, r.rotation)
        source.data[loop].uv = (ru * r.repeat_x, rv * r.repeat_y)
        target.data[loop].uv = ((x + u*w)/s.width, (y + v*h)/s.height)
    mesh.uv_layers.active = source
    source.active_render = True
    ob = bpy.data.objects.new('Region | ' + r.name, mesh)
    collection.objects.link(ob)
    ob.location = ((r.x + r.width/2) / s.width * size, (r.y + r.height/2) / s.width * size, 0)
    ob.scale = (r.width/s.width*size, r.height/s.width*size, 1)
    if r.material:
        mesh.materials.append(r.material)
    ob['tw_region'] = r.uid
    return ob


def rotate_uv(u, v, rotation):
    for _ in range(int(rotation) // 90):
        u, v = v, 1-u
    return u, v


def build_preview(context):
    s = context.scene.tw_atlas
    validate(s)
    if s.preview is None:
        s.preview = bpy.data.collections.new('TW Atlas | editable boxes')
        context.scene.collection.children.link(s.preview)
    # Delete only generated preview objects; custom objects in the collection survive.
    for ob in list(s.preview.objects):
        if ob.get('tw_region'):
            mesh = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)
    for r in s.regions:
        make_box(s, r, s.preview)
    return s.preview


def read_preview(context):
    s = context.scene.tw_atlas
    if not s.preview:
        raise ValueError('Build the layout preview first.')
    proposed = []
    for r in s.regions:
        ob = next((o for o in s.preview.objects if o.get('tw_region') == r.uid), None)
        if not ob:
            raise ValueError(f'Missing preview box: {r.name}. Rebuild the preview.')
        if any(abs(a) > 1e-5 for a in ob.rotation_euler) or min(ob.scale.x, ob.scale.y) <= 0:
            raise ValueError('Preview boxes support move and positive scale only. Reset box rotations first.')
        factor = s.width/6
        proposed.append((round((ob.location.x-ob.scale.x/2)*factor), round((ob.location.y-ob.scale.y/2)*factor), round(ob.scale.x*factor), round(ob.scale.y*factor)))
    original = [(r.x, r.y, r.width, r.height) for r in s.regions]
    try:
        for r, values in zip(s.regions, proposed):
            if min(values[:2]) < 0 or min(values[2:]) < 1:
                raise ValueError('A box is outside the atlas or has zero size.')
            r.x, r.y, r.width, r.height = values
        validate(s)
    except ValueError:
        for r, values in zip(s.regions, original):
            r.x, r.y, r.width, r.height = values
        raise
    for r in s.regions:
        ob = next(o for o in s.preview.objects if o.get('tw_region') == r.uid)
        if ob.active_material:
            r.material = ob.active_material


def pin_source_uv(mat):
    nt = mat.node_tree
    uv = core.make_node(nt, 'ShaderNodeUVMap', 'Atlas source UV', (-1400, 600))
    uv.uv_map = SOURCE_UV
    # Baking uses another UV layer, so implicit UV inputs must remain pinned to source UVs.
    for node in list(nt.nodes):
        if node.type == 'TEX_IMAGE' and not node.inputs['Vector'].is_linked:
            nt.links.new(uv.outputs['UV'], node.inputs['Vector'])
        if node.type == 'TEX_COORD':
            for link in list(node.outputs['UV'].links):
                nt.links.new(uv.outputs['UV'], link.to_socket)
        if node.type == 'NORMAL_MAP' and not node.uv_map:
            node.uv_map = SOURCE_UV


def atlas_material(maps, name):
    mat = core.pbr_material(maps, name)
    nt = mat.node_tree
    uv = core.make_node(nt, 'ShaderNodeUVMap', 'Atlas UV', (-950, 600))
    uv.uv_map = ATLAS_UV
    for n in nt.nodes:
        if n.type == 'TEX_IMAGE':
            nt.links.new(uv.outputs['UV'], n.inputs['Vector'])
        if n.type == 'NORMAL_MAP':
            n.uv_map = ATLAS_UV
    if 'opacity' in maps:
        shader = nt.nodes['Surface']
        nt.links.new(nt.nodes['Opacity'].outputs['Color'], shader.inputs['Alpha'])
        mat.surface_render_method = 'DITHERED'
    mat['tw_atlas_material'] = True
    return mat


def bake(context):
    s = context.scene.tw_atlas
    validate(s, materials=True)
    if context.mode != 'OBJECT':
        raise ValueError('Switch to Object Mode before baking.')
    # Bake in a separate scene and copied materials. The user's engine, selection,
    # shader links, active image nodes and render settings are never changed.
    temp = bpy.data.scenes.new('TW temporary bake')
    copies, images, objects = [], {}, []
    success = False
    try:
        temp.render.engine = 'CYCLES'
        temp.cycles.device = 'CPU'
        temp.cycles.samples = 1
        temp.render.bake.margin = s.padding
        temp.render.bake.margin_type = 'EXTEND'
        temp.render.bake.use_clear = True
        temp.render.bake.use_selected_to_active = False
        temp.render.bake.normal_space = 'TANGENT'
        temp.render.bake.normal_r, temp.render.bake.normal_g, temp.render.bake.normal_b = 'POS_X', 'POS_Y', 'POS_Z'
        materials = []
        for r in s.regions:
            ob = make_box(s, r, temp.collection)
            objects.append(ob)
            mat = r.material.copy()
            copies.append(mat)
            ob.data.materials.clear()
            ob.data.materials.append(mat)
            pin_source_uv(mat)
            shader, output = surface(mat)
            target = core.make_node(mat.node_tree, 'ShaderNodeTexImage', 'Bake destination', (900, -400))
            mat.node_tree.nodes.active = target
            materials.append((mat, shader, output, target))
            ob.data.uv_layers.active = ob.data.uv_layers[ATLAS_UV]
            ob.select_set(True, view_layer=temp.view_layers[0])
        temp.view_layers[0].objects.active = objects[0]
        for role, socket_name in CHANNELS.items():
            image = bpy.data.images.new('TW | ' + s.name + ' ' + role, width=s.width, height=s.height, alpha=True)
            image.colorspace_settings.name = 'sRGB' if role == 'color' else 'Non-Color'
            image.generated_color = (.5, .5, 1, 1) if role == 'normal' else (0, 0, 0, 1)
            images[role] = image
            for mat, shader, output, target in materials:
                nt = mat.node_tree
                target.image = image
                if role == 'normal':
                    nt.links.new(shader.outputs['BSDF'], output.inputs['Surface'])
                else:
                    emission = nt.nodes.get('Atlas channel bake') or core.make_node(nt, 'ShaderNodeEmission', 'Atlas channel bake', (600, 300))
                    for edge in list(emission.inputs['Color'].links):
                        nt.links.remove(edge)
                    source = shader.inputs[socket_name]
                    if source.is_linked:
                        nt.links.new(source.links[0].from_socket, emission.inputs['Color'])
                    else:
                        value = source.default_value
                        emission.inputs['Color'].default_value = tuple(value) if hasattr(value, '__len__') else (value, value, value, 1)
                    nt.links.new(emission.outputs[0], output.inputs['Surface'])
            with context.temp_override(scene=temp, view_layer=temp.view_layers[0], active_object=objects[0], object=objects[0], selected_objects=objects, selected_editable_objects=objects):
                bpy.ops.object.bake(type='NORMAL' if role == 'normal' else 'EMIT', uv_layer=ATLAS_UV)
            image['tw_owned'] = True
            image.pack()
        old = s.material
        if old:
            old.use_fake_user = True
        # Keep one shared material identity across rebakes so already-mapped meshes update.
        new = atlas_material(images, s.name + ' atlas')
        if old:
            old.user_remap(new)
        s.material = new
        for role, im in images.items():
            previous = getattr(s, role + '_image')
            if previous:
                previous.user_remap(im)
            setattr(s, role + '_image', im)
        s.baked_signature = signature(s)
        s.status = 'Baked 5 maps. Export PNGs or map selected faces.'
        success = True
        return images
    finally:
        for ob in objects:
            mesh = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)
        for mat in copies:
            bpy.data.materials.remove(mat)
        bpy.data.scenes.remove(temp)
        if not success:
            for im in images.values():
                bpy.data.images.remove(im)


def baked_maps(s):
    maps = {r: getattr(s, r + '_image') for r in CHANNELS}
    if not all(maps.values()) or s.material is None:
        raise ValueError('Bake the atlas first.')
    if signature(s) != s.baked_signature:
        raise ValueError('Layout or source settings changed. Bake again before using this atlas.')
    return maps


def export(s):
    maps = baked_maps(s)
    from .fo4_export import GAME_DATA, DEFAULT_NAMESPACE
    root = Path(bpy.path.abspath(s.output_folder)) if s.output_folder else GAME_DATA/'Textures'/DEFAULT_NAMESPACE/'Atlases'
    root.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r'[^\w.-]+', '_', s.name).strip('._') or 'Atlas'
    # New version directory makes exports non-destructive by default.
    index = 1
    while (root / f'{stem}_v{index:03d}').exists():
        index += 1
    dest = root / f'{stem}_v{index:03d}'
    dest.mkdir()
    files = {}
    for role, image in maps.items():
        path = dest / f'{stem}_{role}.png'
        previous = image.filepath_raw, image.file_format
        try:
            image.filepath_raw = str(path)
            image.file_format = 'PNG'
            image.save()
            files[role] = path.name
        finally:
            image.filepath_raw, image.file_format = previous
    (dest / 'layout.json').write_text(json.dumps({'schema': 1, 'name': s.name, 'width': s.width, 'height': s.height, 'padding': s.padding, 'origin': 'bottom-left', 'normal_format': 'OpenGL', 'maps': files, 'regions': [{'name': r.name, 'box_pixels': [r.x, r.y, r.width, r.height], 'content_pixels': list(bounds(s, r)), 'horizontal_trim': r.horizontal_trim} for r in s.regions]}, indent=2), encoding='utf-8')
    s.status = 'Exported: ' + str(dest)
    return dest


def map_faces(context):
    s = context.scene.tw_atlas
    baked_maps(s)
    r = region(s)
    obj = context.active_object
    if not obj or obj.type != 'MESH' or context.mode != 'EDIT_MESH' or obj.library or obj.data.library:
        raise ValueError('Select mesh faces in Edit Mode first.')
    if obj.data.users > 1:
        raise ValueError('Make the mesh single-user before changing its UVs.')
    bm = bmesh.from_edit_mesh(obj.data)
    faces = [f for f in bm.faces if f.select]
    if not faces:
        raise ValueError('Select at least one face.')
    uv = bm.loops.layers.uv.get(ATLAS_UV)
    if uv is None:
        old = bm.loops.layers.uv.active
        uv = bm.loops.layers.uv.new(ATLAS_UV)
        if old:
            for f in bm.faces:
                for loop in f.loops:
                    loop[uv].uv = loop[old].uv
    x, y, w, h = bounds(s, r)
    # Half-texel inset for boxes; horizontal trims must use the true 0..1 repeat boundary.
    inset_x = 0 if r.horizontal_trim else .5
    x, y, w, h = x+inset_x, y+.5, w-2*inset_x, h-1
    if s.fit_mode == 'TRIM' and (not r.horizontal_trim or s.uv_rotation in {'90', '270'}):
        raise ValueError('Repeat U needs a full-width horizontal trim and a 0 or 180 degree rotation.')
    groups = [[f] for f in faces] if s.fit_mode == 'FACE' else [faces]
    transformed = []
    for group in groups:
        loops = [l for f in group for l in f.loops]
        if s.fit_mode == 'FACE':
            if any(len(f.verts) != 4 for f in group):
                raise ValueError('Each face mode requires quads. Unwrap triangles/ngons and use Selected UV bounds.')
            coords = [(0, 0), (1, 0), (1, 1), (0, 1)]
        else:
            coords = [tuple(l[uv].uv) for l in loops]
        coords = [rotate_uv(u, v, s.uv_rotation) for u, v in coords]
        lo = [min(c[k] for c in coords) for k in (0, 1)]
        extent = [max(c[k] for c in coords)-lo[k] for k in (0, 1)]
        if min(extent) < 1e-8:
            raise ValueError('Selected UVs have zero area. Unwrap first or use Each quad face.')
        for loop, (u, v) in zip(loops, coords):
            u = (u-lo[0])/extent[0]
            v = (v-lo[1])/extent[1]
            if s.flip_u: u = 1-u
            if s.flip_v: v = 1-v
            if s.fit_mode == 'TRIM':
                u *= extent[0]/extent[1] * h/s.height * s.trim_repeat
            transformed.append((loop, ((x+u*w)/s.width, (y+v*h)/s.height)))
    slot = next((i for i, mat in enumerate(obj.data.materials) if mat == s.material), None)
    if slot is None:
        slot = len(obj.data.materials)
        obj.data.materials.append(s.material)
    for loop, value in transformed:
        loop[uv].uv = value
    for f in faces:
        f.material_index = slot
    bmesh.update_edit_mesh(obj.data)
    obj.active_material_index = slot
    obj.data.uv_layers.active = obj.data.uv_layers[ATLAS_UV]
    obj.data.uv_layers[ATLAS_UV].active_render = True


def crop_nodes(mat, s, r, repeat=False, uv_name='Decal UV'):
    nt = mat.node_tree
    uv = core.make_node(nt, 'ShaderNodeUVMap', 'Region local UV', (-1500, 400))
    uv.uv_map = uv_name
    vector = uv.outputs['UV']
    if repeat:
        fract = core.make_node(nt, 'ShaderNodeVectorMath', 'Repeat inside region', (-1300, 400))
        fract.operation = 'FRACTION'
        nt.links.new(vector, fract.inputs[0])
        vector = fract.outputs[0]
    x, y, w, h = bounds(s, r)
    mul = core.make_node(nt, 'ShaderNodeVectorMath', 'Region size', (-1100, 400))
    mul.operation = 'MULTIPLY'
    mul.inputs[1].default_value = ((w-1)/s.width, (h-1)/s.height, 1)
    add = core.make_node(nt, 'ShaderNodeVectorMath', 'Region offset', (-900, 400))
    add.operation = 'ADD'
    add.inputs[1].default_value = ((x+.5)/s.width, (y+.5)/s.height, 0)
    nt.links.new(vector, mul.inputs[0])
    nt.links.new(mul.outputs[0], add.inputs[0])
    for node in nt.nodes:
        if node.type == 'TEX_IMAGE':
            nt.links.new(add.outputs[0], node.inputs['Vector'])


def place_region_decal(context, maps, position, normal, target):
    s = context.scene.tw_atlas
    r = region(s)
    settings = context.scene.tw_settings
    proxy = SimpleNamespace(category='ATLAS ' + r.name, coverage='MASK', tint=(1, 1, 1), decal_size=settings.decal_size, offset=settings.offset)
    ob = core.place_decal(context, maps, proxy, position, normal, target)
    x, y, w, h = bounds(s, r)
    ratio = (s.width/s.height)/(w/h)
    for vert in ob.data.vertices:
        vert.co.y *= ratio
    crop_nodes(ob.active_material, s, r)
    return ob
