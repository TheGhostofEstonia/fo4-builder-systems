"""Selected high-detail geometry projected onto an isolated low-detail target."""
from contextlib import contextmanager
import math
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
from . import core, bake


def selection(context):
    target=context.active_object
    if context.mode!='OBJECT':raise ValueError('Use Object Mode. Select detailed meshes, then select the simpler target last.')
    if not target or target.type!='MESH' or target not in context.selected_objects:
        raise ValueError('Select the simpler mesh last so it is the active target.')
    sources=[o for o in context.selected_objects if o!=target and o.type=='MESH']
    if not sources:raise ValueError('Select at least one detailed source and select the simpler target last.')
    if any(o.type!='MESH' for o in context.selected_objects):raise ValueError('Select only the source meshes and the simpler target.')
    if not target.data.polygons:raise ValueError('The target mesh has no faces.')
    return target,sources


@contextmanager
def source_copies(scene,sources,depsgraph):
    objects=[];meshes=[];material=None
    try:
        material=bpy.data.materials.new('TW geometry source');material.use_nodes=True
        shader=material.node_tree.nodes.get('Principled BSDF')
        emission=material.node_tree.nodes.new('ShaderNodeEmission');emission.inputs['Color'].default_value=(1,1,1,1)
        for source in sources:
            mesh=bpy.data.meshes.new_from_object(source.evaluated_get(depsgraph),preserve_all_data_layers=True,depsgraph=depsgraph)
            meshes.append(mesh)
            if not mesh.polygons:raise ValueError('Source has no evaluated faces: '+source.name)
            mesh.calc_loop_triangles()
            mesh.materials.clear();mesh.materials.append(material)
            mesh.polygons.foreach_set('material_index',np.zeros(len(mesh.polygons),np.int32))
            obj=bpy.data.objects.new('TW source | '+source.name,mesh);objects.append(obj)
            obj.matrix_world=source.matrix_world.copy();scene.collection.objects.link(obj)
        yield objects,material,shader,emission
    finally:
        for obj in objects:bpy.data.objects.remove(obj,do_unlink=True)
        for mesh in meshes:
            if mesh.users==0:bpy.data.meshes.remove(mesh)
        if material and material.users==0:bpy.data.materials.remove(material)


def world_geometry(objects):
    """World-space vertex rows and polygon index lists for BVH trees (exact mathutils transform)."""
    vertices=[];faces=[];offset=0
    for obj in objects:
        mesh=obj.data
        points=core.transform_points(obj.matrix_world,core.read_array(mesh.vertices,'co',np.float32,3))
        corners=(core.read_array(mesh.loops,'vertex_index',np.int64)+offset).tolist()
        starts=core.read_array(mesh.polygons,'loop_start',np.int64).tolist()
        totals=core.read_array(mesh.polygons,'loop_total',np.int64).tolist()
        vertices.append(points);faces.extend(corners[s:s+t] for s,t in zip(starts,totals))
        offset+=len(points)
    vertices=np.concatenate(vertices) if vertices else np.empty((0,3),np.float32)
    if not len(vertices) or not faces:raise ValueError('Geometry has no usable surface.')
    if not np.isfinite(vertices).all():raise ValueError('Geometry contains non-finite coordinates.')
    return vertices.tolist(),faces


