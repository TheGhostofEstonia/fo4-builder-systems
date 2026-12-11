"""Paint coverage independently of the selected texture set's PBR channels."""
import hashlib
import json
from math import pi
import bpy
import numpy as np
from . import core,paint_uv


def key(item, category):
    identity=(category,item.source_folder.replace('\\','/').casefold(),item.name)
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:20]


def nodes_for(material, layer_key):
    if not material or not material.use_nodes:
        return {}
    return {n.get('tw_material_part'):n for n in material.node_tree.nodes
            if n.get('tw_material_key')==layer_key}


def mask_shared(material,mask):
    """An editable mask belongs to exactly one material node."""
    return any(m.use_nodes and any(n.type=='TEX_IMAGE' and n.image==mask.image and n!=mask
                                  for n in m.node_tree.nodes)
               for m in bpy.data.materials)


def own_mask(material,mask):
    core.image_size(mask.image)
    if mask.image.library or mask_shared(material,mask):
        # Image.copy may restore packed bytes rather than unsaved live strokes.
        pixels=core.pixels(mask.image)
        image=mask.image.copy()
        image.pixels.foreach_set(pixels.ravel()); image.update(); image.pack()
        mask.image=image
    return mask


def surface_group(maps, uv_name, label):
    group=bpy.data.node_groups.new(core.PREFIX+label+' PBR','ShaderNodeTree')
    group['tw_material_surface']=True
    try:
        group.interface.new_socket(name='Vector',in_out='INPUT',socket_type='NodeSocketVector')
        group.interface.new_socket(name='Surface',in_out='OUTPUT',socket_type='NodeSocketShader')
        group.interface.new_socket(name='Coverage',in_out='OUTPUT',socket_type='NodeSocketFloat')
        group.interface.new_socket(name='Blend mask',in_out='OUTPUT',socket_type='NodeSocketFloat')
        group.interface.new_socket(name='Glow colour',in_out='OUTPUT',socket_type='NodeSocketColor')
        controls=(('Mask',0,0,1),('Hue',.5,0,1),('Saturation',1,0,2),('Value',1,0,2),
                  ('Roughness minimum',0,0,1),('Roughness maximum',1,0,1),
                  ('Normal strength',1,0,5),('Flip normal green',False,0,1),
                  ('Height strength',1,0,1),('Height distance',.025,0,1),('Edge breakup',0,0,2),
                  ('Paint relief',0,-.1,.1),('Mask black point',0,0,1),
                  ('Mask white point',1,0,1),('Invert mask',False,0,1),
                  ('Glow intensity',1 if 'emissive' in maps else 0,0,1000))
        for name,default,minimum,maximum in controls:
            socket=group.interface.new_socket(name=name,in_out='INPUT',socket_type='NodeSocketBool' if isinstance(default,bool) else 'NodeSocketFloat')
            socket.default_value=default
            if not isinstance(default,bool): socket.min_value=minimum; socket.max_value=maximum
        color=group.interface.new_socket(name='Glow colour',in_out='INPUT',socket_type='NodeSocketColor')
        color.default_value=(1,1,1,1)
        group['tw_surface_version']=6
        shader,textures=core.pbr_nodes(group,maps,uv_name)
        source=group.nodes.new('NodeGroupInput')
        output=group.nodes.new('NodeGroupOutput')
        def node(kind,name,xy): return core.make_node(group,kind,name,xy)
        glow=node('ShaderNodeMixRGB','Glow colour multiplier',(-200,900)); glow.blend_type='MULTIPLY'
        glow.inputs[0].default_value=1; glow.inputs[1].default_value=(1,1,1,1)
        if 'emissive' in textures: group.links.new(textures['emissive'].outputs['Color'],glow.inputs[1])
        group.links.new(source.outputs['Glow colour'],glow.inputs[2])
        group.links.new(glow.outputs[0],shader.inputs['Emission Color'])
        group.links.new(glow.outputs[0],output.inputs['Glow colour'])
        group.links.new(source.outputs['Glow intensity'],shader.inputs['Emission Strength'])
        for texture in textures.values():
            group.links.new(source.outputs['Vector'],texture.inputs['Vector'])
        if 'color' in textures:
            grade=node('ShaderNodeHueSaturation','Colour adjustment',(-200,400))
            group.links.new(textures['color'].outputs['Color'],grade.inputs['Color'])
            for name in ('Hue','Saturation','Value'): group.links.new(source.outputs[name],grade.inputs[name])
            group.links.new(grade.outputs[0],shader.inputs['Base Color'])
        rough=node('ShaderNodeMapRange','Roughness range',(-200,650))
        rough.inputs['Value'].default_value=shader.inputs['Roughness'].default_value
        if shader.inputs['Roughness'].is_linked:
            group.links.new(shader.inputs['Roughness'].links[0].from_socket,rough.inputs['Value'])
        group.links.new(source.outputs['Roughness minimum'],rough.inputs['To Min'])
        group.links.new(source.outputs['Roughness maximum'],rough.inputs['To Max'])
        group.links.new(rough.outputs[0],shader.inputs['Roughness'])
        if 'normal' in textures or 'normal_dx' in textures:
            normal=next(n for n in group.nodes if n.type=='NORMAL_MAP')
            decoded=normal.inputs['Color'].links[0].from_socket
            separate=node('ShaderNodeSeparateColor','Normal channels',(-450,-250))
            flip=node('ShaderNodeMath','Flip green',(-200,-400)); flip.operation='SUBTRACT'; flip.inputs[0].default_value=1
            combine=node('ShaderNodeCombineColor','DirectX to OpenGL',(0,-400))
            choose=node('ShaderNodeMixRGB','Normal convention',(180,-400))
            group.links.new(decoded,separate.inputs[0])
            group.links.new(separate.outputs['Green'],flip.inputs[1])
            for channel in ('Red','Blue'): group.links.new(separate.outputs[channel],combine.inputs[channel])
            group.links.new(flip.outputs[0],combine.inputs['Green'])
            group.links.new(source.outputs['Flip normal green'],choose.inputs[0])
            group.links.new(decoded,choose.inputs[1]); group.links.new(combine.outputs[0],choose.inputs[2])
            group.links.new(choose.outputs[0],normal.inputs['Color'])
            group.links.new(source.outputs['Normal strength'],normal.inputs['Strength'])
        if 'height' in textures:
            bump=next(n for n in group.nodes if n.type=='BUMP')
            group.links.new(source.outputs['Height strength'],bump.inputs['Strength'])
            group.links.new(source.outputs['Height distance'],bump.inputs['Distance'])
            detail=textures['height'].outputs['Color']
        else:
            noise=node('ShaderNodeTexNoise','Edge grain',(-1200,1300))
            noise.inputs['Scale'].default_value=18; noise.inputs['Detail'].default_value=3
            group.links.new(source.outputs['Vector'],noise.inputs['Vector']); detail=noise.outputs['Fac']
        # Remap coverage procedurally; the original painted pixels stay editable.
        width=node('ShaderNodeMath','Mask range width',(-1400,600)); width.operation='SUBTRACT'
        group.links.new(source.outputs['Mask white point'],width.inputs[0])
        group.links.new(source.outputs['Mask black point'],width.inputs[1])
        safe_width=node('ShaderNodeMath','Nonzero mask width',(-1200,600)); safe_width.operation='MAXIMUM'
        safe_width.inputs[1].default_value=.00001; group.links.new(width.outputs[0],safe_width.inputs[0])
        upper=node('ShaderNodeMath','Mask upper limit',(-1000,600)); upper.operation='ADD'
        group.links.new(source.outputs['Mask black point'],upper.inputs[0]); group.links.new(safe_width.outputs[0],upper.inputs[1])
        levels=node('ShaderNodeMapRange','Mask levels',(-800,600)); levels.clamp=True
        group.links.new(source.outputs['Mask'],levels.inputs['Value'])
        group.links.new(source.outputs['Mask black point'],levels.inputs['From Min'])
        group.links.new(upper.outputs[0],levels.inputs['From Max'])
        inverse=node('ShaderNodeMath','Inverse mask levels',(-600,600)); inverse.operation='SUBTRACT'
        inverse.inputs[0].default_value=1;group.links.new(levels.outputs[0],inverse.inputs[1])
        polarity=node('ShaderNodeMixRGB','Mask polarity',(-400,600))
        group.links.new(source.outputs['Invert mask'],polarity.inputs[0])
        group.links.new(levels.outputs[0],polarity.inputs[1]); group.links.new(inverse.outputs[0],polarity.inputs[2])
        mask,gain=core.mask_transition(group,polarity.outputs[0],detail,node)
        edge_gain=node('ShaderNodeMath','Edge breakup amount',(-1000,1550)); edge_gain.operation='MULTIPLY'; edge_gain.inputs[1].default_value=4
        group.links.new(source.outputs['Edge breakup'],edge_gain.inputs[0]); group.links.new(edge_gain.outputs[0],gain)
        group.links.new(mask,output.inputs['Blend mask'])
        # Signed painted-mask height adds chips/dents over the source normal/bump.
        # Zero height is neutral, so older painted layers keep their appearance.
        depth=node('ShaderNodeMath','Painted depth',(-200,-700)); depth.operation='MULTIPLY'
        group.links.new(mask,depth.inputs[0]); group.links.new(source.outputs['Paint relief'],depth.inputs[1])
        relief=node('ShaderNodeBump','Painted relief',(400,-500))
        relief.inputs['Distance'].default_value=1
        previous=shader.inputs['Normal'].links[0].from_socket if shader.inputs['Normal'].is_linked else None
        if previous: group.links.new(previous,relief.inputs['Normal'])
        group.links.new(depth.outputs[0],relief.inputs['Height'])
        group.links.new(relief.outputs['Normal'],shader.inputs['Normal'])
        from . import surface_detail
        surface_detail.build(group,source,shader)
        group.links.new(shader.outputs[0],output.inputs['Surface'])
        if 'opacity' in textures:
            group.links.new(textures['opacity'].outputs['Color'],output.inputs['Coverage'])
        elif 'color' in textures:
            group.links.new(textures['color'].outputs['Alpha'],output.inputs['Coverage'])
        else:
            output.inputs['Coverage'].default_value=1
        return group
    except Exception:
        bpy.data.node_groups.remove(group)
        raise


