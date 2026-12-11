"""Non-destructive shader layering driven by an editable vertex-color mask."""
import bpy
from bpy.props import FloatProperty, PointerProperty, StringProperty
from . import core

MASK = 'TW Blend Mask'


def mesh(context):
    obj = context.active_object
    if not obj or obj.type != 'MESH' or obj.library or obj.data.library:
        raise ValueError('Select a local editable mesh first.')
    if context.mode not in {'OBJECT', 'PAINT_VERTEX'}:
        raise ValueError('Switch to Object Mode or Vertex Paint first.')
    return obj


def mask_attribute(obj):
    attr = obj.data.color_attributes.get(MASK)
    if attr and (attr.domain != 'POINT' or attr.data_type != 'FLOAT_COLOR'):
        raise ValueError(f'{MASK} already exists with a different type. Rename that attribute first.')
    return attr


def mask_setup(obj):
    if obj.data.users > 1:
        obj.data = obj.data.copy()
    attr = mask_attribute(obj)
    if attr is None:
        attr = obj.data.color_attributes.new(name=MASK, type='FLOAT_COLOR', domain='POINT')
        for value in attr.data:
            value.color = (0, 0, 0, 1)
    obj.data.color_attributes.active_color = attr
    obj.data.color_attributes.render_color_index = list(obj.data.color_attributes).index(attr)
    return attr


def build(context, maps, label):
    obj = mesh(context)
    mask_attribute(obj)
    old = obj.active_material
    if old and old.get('tw_vertex_blend'):
        raise ValueError('This material already has a blend layer. Paint its mask, adjust the controls, or Restore base first.')
    if context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    uv_name = core.ensure_uv(context, obj)
    # Prefer an existing non-atlas UV layer for the independently repeating overlay.
    uv_name = next((u.name for u in obj.data.uv_layers if u.name != 'TW Atlas'), uv_name)
    mat = old.copy() if old else bpy.data.materials.new('TW | Blend surface')
    mat.name = 'TW | ' + obj.name + ' + ' + label
    mat.use_nodes = True
    try:
        nt = mat.node_tree
        output = next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None)
        if output is None:
            output = core.make_node(nt, 'ShaderNodeOutputMaterial', 'Material Output', (700, 0))
        previous = output.inputs['Surface'].links[0].from_socket if output.inputs['Surface'].links else None
        if previous is None:
            previous = core.make_node(nt, 'ShaderNodeBsdfPrincipled', 'Base surface', (200, 200)).outputs[0]
        frame = core.make_node(nt, 'NodeFrame', 'TW Vertex Blend', (0, -500))
        frame.label = 'TEXTURE WORKSHOP | Black = base / White = overlay'
        def node(kind, name, xy):
            n = core.make_node(nt, kind, name, xy)
            n.parent = frame
            return n
        uv = node('ShaderNodeUVMap', 'Blend UV', (-1400, 0))
        uv.uv_map = uv_name
        scale = node('ShaderNodeVectorMath', 'Blend tiling', (-1200, 0))
        scale.operation = 'SCALE'
        scale.inputs['Scale'].default_value = 1
        nt.links.new(uv.outputs['UV'], scale.inputs[0])
        textures = {}
        for i, (role, image) in enumerate(maps.items()):
            n = node('ShaderNodeTexImage', 'Blend ' + role, (-950, -i*240))
            n.image = image
            n.extension = 'REPEAT'
            nt.links.new(scale.outputs[0], n.inputs['Vector'])
            textures[role] = n
        shader = node('ShaderNodeBsdfPrincipled', 'Blend surface', (-200, 0))
        if 'color' in textures:
            nt.links.new(textures['color'].outputs['Color'], shader.inputs['Base Color'])
        for role, socket in core.channel_sockets(nt, textures, node).items():
            nt.links.new(socket, shader.inputs[role.title()])
        normal = None
        if 'normal' in textures:
            normal = node('ShaderNodeNormalMap', 'Blend normal decode', (-600, -500))
            normal.uv_map = uv_name
            nt.links.new(textures['normal'].outputs['Color'], normal.inputs['Color'])
        if 'height' in textures:
            bump = node('ShaderNodeBump', 'Blend bump', (-400, -650))
            bump.inputs['Distance'].default_value = .015
            nt.links.new(textures['height'].outputs['Color'], bump.inputs['Height'])
            if normal:
                nt.links.new(normal.outputs[0], bump.inputs['Normal'])
            normal = bump
        if normal:
            nt.links.new(normal.outputs[0], shader.inputs['Normal'])
        attr = node('ShaderNodeVertexColor', 'Painted blend mask', (-1400, 800))
        attr.layer_name = MASK
        red = node('ShaderNodeSeparateColor', 'Mask red channel', (-1200, 800))
        nt.links.new(attr.outputs['Color'], red.inputs[0])
        def math(name, op, a, b, xy):
            n = node('ShaderNodeMath', name, xy)
            n.operation = op
            for index, value in enumerate((a, b)):
                if isinstance(value, (float, int)):
                    n.inputs[index].default_value = value
                else:
                    nt.links.new(value, n.inputs[index])
            return n
        # Restrict texture breakup to transition areas: pure black and white remain exact.
        m = red.outputs[0]
        if 'height' in textures:
            detail = textures['height'].outputs['Color']
        else:
            noise = node('ShaderNodeTexNoise', 'Blend edge texture', (-1200, 1300))
            noise.inputs['Scale'].default_value = 18
            noise.inputs['Detail'].default_value = 3
            nt.links.new(scale.outputs[0], noise.inputs['Vector'])
            detail = noise.outputs['Fac']
        detailed_mask,_ = core.mask_transition(nt,m,detail,node,amount=1.2)
        amount = math('Blend amount', 'MULTIPLY', detailed_mask, 1, (0, 700))
        amount.use_clamp = True
        factor = amount.outputs[0]
        if 'opacity' in textures:
            coverage = math('Layer coverage', 'MULTIPLY', factor, textures['opacity'].outputs['Color'], (200, 700))
            factor = coverage.outputs[0]
        mix = node('ShaderNodeMixShader', 'Vertex material blend', (400, 200))
        nt.links.new(factor, mix.inputs[0])
        nt.links.new(previous, mix.inputs[1])
        nt.links.new(shader.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], output.inputs['Surface'])
        output.location.x = frame.location.x + 750
        mask_setup(obj)
        mat['tw_vertex_blend'] = True
        mat.tw_blend.original = old
        mat.tw_blend.uv_name = uv_name
        if old:
            old.use_fake_user = True
        if obj.material_slots:
            obj.material_slots[obj.active_material_index].link = 'OBJECT'
            obj.active_material = mat
        else:
            obj.data.materials.append(mat)
        return mat
    except Exception:
        bpy.data.materials.remove(mat)
        raise


