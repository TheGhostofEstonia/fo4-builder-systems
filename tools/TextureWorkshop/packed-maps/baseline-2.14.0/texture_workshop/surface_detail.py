"""Optional surface detail, owned by each painted layer and its separate mask."""
import bpy
from bpy.props import BoolProperty, EnumProperty
from . import core, material_paint, layers


def build(tree, source, shader):
    """Extend the surface group. Zero channel amounts are exactly neutral."""
    specs=(('Detail mask',1,0,1),('Detail pattern',0,0,2),
           ('Detail scale',20,.01,10000),('Detail angle',0,-6.2832,6.2832),
           ('Detail seed',0,0,10000),('Detail distortion',0,0,2),
           ('Colour variation',0,0,1),('Colour wash',0,-1,1),
           ('Roughness variation',0,-1,1),('Roughness offset',0,-1,1),
           ('Micro relief',0,-.1,.1))
    for name,default,low,high in specs:
        s=tree.interface.new_socket(name=name,in_out='INPUT',socket_type='NodeSocketFloat')
        s.default_value=default;s.min_value=low;s.max_value=high
        if name=='Detail angle':s.subtype='ANGLE'
    s=tree.interface.new_socket(name='Detail stretch',in_out='INPUT',socket_type='NodeSocketVector')
    s.default_value=(1,1,1);s.min_value=.01;s.max_value=1000
    def node(kind,name):
        return core.make_node(tree,kind,'Detail | '+name,(1000,-800-len(tree.nodes)*30))
    def link(value,socket):
        if hasattr(value,'node'):tree.links.new(value,socket)
        else:socket.default_value=value
    def math(op,a,b,name):
        n=node('ShaderNodeMath',name);n.operation=op
        link(a,n.inputs[0]);link(b,n.inputs[1]);return n.outputs[0]
    def vector(op,a,b,name):
        n=node('ShaderNodeVectorMath',name);n.operation=op
        link(a,n.inputs[0]);link(b,n.inputs['Scale'] if op=='SCALE' else n.inputs[1]);return n.outputs[0]
    def current(name):
        s=shader.inputs[name]
        return s.links[0].from_socket if s.is_linked else tuple(s.default_value) if s.type=='RGBA' else s.default_value
    control=source.outputs
    rotate=node('ShaderNodeVectorRotate','Direction');rotate.rotation_type='Z_AXIS'
    link(control['Vector'],rotate.inputs['Vector']);link(control['Detail angle'],rotate.inputs['Angle'])
    q=vector('MULTIPLY',rotate.outputs[0],control['Detail stretch'],'Directional stretch')
    q=vector('SCALE',q,control['Detail scale'],'Frequency')
    warp=node('ShaderNodeTexNoise','Coordinate variation');warp.noise_dimensions='4D'
    warp.inputs['Scale'].default_value=.25;warp.inputs['Detail'].default_value=2
    link(q,warp.inputs['Vector']);link(control['Detail seed'],warp.inputs['W'])
    # Center BEFORE scaling so distortion does not translate the whole pattern.
    offset=vector('SUBTRACT',warp.outputs['Color'],(.5,.5,.5),'Centered warp')
    offset=vector('SCALE',offset,control['Detail distortion'],'Warp strength')
    q=vector('ADD',q,offset,'Warped coordinates')
    grain=node('ShaderNodeTexNoise','Grain');grain.noise_dimensions='4D'
    grain.inputs['Scale'].default_value=1;grain.inputs['Detail'].default_value=2
    link(q,grain.inputs['Vector']);link(control['Detail seed'],grain.inputs['W'])
    pores=node('ShaderNodeTexVoronoi','Pores');pores.voronoi_dimensions='4D'
    pores.inputs['Scale'].default_value=1
    link(q,pores.inputs['Vector']);link(control['Detail seed'],pores.inputs['W'])
    pore_range=node('ShaderNodeMapRange','Pore radius');pore_range.interpolation_type='SMOOTHSTEP'
    pore_range.inputs['From Min'].default_value=.06;pore_range.inputs['From Max'].default_value=.4
    pore_range.inputs['To Min'].default_value=1;pore_range.inputs['To Max'].default_value=0
    link(pores.outputs['Distance'],pore_range.inputs['Value'])
    ridge=node('ShaderNodeTexWave','Ridges');ridge.wave_type='BANDS';ridge.bands_direction='X'
    ridge.inputs['Scale'].default_value=1
    link(q,ridge.inputs['Vector']);link(control['Detail seed'],ridge.inputs['Phase Offset'])
    def mix(a,b,f,name):
        n=node('ShaderNodeMixRGB',name)
        for v,s in zip((f,a,b),n.inputs):link(v,s)
        return n.outputs[0]
    pattern=mix(grain.outputs['Fac'],pore_range.outputs[0],math('GREATER_THAN',control['Detail pattern'],.5,'Pore selection'),'Grain or pores')
    pattern=mix(pattern,ridge.outputs['Fac'],math('GREATER_THAN',control['Detail pattern'],1.5,'Ridge selection'),'Final pattern')
    centered=math('SUBTRACT',pattern,.5,'Centered variation')
    def amount(variation,offset,name):
        v=math('MULTIPLY',centered,control[variation],name+' variation')
        v=math('ADD',v,control[offset],name+' offset')
        return math('MULTIPLY',v,control['Detail mask'],name+' mask')
    gain=math('ADD',1,amount('Colour variation','Colour wash','Colour'),'Colour gain')
    n=node('ShaderNodeMixRGB','Colour modulation');n.blend_type='MULTIPLY';n.inputs[0].default_value=1
    link(current('Base Color'),n.inputs[1]);link(gain,n.inputs[2]);link(n.outputs[0],shader.inputs['Base Color'])
    rough=math('ADD',current('Roughness'),amount('Roughness variation','Roughness offset','Roughness'),'Roughness modulation')
    rough.node.use_clamp=True;link(rough,shader.inputs['Roughness'])
    depth=math('MULTIPLY',pattern,control['Micro relief'],'Relief depth')
    depth=math('MULTIPLY',depth,control['Detail mask'],'Relief mask')
    bump=node('ShaderNodeBump','Micro relief');bump.inputs['Distance'].default_value=1
    if shader.inputs['Normal'].is_linked:link(current('Normal'),bump.inputs['Normal'])
    link(depth,bump.inputs['Height']);link(bump.outputs['Normal'],shader.inputs['Normal'])