def replace_surface(material,parts,maps,uv_name,label):
    replacement=surface_group(maps,uv_name,label)
    surface=parts['surface']; previous=surface.node_tree
    # Node-group replacement retains artistic controls and external graph links.
    values={socket.name:socket.default_value[:] if socket.type in {'VECTOR','RGBA'} else socket.default_value
            for socket in surface.inputs if hasattr(socket,'default_value') and not socket.is_linked}
    incoming=[(link.from_socket,socket.name) for socket in surface.inputs for link in socket.links]
    outgoing=[(socket.name,link.to_socket) for socket in surface.outputs for link in socket.links]
    surface.node_tree=replacement
    for name,value in values.items():
        if name in surface.inputs: surface.inputs[name].default_value=value
    for socket,name in incoming: material.node_tree.links.new(socket,surface.inputs[name])
    for name,socket in outgoing: material.node_tree.links.new(surface.outputs[name],socket)
    material.node_tree.links.new(parts['mask'].outputs['Color'],surface.inputs['Mask'])
    material.node_tree.links.new(surface.outputs['Blend mask'],parts['opacity'].inputs[0])
    surface['tw_source_uv']=uv_name
    if previous.users==0 and previous.get('tw_material_surface'):
        bpy.data.node_groups.remove(previous)


def upgrade_existing(context,layer_key):
    """Upgrade saved layer controls using its packed maps, independent of libraries."""
    obj=core.selected_mesh(context)
    parts=nodes_for(obj.active_material,layer_key)
    if not {'mask','uv','surface','opacity'}<=parts.keys() or not parts['surface'].node_tree:
        raise ValueError('Select an intact painted material layer first.')
    maps={n.name.casefold():n.image for n in parts['surface'].node_tree.nodes
          if n.type=='TEX_IMAGE' and n.name.casefold() in core.ROLES and n.image}
    if not maps: raise ValueError('This layer has no recognizable packed material maps to upgrade.')
    for image in [parts['mask'].image,*maps.values()]: core.image_size(image)
    uv_name=parts['surface'].get('tw_source_uv',parts['uv'].uv_map)
    if not obj.data.uv_layers.get(uv_name): raise ValueError('Restore the source UV map: '+uv_name)
    material=core.owned_material(obj)
    core.attributes.prepare(obj,material)
    parts=nodes_for(material,layer_key)
    mask=own_mask(material,parts['mask'])
    replace_surface(material,parts,maps,uv_name,parts['surface'].label)
    return material,mask


