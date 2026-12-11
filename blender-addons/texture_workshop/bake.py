"""Disposable mesh/material copies and channel extraction for game-map baking."""
from contextlib import contextmanager
import bpy
import numpy as np
from . import core,map_controls

CHANNELS=('color','roughness','specular','metallic','alpha','glow')

def output(nt):
    node=next((n for n in nt.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output),None)
    if not node or not node.inputs['Surface'].is_linked: raise ValueError('Material needs a connected surface output.')
    return node

def value(socket):
    return socket.links[0].from_socket if socket.is_linked else (tuple(socket.default_value) if hasattr(socket.default_value,'__len__') else socket.default_value)

def connect(nt, source, target):
    for link in list(target.links): nt.links.remove(link)
    if hasattr(source,'node'): nt.links.new(source,target)
    elif target.type=='RGBA': target.default_value=source if isinstance(source,tuple) else (source,source,source,1)
    else: target.default_value=source

def mix(nt,a,b,factor):
    node=nt.nodes.new('ShaderNodeMixRGB')
    for source,target in zip((factor,a,b),node.inputs): connect(nt,source,target)
    return node.outputs[0]

def multiply(nt,a,b):
    node=nt.nodes.new('ShaderNodeMixRGB');node.blend_type='MULTIPLY';node.inputs[0].default_value=1
    connect(nt,a,node.inputs[1]);connect(nt,b,node.inputs[2]);return node.outputs[0]

def channels(nt,socket,policy='SPECULAR',visiting=None):
    """Follow actual shader links, including groups and mute bypass. Reject unknowns."""
    visiting=set() if visiting is None else visiting
    key=(nt.as_pointer(),socket.as_pointer())
    if key in visiting: raise ValueError('Cyclic shader graph cannot be baked.')
    visiting.add(key)
    try:
        n=socket.node
        def branch(s):
            if not s.is_linked: raise ValueError('Unconnected shader branch: '+n.name)
            return channels(nt,s.links[0].from_socket,policy,visiting)
        if n.mute:
            link=next((l for l in n.internal_links if l.to_socket==socket),None)
            if link:return branch(link.from_socket)
            raise ValueError('No supported mute bypass: '+n.name)
        if n.type=='REROUTE':return branch(n.inputs[0])
        if n.type=='BSDF_PRINCIPLED':
            result={k:value(n.inputs[s]) for k,s in [('color','Base Color'),('roughness','Roughness'),
                    ('specular','Specular IOR Level'),('metallic','Metallic'),('alpha','Alpha')]}
            result['glow']=multiply(nt,value(n.inputs['Emission Color']),value(n.inputs['Emission Strength']))
            # Accumulate associated colour through transparent shader mixtures.
            result['color']=multiply(nt,result['color'],result['alpha'])
            result['glow']=multiply(nt,result['glow'],result['alpha'])
            if policy=='METALNESS':
                bw=nt.nodes.new('ShaderNodeRGBToBW');connect(nt,result['color'],bw.inputs[0])
                # Use the authored unassociated colour for the reflectance policy.
                connect(nt,value(n.inputs['Base Color']),bw.inputs[0])
                result['specular']=mix(nt,.04,bw.outputs[0],result['metallic'])
                result['specular']=map_controls.metal_specular(nt,n,result['specular'])
            return result
        if n.type=='MIX_SHADER':
            a,b=branch(n.inputs[1]),branch(n.inputs[2]);f=value(n.inputs[0])
            return {k:mix(nt,a[k],b[k],f) for k in CHANNELS}
        if n.type in {'BSDF_TRANSPARENT','EMISSION'}:
            result=dict(color=(0,0,0,1),roughness=.5,specular=0,metallic=0,alpha=0,glow=(0,0,0,1))
            if n.type=='EMISSION':
                result.update(alpha=1,glow=multiply(nt,value(n.inputs['Color']),value(n.inputs['Strength'])))
            return result
        if n.type=='GROUP':
            tree=n.node_tree
            out=next(x for x in tree.nodes if x.type=='GROUP_OUTPUT' and x.is_active_output)
            inner=next(s for s in out.inputs if s.identifier==socket.identifier)
            if not inner.is_linked:raise ValueError('Unconnected shader group: '+n.name)
            values=channels(tree,inner.links[0].from_socket,policy,visiting)
            result={}
            for k in CHANNELS:
                added=tree.interface.new_socket(name='TW bake '+k,in_out='OUTPUT',socket_type='NodeSocketColor')
                connect(tree,values[k],out.inputs[added.identifier])
                result[k]=n.outputs[added.identifier]
            return result
        raise ValueError('Unsupported surface node '+n.name+' ('+n.type+'). Use Principled, Emission, Transparent or Mix Shader.')
    finally:visiting.remove(key)