def paint(context, erase=False):
    obj = mesh(context)
    if not obj.active_material or not obj.active_material.get('tw_vertex_blend'):
        raise ValueError('Create a vertex blend on this material first.')
    mask_setup(obj)
    if context.mode != 'PAINT_VERTEX':
        bpy.ops.object.mode_set(mode='VERTEX_PAINT')
    name = 'TW | ' + ('Remove blend' if erase else 'Paint blend')
    brush = bpy.data.brushes.get(name) or bpy.data.brushes.new(name, mode='VERTEX_PAINT')
    brush.use_paint_vertex = True
    brush.vertex_brush_type = 'DRAW'
    brush.blend = 'MIX'
    brush.color = (0, 0, 0) if erase else (1, 1, 1)
    brush.strength = .5
    brush.size = 65
    brush.use_fake_user = True
    if not brush.asset_data:
        brush.asset_mark()
    if context.area and context.area.type == 'VIEW_3D':
        bpy.ops.wm.tool_set_by_id(name='builtin.brush')
        context.space_data.shading.type = 'MATERIAL'
    bpy.ops.brush.asset_activate(asset_library_type='LOCAL', relative_asset_identifier='Brush/' + brush.name)
    unified = context.scene.tool_settings.vertex_paint.unified_paint_settings
    unified.use_unified_color = False
    unified.use_unified_strength = False
    unified.use_unified_size = False


def update_controls(self, context):
    mat = self.id_data
    if not mat.use_nodes:
        return
    nodes = mat.node_tree.nodes
    for name, socket, value in (('Blend amount', 1, self.amount), ('Blend edge detail', 1, self.detail * 4), ('Blend tiling', 'Scale', self.tiling)):
        if name in nodes:
            nodes[name].inputs[socket].default_value = value
    if 'Blend UV' in nodes:
        nodes['Blend UV'].uv_map = self.uv_name
    if 'Blend normal decode' in nodes:
        nodes['Blend normal decode'].uv_map = self.uv_name


class TW_BlendControls(bpy.types.PropertyGroup):
    original: PointerProperty(type=bpy.types.Material)
    amount: FloatProperty(name='Layer strength', min=0, max=1, default=1, update=update_controls)
    detail: FloatProperty(name='Edge breakup', min=0, max=2, default=.3, update=update_controls, description='Uses height texture when supplied, otherwise procedural noise; black and white mask endpoints stay unchanged')
    tiling: FloatProperty(name='Layer tiling', min=.01, max=100, default=1, update=update_controls)
    uv_name: StringProperty(name='Layer UV map', update=update_controls)


def register():
    bpy.utils.register_class(TW_BlendControls)
    bpy.types.Material.tw_blend = PointerProperty(type=TW_BlendControls)


def unregister():
    del bpy.types.Material.tw_blend
    bpy.utils.unregister_class(TW_BlendControls)