def prepare(context,item,category,resolution,update_only=False,unique_paint_uv=False,texel=.002):
    """resolution: pixels, or 'AUTO' to size a new canvas from surface area and paint UV fill."""
    obj=core.selected_mesh(context)
    layer_key=key(item,category)
    if update_only and not nodes_for(obj.active_material,layer_key):
        raise ValueError('Paint this texture set once before updating it.')
    # Validate every path and image before changing an existing painted layer.
    maps=core.load_maps(item,reload=update_only)
    for image in maps.values(): core.image_size(image)
    uv_name=paint_uv.prepare_for_paint(context,obj)
    material=core.owned_material(obj)
    core.attributes.prepare(obj,material)
    parts=nodes_for(material,layer_key)
    if parts:
        mask=parts['mask']
        uv_name=parts['surface'].get('tw_source_uv',parts['uv'].uv_map)
        own_mask(material,mask)
        replace_surface(material,parts,maps,uv_name,item.name)
        return material,mask
    if resolution=='AUTO':
        from . import mask_memory
        resolution=mask_memory.auto_resolution(obj,uv_name,texel)
    return add_layer(obj,material,maps,uv_name,layer_key,item.name,int(resolution))


def add_layer(obj,material,maps,uv_name,layer_key,label,resolution):
    """One PBR layer over a slot's existing surface; used for every painted slot."""
    coverage_uv=uv_name
    group=surface_group(maps,uv_name,label)
    nt=material.node_tree
    output=next((n for n in nt.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output),None)
    if output is None: output=core.make_node(nt,'ShaderNodeOutputMaterial','Material Output',(800,0))
    previous=output.inputs['Surface'].links[0].from_socket if output.inputs['Surface'].is_linked else None
    if previous is None: previous=core.make_node(nt,'ShaderNodeBsdfPrincipled','Original surface',(0,0)).outputs[0]
    frame=core.make_node(nt,'NodeFrame',core.PREFIX+label+' material paint',(0,-600))
    frame.label='Painted PBR | '+label
    def node(kind,part,xy):
        n=core.make_node(nt,kind,core.PREFIX+label+' '+part,xy)
        n.parent=frame; n['tw_material_key']=layer_key; n['tw_material_part']=part
        return n
    uv=node('ShaderNodeUVMap','uv',(-850,0)); uv.uv_map=coverage_uv
    source_uv=uv
    if coverage_uv!=uv_name:
        source_uv=node('ShaderNodeUVMap','source_uv',(-850,-350)); source_uv.uv_map=uv_name
    scale=node('ShaderNodeVectorMath','tiling',(-600,-200)); scale.operation='SCALE'
    scale.inputs['Scale'].default_value=1
    surface=node('ShaderNodeGroup','surface',(-300,-200)); surface.node_tree=group
    surface['tw_source_uv']=uv_name
    mask=node('ShaderNodeTexImage','mask',(-600,250)); mask.extension='EXTEND'
    image=bpy.data.images.new(core.PREFIX+obj.name+' '+label+' mask',width=resolution,height=resolution,alpha=False)
    image.colorspace_settings.name='Non-Color'; image.generated_color=(0,0,0,1)
    image['tw_owned']=True; image['tw_material_mask']=True
    image.pixels[0:4]=(0,0,0,1); image.update(); image.pack(); mask.image=image
    strength=node('ShaderNodeMath','opacity',(-300,250)); strength.operation='MULTIPLY'
    strength.inputs[1].default_value=1; strength.use_clamp=True
    coverage=node('ShaderNodeMath','coverage',(0,250)); coverage.operation='MULTIPLY'; coverage.use_clamp=True
    mix=node('ShaderNodeMixShader','mix',(250,0))
    nt.links.new(uv.outputs[0],mask.inputs['Vector'])
    nt.links.new(source_uv.outputs[0],scale.inputs[0]); nt.links.new(scale.outputs[0],surface.inputs['Vector'])
    nt.links.new(mask.outputs['Color'],surface.inputs['Mask'])
    nt.links.new(surface.outputs['Blend mask'],strength.inputs[0])
    nt.links.new(strength.outputs[0],coverage.inputs[0]); nt.links.new(surface.outputs['Coverage'],coverage.inputs[1])
    nt.links.new(coverage.outputs[0],mix.inputs[0]); nt.links.new(previous,mix.inputs[1])
    nt.links.new(surface.outputs['Surface'],mix.inputs[2]); nt.links.new(mix.outputs[0],output.inputs['Surface'])
    return material,mask