def copy_tree(nt,groups,uv,ancestry=()):
    if nt.as_pointer() in ancestry:raise ValueError('Recursive node groups cannot be baked.')
    ancestry=(*ancestry,nt.as_pointer())
    for n in list(nt.nodes):
        if n.type=='GROUP' and n.node_tree:
            original=n.node_tree
            if original.as_pointer() in ancestry:raise ValueError('Recursive node group: '+n.name)
            n.node_tree=original.copy();groups.append(n.node_tree)
            copy_tree(n.node_tree,groups,uv,(*ancestry,original.as_pointer()))
        elif n.type=='TEX_IMAGE' and not n.inputs['Vector'].is_linked:
            coord=nt.nodes.new('ShaderNodeUVMap');coord.uv_map=uv;nt.links.new(coord.outputs[0],n.inputs['Vector'])
        elif n.type=='TEX_COORD' and n.outputs['UV'].is_linked:
            coord=nt.nodes.new('ShaderNodeUVMap');coord.uv_map=uv
            for link in list(n.outputs['UV'].links):nt.links.new(coord.outputs[0],link.to_socket)
        elif n.type=='NORMAL_MAP' and not n.uv_map:n.uv_map=uv

@contextmanager
def isolated(context,obj,uv_name='',new_uv=False,evaluated=True,projection_target=False):
    """Yield a disposable scene and mesh; source paint, materials and UI stay intact."""
    scene=clone=mesh=None;materials=[];groups=[]
    try:
        scene=bpy.data.scenes.new('TW isolated bake');scene.render.engine='CYCLES'
        scene.unit_settings.scale_length=context.scene.unit_settings.scale_length
        scene.cycles.device='CPU';scene.cycles.samples=1;scene.render.bake.margin=8
        # Blender 5.2 can stream disk-backed textures instead of allocating every
        # high-resolution image in full. Packed worker images are unpacked first.
        if hasattr(scene.render,'use_texture_cache'):
            scene.render.use_texture_cache=True
            scene.render.use_auto_generate_texture_cache=True
        if evaluated:
            deps=context.evaluated_depsgraph_get();evaluated_obj=obj.evaluated_get(deps)
            mesh=bpy.data.meshes.new_from_object(evaluated_obj,preserve_all_data_layers=True,depsgraph=deps)
        else:mesh=obj.data.copy()
        clone=bpy.data.objects.new('TW export | '+obj.name,mesh);clone.matrix_world=obj.matrix_world.copy()
        scene.collection.objects.link(clone)
        if not mesh.uv_layers and not new_uv:raise ValueError('Enable new game UVs or unwrap the target before exporting.')
        source=next((u.name for u in mesh.uv_layers if u.active_render),mesh.uv_layers.active.name if mesh.uv_layers.active else '')
        if projection_target and not new_uv and not uv_name:uv_name=source
        source_materials=list(mesh.materials)
        # Object-linked material overrides must also survive evaluated mesh copying.
        for i,slot in enumerate(obj.material_slots):
            if i<len(source_materials):source_materials[i]=slot.material
        # Clearing Blender's material slots also resets every face to slot zero.
        # Preserve assignments while replacing the slots with disposable copies.
        material_indices=np.empty(len(mesh.polygons),dtype=np.int32)
        mesh.polygons.foreach_get('material_index',material_indices)
        mesh.materials.clear()
        if not source_materials and projection_target:
            source_materials=[None]
            mesh.polygons.foreach_set('material_index',np.zeros(len(mesh.polygons),np.int32))
        for mat in source_materials:
            if (mat is None or not mat.use_nodes) and not projection_target:raise ValueError('Every used material slot needs a node material.')
            copied=mat.copy() if mat else bpy.data.materials.new('TW neutral target')
            was_nodes=bool(mat and mat.use_nodes);copied.use_nodes=True;copied.use_fake_user=False
            if mat and not was_nodes:
                shader=copied.node_tree.nodes.get('Principled BSDF')
                shader.inputs['Base Color'].default_value=mat.diffuse_color
                shader.inputs['Roughness'].default_value=mat.roughness
                shader.inputs['Metallic'].default_value=mat.metallic
            materials.append(copied);mesh.materials.append(copied)
            copy_tree(copied.node_tree,groups,source);output(copied.node_tree)
        if not materials:raise ValueError('Assign a material before exporting.')
        mesh.polygons.foreach_set('material_index',material_indices)
        # Per-object map controls follow the object; wire them into the disposable copies
        # so the bake matches the viewport even if later edits bypassed the control nodes.
        map_controls.copy(obj,clone)
        if map_controls.enabled(obj):
            for mat in materials:map_controls.ensure_material(mat)
        layer=scene.view_layers[0];layer.objects.active=clone;clone.select_set(True,view_layer=layer)
        with context.temp_override(scene=scene,view_layer=layer,object=clone,active_object=clone,
                                   selected_objects=[clone],selected_editable_objects=[clone]):
            if new_uv and mesh.edges:
                # Bevel intersections can leave connected edges only a few float32
                # rounding steps long. Their UVs collapse even after triangulation.
                # Weld only that numerical debris on the disposable export copy.
                points=np.empty(len(mesh.vertices)*3,np.float32);mesh.vertices.foreach_get('co',points)
                points=points.reshape(-1,3).astype(float)
                tolerance=float(np.max(np.abs(points)))*np.finfo(np.float32).eps*4
                edges=np.empty(len(mesh.edges)*2,np.int32);mesh.edges.foreach_get('vertices',edges)
                edges=edges.reshape(-1,2)
                lengths=np.linalg.norm(points[edges[:,0]]-points[edges[:,1]],axis=1)
                if tolerance>0 and np.any(lengths<=tolerance):
                    modifier=clone.modifiers.new('TW bevel precision repair','WELD')
                    modifier.mode='CONNECTED';modifier.merge_threshold=tolerance
                    bpy.ops.object.modifier_apply(modifier=modifier.name)
                    mesh=clone.data
            if projection_target or new_uv:
                # Freeze the exact triangles used by the tangent bake into the export mesh.
                # New game UVs also need planar faces when the painted mesh is warped.
                modifier=clone.modifiers.new('TW bake triangulation','TRIANGULATE')
                modifier.quad_method='FIXED'
                if hasattr(modifier,'keep_custom_normals'):modifier.keep_custom_normals=True
                bpy.ops.object.modifier_apply(modifier=modifier.name)
                mesh=clone.data
            if new_uv:
                if len(mesh.uv_layers)>=8:raise ValueError('Eight UV maps already exist. Choose an existing export UV.')
                uv=mesh.uv_layers.new(name='TW Game UV');mesh.uv_layers.active=uv
                uv_name=uv.name
                from . import paint_uv
                # Game maps sample the baked result, so larger islands are preferable
                # to the near-isometric paint atlas, which can starve thin faces of texels.
                coordinates,_=paint_uv.layout(context,clone,projection_angle=66,
                                              max_distortion=None,island_margin=.003)
                mesh.uv_layers[uv_name].data.foreach_set('uv',coordinates)
            if not mesh.uv_layers.get(uv_name):raise ValueError('Choose an existing export UV map.')
            mesh.uv_layers.active=mesh.uv_layers[uv_name];mesh.uv_layers[uv_name].active_render=True
            yield scene,clone,materials,uv_name
    finally:
        if clone:bpy.data.objects.remove(clone,do_unlink=True)
        if mesh and mesh.users==0:bpy.data.meshes.remove(mesh)
        for mat in materials:
            if mat.users==0:bpy.data.materials.remove(mat)
        for group in reversed(groups):
            bpy.data.node_groups.remove(group,do_unlink=True)
        if scene:bpy.data.scenes.remove(scene)