def parts(context):
    from .ui import adjustment_parts
    result=adjustment_parts(context)
    if not result:raise ValueError('Activate a painted material layer first.')
    if 'Detail mask' not in result['surface'].inputs:raise ValueError('Enable the latest layer controls first.')
    return result


def local_parts(context):
    old=parts(context);key=old['mask']['tw_material_key']
    mat=core.owned_material(core.selected_mesh(context))
    return mat,material_paint.nodes_for(mat,key)


def detail_mask(context):
    """Create an independent black mask; never repurpose coverage pixels."""
    p=parts(context);obj=core.selected_mesh(context)
    size=core.image_size(p['mask'].image)
    if not obj.data.uv_layers.get(p['uv'].uv_map):raise ValueError('Restore the layer coverage UV first.')
    mat,p=local_parts(context)
    if 'detail_mask' not in p:
        image=bpy.data.images.new(core.PREFIX+obj.name+' detail mask',width=size[0],height=size[1],alpha=False)
        image.colorspace_settings.name='Non-Color';image.generated_color=(0,0,0,1)
        image['tw_owned']=True;image['tw_material_mask']=True
        image.pixels[0:4]=(0,0,0,1);image.update();image.pack()
        n=core.make_node(mat.node_tree,'ShaderNodeTexImage',core.PREFIX+'Detail mask',(-600,600))
        n.parent=p['mask'].parent;n.image=image;n.extension='EXTEND'
        n['tw_material_key']=p['mask']['tw_material_key'];n['tw_material_part']='detail_mask'
        mat.node_tree.links.new(p['uv'].outputs[0],n.inputs['Vector'])
        mat.node_tree.links.new(n.outputs['Color'],p['surface'].inputs['Detail mask'])
    else:n=p['detail_mask']
    material_paint.own_mask(mat,n)
    return mat,n


class TW_OT_DetailPaint(bpy.types.Operator):
    bl_idname='tw.detail_paint';bl_label='Paint detail mask';bl_options={'REGISTER','UNDO'}
    bl_description='Paint colour, roughness and micro relief locally; a new detail mask starts black and preserves coverage'
    erase:BoolProperty(default=False,options={'HIDDEN'})
    def execute(self,context):
        try:
            mat,mask=detail_mask(context)
            material_paint.activate(context,mat,mask,erase=self.erase)
            p=material_paint.nodes_for(mat,mask['tw_material_key']);p['mix'].mute=False
            return {'FINISHED'}
        except (ValueError,RuntimeError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}