def activate(context,material,mask,erase=False,paint_on_top=False):
    obj=core.selected_mesh(context)
    if obj.active_material!=material:
        raise ValueError('Activate Paint or Erase selected material on the current object first.')
    layer_key=mask['tw_material_key'];part=mask['tw_material_part']
    paint_uv.prepare(context,obj)
    material=obj.active_material;mask=nodes_for(material,layer_key)[part]
    parts=nodes_for(material,mask['tw_material_key'])
    uv_name=parts['uv'].uv_map
    uv=context.active_object.data.uv_layers.get(uv_name)
    if uv is None: raise ValueError('Restore the painted material UV map: '+uv_name)
    context.active_object.data.uv_layers.active=uv
    targets=prepare_slots(context,layer_key,part)
    if paint_on_top and not erase:
        from . import layers
        # Validate all used slots before changing any of their stack orders.
        for mat,_ in targets:layers.stack(mat,strict=True)
        for mat,_ in targets:layers.bring_to_top(mat,layer_key)
    material=obj.active_material;mask=nodes_for(material,layer_key)[part]
    brush=core.activate_paint(context,material,mask,erase=erase,mask_mode=True)
    # Blender's material mode routes each face to that slot's own active image.
    # Separate images retain the existing copy-on-write ownership rules.
    if len(targets)>1:context.scene.tool_settings.image_paint.mode='MATERIAL'
    for mat,node in targets:
        for n in mat.node_tree.nodes:n.select=False
        node.select=True;mat.node_tree.nodes.active=node
        for i,image in enumerate(mat.texture_paint_images):
            if image==node.image:mat.paint_active_slot=i;break
    return brush