# Export reads only channel 0 of these maps, so one EMIT bake carries all three: each one's
# red channel goes to R, G or B through Separate/Combine Color (exact, no colour-to-float
# conversion) and is split back out afterwards. Every bake re-syncs the whole scene.
SCALARS=('roughness','specular','alpha')

def run(context,scene,obj,materials,resolution,uv,policy='SPECULAR',progress=None):
    graphs=[];image=None;result={}
    try:
        for mat in materials:
            nt=mat.node_tree;out=output(nt);original=out.inputs['Surface'].links[0].from_socket
            data=channels(nt,original,policy)
            emission=nt.nodes.new('ShaderNodeEmission');target=nt.nodes.new('ShaderNodeTexImage')
            packed=nt.nodes.new('ShaderNodeCombineColor');helpers=[emission,target,packed]
            for slot,channel in enumerate(SCALARS):
                red=nt.nodes.new('ShaderNodeSeparateColor');helpers.append(red)
                connect(nt,data[channel],red.inputs['Color']);nt.links.new(red.outputs['Red'],packed.inputs[slot])
            data=dict(data,scalars=packed.outputs[0])
            nt.nodes.active=target
            graphs.append((nt,out,original,data,emission,target,helpers))
        # One render target is enough. Keep the detached arrays, not seven image buffers.
        image=bpy.data.images.new('TW bake target',width=resolution,height=resolution,alpha=True,float_buffer=True)
        image.colorspace_settings.name='Non-Color'
        scene.render.bake.use_clear=True
        bakes=('color','scalars','glow','normal')
        for index,channel in enumerate(bakes):
            if progress:progress('Baking '+(', '.join(SCALARS) if channel=='scalars' else channel),index,len(bakes))
            for nt,out,original,data,emission,target,_ in graphs:
                target.image=image;nt.nodes.active=target
                if channel=='normal':nt.links.new(original,out.inputs['Surface'])
                else:
                    connect(nt,data[channel],emission.inputs['Color']);nt.links.new(emission.outputs[0],out.inputs['Surface'])
            scene.render.bake.normal_space='TANGENT';scene.render.bake.normal_r='POS_X'
            scene.render.bake.normal_g='NEG_Y';scene.render.bake.normal_b='POS_Z'
            bpy.ops.object.bake(type='NORMAL' if channel=='normal' else 'EMIT',uv_layer=uv)
            pixels=core.pixels(image)
            if channel=='scalars':
                for slot,name in enumerate(SCALARS):result[name]=np.ascontiguousarray(pixels[:,:,[slot,slot,slot,3]])
            else:result[channel]=pixels
        return result
    finally:
        for nt,out,original,data,emission,target,helpers in graphs:
            nt.links.new(original,out.inputs['Surface'])
            for node in helpers:nt.nodes.remove(node)
        if image:bpy.data.images.remove(image)