def estimate_distance(target,sources):
    low,lf=world_geometry([target]);high,hf=world_geometry(sources)
    lo=np.array(low,np.float32);hi=np.array(high,np.float32)  # float32, as arrays of mathutils vectors were
    diagonal=float(np.linalg.norm(lo.max(0)-lo.min(0)))
    if diagonal<1e-10:raise ValueError('Target mesh has zero size.')
    if np.any(lo.max(0)<hi.min(0)-diagonal*.05) or np.any(hi.max(0)<lo.min(0)-diagonal*.05):
        raise ValueError('Source and target are not aligned. Place them at the same world position before baking.')
    low_tree=BVHTree.FromPolygons(low,lf);high_tree=BVHTree.FromPolygons(high,hf)
    maximum=0
    # Bounded samples estimate scale; full-resolution coverage baking validates hits.
    for vertices,tree in ((low,high_tree),(high,low_tree)):
        for point in vertices[::max(1,len(vertices)//8192)]:
            hit=tree.find_nearest(point)
            if hit[0] is not None:maximum=max(maximum,hit[3])
    return max(diagonal*.002,maximum*1.15+diagonal*.001)


def make_cage(scene,target,distance):
    matrix=target.matrix_world.copy();determinant=matrix.to_3x3().determinant()
    if abs(determinant)<1e-12:raise ValueError('The target has zero scale on an axis.')
    mesh=target.data.copy();mesh.materials.clear()
    try:
        # Average normals AFTER transforming the surface. Transforming an already
        # averaged normal skews cage rays at corners of non-uniformly scaled meshes.
        mesh.transform(matrix);mesh.update()
        signed_distance=distance if determinant>0 else -distance
        co=core.read_array(mesh.vertices,'co',np.float32,3)
        normals=core.read_array(mesh.vertices,'normal',np.float32,3)
        mesh.vertices.foreach_set('co',(co+normals*np.float32(signed_distance)).ravel())
        mesh.transform(matrix.inverted())
        mesh.update()
        cage=bpy.data.objects.new('TW projection cage',mesh);cage.matrix_world=matrix.copy()
        scene.collection.objects.link(cage);cage.hide_render=True
        return cage
    except Exception:
        bpy.data.meshes.remove(mesh);raise


def combine_normals(base,detail):
    """Reorient target micro detail onto the projected geometry normal (RNM)."""
    a=base[:,:,:3]*2-1;b=detail[:,:,:3]*2-1
    a/=np.maximum(np.linalg.norm(a,axis=2,keepdims=True),1e-8)
    b/=np.maximum(np.linalg.norm(b,axis=2,keepdims=True),1e-8)
    t=a.copy();t[:,:,2]+=1
    u=b*np.array([-1,-1,1],np.float32)
    result=t*np.sum(t*u,axis=2,keepdims=True)-u*t[:,:,2:3]
    result/=np.maximum(np.linalg.norm(result,axis=2,keepdims=True),1e-8)
    out=base.copy();out[:,:,:3]=result*.5+.5;out[:,:,3]=1
    return out


def edge_repairs(valid,hits):
    """Fill only one-pixel UV-border misses from directly adjacent successful hits."""
    padded=np.pad(valid,1)
    interior=valid&padded[:-2,1:-1]&padded[2:,1:-1]&padded[1:-1,:-2]&padded[1:-1,2:]
    missing=valid&~hits;remaining=missing.copy();repairs=[]
    for dy,dx in ((0,1),(0,-1),(1,0),(-1,0),(1,1),(1,-1),(-1,1),(-1,-1)):
        donor=np.roll(hits&valid,(dy,dx),axis=(0,1))
        if dy>0:donor[:dy]=False
        if dy<0:donor[dy:]=False
        if dx>0:donor[:,:dx]=False
        if dx<0:donor[:,dx:]=False
        repair=remaining&~interior&donor
        if repair.any():repairs.append((repair,dy,dx));remaining[repair]=False
    return repairs,int(remaining.sum())


def project(context,scene,target,materials,sources,resolution,uv,depsgraph,distance=0):
    """Return DirectX tangent normals and a projection report; never edit originals."""
    images=[];nodes=[];cage=None;originals=[]
    settings=scene.render.bake
    try:
        with source_copies(scene,sources,depsgraph) as (copies,source_material,shader,emission):
            auto=distance==0
            distance=estimate_distance(target,copies) if auto else distance
            if not math.isfinite(distance) or distance<=0:raise ValueError('Projection distance must be positive, or zero for automatic.')
            # Use the actual temporary scene's view layer only for baking. Sources were
            # evaluated from the user's dependency graph before entering this override.
            layer=scene.view_layers[0];layer.objects.active=target
            for obj in scene.objects:obj.select_set(False,view_layer=layer)
            target.select_set(True,view_layer=layer)
            for mat in materials:
                nt=mat.node_tree;out=bake.output(nt);originals.append((nt,out,out.inputs['Surface'].links[0].from_socket))
                tex=nt.nodes.new('ShaderNodeTexImage');white=nt.nodes.new('ShaderNodeEmission')
                white.inputs['Color'].default_value=(1,1,1,1);nt.links.new(white.outputs[0],out.inputs['Surface'])
                nodes.append((nt,tex,white));nt.nodes.active=tex
            def image(name):
                im=bpy.data.images.new('TW projection '+name,width=resolution,height=resolution,alpha=True,float_buffer=True)
                im.colorspace_settings.name='Non-Color';images.append(im)
                for nt,tex,_ in nodes:tex.image=im;nt.nodes.active=tex
                return im
            settings.use_clear=True;settings.margin=0;settings.use_selected_to_active=False;settings.use_cage=False
            with context.temp_override(scene=scene,view_layer=layer,object=target,active_object=target,
                                       selected_objects=[target],selected_editable_objects=[target]):
                coverage=image('UV coverage');bpy.ops.object.bake(type='EMIT',uv_layer=uv)
                valid=core.pixels(coverage)[:,:,0]>.99
            if not valid.any():raise ValueError('No target UV texels could be baked. Use new game UVs.')
            for nt,out,original in originals:nt.links.new(original,out.inputs['Surface'])
            for obj in copies:obj.select_set(True,view_layer=layer)
            selected=[target,*copies]
            out=bake.output(source_material.node_tree)
            source_material.node_tree.links.new(emission.outputs[0],out.inputs['Surface'])
            attempts=[];normal=None
            with context.temp_override(scene=scene,view_layer=layer,object=target,active_object=target,
                                       selected_objects=selected,selected_editable_objects=selected):
                for attempt in range(3 if auto else 1):
                    cage=make_cage(scene,target,distance)
                    settings.use_selected_to_active=True;settings.use_cage=True;settings.cage_object=cage
                    settings.cage_extrusion=0;settings.max_ray_distance=distance*2
                    hit=image('source hits');bpy.ops.object.bake(type='EMIT',uv_layer=uv)
                    hits=core.pixels(hit)[:,:,0]>.5
                    repairs,missed=edge_repairs(valid,hits)
                    repaired=sum(int(mask.sum()) for mask,_,_ in repairs)
                    attempts.append({'distance':distance,'missed_texels':missed,'edge_repaired_texels':repaired})
                    if not missed:
                        source_material.node_tree.links.new(shader.outputs[0],out.inputs['Surface'])
                        normal=image('normal');settings.margin=8
                        settings.normal_space='TANGENT';settings.normal_r='POS_X';settings.normal_g='NEG_Y';settings.normal_b='POS_Z'
                        bpy.ops.object.bake(type='NORMAL',uv_layer=uv)
                        normal=core.pixels(normal).copy()
                        for mask,dy,dx in repairs:normal[mask]=np.roll(normal,(dy,dx),axis=(0,1))[mask]
                        break
                    settings.cage_object=None;cage_mesh=cage.data
                    bpy.data.objects.remove(cage,do_unlink=True);bpy.data.meshes.remove(cage_mesh);cage=None
                    distance*=2
            if normal is None:
                raise ValueError(f"Projection missed {missed:,} of {int(valid.sum()):,} target texels. Align the meshes, check missing source parts, or set Projection distance in Advanced.")
            backwards=int(np.count_nonzero(normal[:,:,2][valid]<.499))
            if backwards:
                raise ValueError(f'{backwards:,} of {int(valid.sum()):,} projected normal pixels face behind the target surface. Check face direction or use a closer low-detail shape.')
            return normal,valid,{'sources':[o.name for o in sources],'source_triangles':sum(len(o.data.loop_triangles) for o in copies),
                                 'target_triangles':len(target.data.polygons),'automatic_distance':auto,
                                 'attempts':attempts,'covered_texels':int(valid.sum()),'missed_texels':0,'edge_repaired_texels':repaired,
                                 'normal_format':'BC5_UNORM, DirectX tangent-space, mipmapped',
                                 'scope':'Source geometry; target materials and optional target normal/bump detail'}
    finally:
        settings.cage_object=None;settings.use_cage=False;settings.use_selected_to_active=False;settings.margin=8
        if cage:
            mesh=cage.data;bpy.data.objects.remove(cage,do_unlink=True);bpy.data.meshes.remove(mesh)
        for nt,out,original in originals:nt.links.new(original,out.inputs['Surface'])
        for nt,tex,white in nodes:nt.nodes.remove(tex);nt.nodes.remove(white)
        for im in images:bpy.data.images.remove(im)