def prepare_slots(context,layer_key,part='mask'):
    """Make the current layer paintable on every used slot, retaining each base."""
    obj=core.selected_mesh(context);index=obj.active_material_index
    template=nodes_for(obj.active_material,layer_key)
    maps={n.name.casefold():n.image for n in template['surface'].node_tree.nodes
          if n.type=='TEX_IMAGE' and n.name.casefold() in core.ROLES and n.image}
    from . import mask_memory
    # New slot masks match the painting size, not an optimized stand-in.
    uv_name=template['uv'].uv_map;resolution=mask_memory.paint_size(template['mask'].image)
    used=sorted(set(np.unique(core.read_array(obj.data.polygons,'material_index',np.int32)).tolist())|{index})
    while len(obj.material_slots)<=max(used,default=0):obj.data.materials.append(None)
    targets=[]
    try:
        for slot in used:
            obj.active_material_index=slot
            mat=core.owned_material(obj);parts=nodes_for(mat,layer_key)
            if not parts:
                if not maps:raise ValueError('The selected layer has no stored texture maps for the other material slots.')
                add_layer(obj,mat,maps,uv_name,layer_key,template['surface'].parent.label.removeprefix('Painted PBR | '),resolution)
                parts=nodes_for(mat,layer_key)
                for socket in template['surface'].inputs:
                    if socket.name in parts['surface'].inputs and hasattr(socket,'default_value') and not socket.is_linked:
                        parts['surface'].inputs[socket.name].default_value=socket.default_value
                parts['tiling'].inputs['Scale'].default_value=template['tiling'].inputs['Scale'].default_value
            if part=='detail_mask' and part not in parts:
                source=template['detail_mask']
                node=core.make_node(mat.node_tree,'ShaderNodeTexImage',core.PREFIX+'Detail mask',(-600,600))
                node.parent=parts['mask'].parent;node.extension='EXTEND'
                node['tw_material_key']=layer_key;node['tw_material_part']='detail_mask'
                node.image=bpy.data.images.new(core.PREFIX+obj.name+' detail mask',width=resolution,height=resolution,alpha=False)
                node.image.colorspace_settings.name='Non-Color';node.image.generated_color=(0,0,0,1)
                node.image['tw_owned']=True;node.image['tw_material_mask']=True;node.image.pack()
                mat.node_tree.links.new(parts['uv'].outputs[0],node.inputs['Vector'])
                mat.node_tree.links.new(node.outputs['Color'],parts['surface'].inputs['Detail mask'])
                parts[part]=node
            mask_memory.ensure_paintable(parts[part].image)
            mask=own_mask(mat,parts[part]);parts['mix'].mute=False
            targets.append((mat,mask))
    finally:obj.active_material_index=index
    return targets