class TW_OT_DetailPreset(bpy.types.Operator):
    bl_idname='tw.detail_preset';bl_label='Set surface detail preset';bl_options={'REGISTER','UNDO'}
    bl_description='Set editable detail controls without changing the coverage or detail mask pixels'
    preset:EnumProperty(items=[(x,x.title(),'') for x in ('MOTTLED','PORES','BRUSHED','WASH','OFF')])
    def execute(self,context):
        try:
            _,p=local_parts(context);inputs=p['surface'].inputs
            for name in ('Colour variation','Colour wash','Roughness variation','Roughness offset','Micro relief'):
                inputs[name].default_value=0
            values={
                'MOTTLED':{'Detail pattern':0,'Detail scale':8,'Detail stretch':(1,1,1),'Colour variation':.35,'Roughness variation':.25},
                'PORES':{'Detail pattern':1,'Detail scale':80,'Detail stretch':(1,1,1),'Roughness variation':-.25},
                'BRUSHED':{'Detail pattern':0,'Detail scale':25,'Detail stretch':(1,20,1),'Roughness variation':.3},
                'WASH':{'Colour wash':.25,'Roughness offset':.08},'OFF':{}}[self.preset]
            for name,value in values.items():inputs[name].default_value=value
            return {'FINISHED'}
        except (ValueError,RuntimeError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}


class TW_PT_SurfaceDetail(bpy.types.Panel):
    bl_label='Surface detail / wear';bl_parent_id='TW_PT_main'
    bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Texture Lab';bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        from .ui import adjustment_parts
        col=self.layout;p=adjustment_parts(context)
        if not p:col.label(text='Paint a material layer first.');return
        if 'Detail mask' not in p['surface'].inputs:
            col.operator('tw.upgrade_layer',text='Enable surface detail controls');return
        col.label(text='Layer: '+layers.layer_name(p))
        if not layers.is_local(context):col.label(text='Click layer Paint to edit locally.');return
        row=col.row(align=True)
        for preset in ('MOTTLED','PORES','BRUSHED','WASH','OFF'):
            row.operator('tw.detail_preset',text=preset.title()).preset=preset
        inputs=p['surface'].inputs
        col.prop(p['surface'],'tw_detail_pattern',text='Pattern')
        for name in ('Detail scale','Detail stretch','Detail angle','Detail seed','Detail distortion'):
            col.prop(inputs[name],'default_value',text=name.removeprefix('Detail '))
        for name in ('Colour variation','Colour wash','Roughness variation','Roughness offset','Micro relief'):
            col.prop(inputs[name],'default_value',text=name)
        col.label(text='Relief in Blender units; 0 disables.')
        row=col.row(align=True);row.operator('tw.detail_paint',text='Paint detail mask')
        row.operator('tw.detail_paint',text='Erase detail mask').erase=True
        if 'detail_mask' in p:
            active=context.scene.tool_settings.image_paint.canvas==p['detail_mask'].image
            col.label(text='Painting details' if active else 'Detail mask exists',icon='BRUSH_DATA')
            op=col.operator('tw.layer_paint',text='Return to coverage painting');op.layer_key=p['mask']['tw_material_key']
        else:col.label(text='New detail mask starts empty.')
        col.label(text='Details remain inside painted coverage.')


CLASSES=(TW_OT_DetailPaint,TW_OT_DetailPreset,TW_PT_SurfaceDetail)
def get_pattern(node):
    socket=node.inputs.get('Detail pattern')
    return min(2,max(0,round(socket.default_value))) if socket else 0
def set_pattern(node,value):
    socket=node.inputs.get('Detail pattern')
    if socket:socket.default_value=value
def register():
    bpy.types.ShaderNodeGroup.tw_detail_pattern=EnumProperty(name='Pattern',
        items=[('GRAIN','Grain','Mottled surface variation',0),('PORES','Pores','Cellular pits',1),('RIDGES','Ridges','Directional bands',2)],
        get=get_pattern,set=set_pattern)
    for cls in CLASSES:bpy.utils.register_class(cls)
def unregister():
    for cls in reversed(CLASSES):bpy.utils.unregister_class(cls)
    del bpy.types.ShaderNodeGroup.tw_detail_pattern