def activate_existing(context,layer_key,erase=False):
    """Resume existing pixels without depending on source files still being present."""
    obj=core.selected_mesh(context)
    paint_uv.prepare(context,obj)
    parts=nodes_for(obj.active_material,layer_key)
    if not parts:
        raise ValueError('Paint this texture set once before using its eraser.')
    core.image_size(parts['mask'].image)
    if not obj.data.uv_layers.get(parts['uv'].uv_map):
        raise ValueError('Restore the painted material UV map: '+parts['uv'].uv_map)
    material=core.owned_material(obj)
    core.attributes.prepare(obj,material)
    mask=own_mask(material,nodes_for(material,layer_key)['mask'])
    return activate(context,material,mask,erase=erase)


def active_brush(context):
    paint=context.scene.tool_settings.image_paint
    if context.mode!='PAINT_TEXTURE' or not paint.canvas or not paint.canvas.get('tw_material_mask'):
        raise ValueError('Click Paint selected material first.')
    obj=core.selected_mesh(context)
    material=obj.active_material
    matches=[n for n in material.node_tree.nodes if n.type=='TEX_IMAGE' and n.image==paint.canvas
             and n.get('tw_material_part') in {'mask','detail_mask'}] if material and material.use_nodes else []
    if (len(matches)!=1 or material.library
            or material.users>1+int(material.use_fake_user)
            or (obj.data.users>1 and obj.material_slots[obj.active_material_index].link!='OBJECT')
            or paint.canvas.library or mask_shared(material,matches[0])):
        raise ValueError('Paint target changed or is shared. Click Paint or Erase selected material to activate a local mask.')
    brush=paint.brush
    if not brush or brush.name not in {core.PREFIX+'Paint material',core.PREFIX+'Erase material'}:
        raise ValueError('Activate a Texture Workshop material brush first.')
    return brush


def set_brush_mask(context,path):
    brush=active_brush(context)
    image=core.read_image(bpy.path.abspath(path),data=True)
    texture=next((t for t in bpy.data.textures if t.type=='IMAGE' and t.get('tw_brush_mask') and t.image==image),None)
    if texture is None:
        texture=bpy.data.textures.new(core.PREFIX+'Brush mask',type='IMAGE')
        texture['tw_brush_mask']=True
        texture.image=image; texture.use_alpha=False
    brush.mask_texture=texture; brush.mask_texture_slot.mask_map_mode='VIEW_PLANE'
    if 'tw_stencil_id' in brush: del brush['tw_stencil_id']
    brush.mask_texture_slot.use_random=True
    brush.mask_texture_slot.random_angle=pi
    # Only the brush coverage is textured; the material's PBR files stay separate.
    brush.texture=None
    return brush
