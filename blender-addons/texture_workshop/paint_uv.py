"""Physical paint UVs and transactional transfer of existing coverage masks."""
import hashlib
import json
from math import radians
import bpy
import numpy as np

UV_KEY='tw_coverage_uv'
SOURCE_KEY='tw_coverage_source_uv'
VERSION=2


class WarpedFacesError(ValueError):
    """UV layout needs planar geometry before painting can start."""


def signature(obj):
    """Translation, rotation and uniform object scale do not require a new atlas."""
    mesh=obj.data
    co=np.empty(len(mesh.vertices)*3,np.float32);mesh.vertices.foreach_get('co',co)
    loops=np.empty(len(mesh.loops),np.int32);mesh.loops.foreach_get('vertex_index',loops)
    counts=np.empty(len(mesh.polygons),np.int32);mesh.polygons.foreach_get('loop_total',counts)
    matrix=np.asarray(obj.matrix_world.to_3x3(),dtype=float)
    metric=matrix.T@matrix
    metric/=max(float(np.linalg.norm(metric)),1e-30)
    return hashlib.sha256(co.tobytes()+loops.tobytes()+counts.tobytes()+np.round(metric,6).tobytes()).hexdigest()


def uv_hash(uv):
    data=np.empty(len(uv.data)*2,np.float32);uv.data.foreach_get('uv',data)
    return hashlib.sha256(data.tobytes()).hexdigest()


def source_uv(obj,active_name):
    # Kept for older saved workflows; new PBR layers use the physical paint UV.
    return obj.data.get(SOURCE_KEY,active_name) if active_name==obj.data.get(UV_KEY) else active_name


def layout(context,obj,projection_angle=5,*,max_distortion=1.02,island_margin=.01):
    """Unwrap a disposable mesh in physical coordinates; never apply user transforms."""
    from . import uv_audit
    scene=clone=mesh=None
    try:
        scene=bpy.data.scenes.new('TW UV preparation')
        mesh=obj.data.copy();mesh.materials.clear()
        clone=bpy.data.objects.new('TW UV preparation',mesh);scene.collection.objects.link(clone)
        while mesh.uv_layers:mesh.uv_layers.remove(mesh.uv_layers[0])
        mesh.uv_layers.new(name='TW Paint UV')
        co=np.empty(len(mesh.vertices)*3,np.float32);mesh.vertices.foreach_get('co',co)
        co=co.reshape(-1,3).astype(float)
        world=co@np.asarray(obj.matrix_world.to_3x3(),dtype=float).T
        if not len(world) or not np.isfinite(world).all():raise ValueError('Mesh coordinates must be finite and contain faces.')
        extent=float(np.linalg.norm(np.ptp(world,axis=0)))
        if extent<=1e-12:raise ValueError('The mesh has zero physical size; restore its scale before painting.')
        world=(world-world.mean(axis=0))/extent
        mesh.vertices.foreach_set('co',world.astype(np.float32).ravel())
        for collection in (mesh.vertices,mesh.edges,mesh.polygons):
            collection.foreach_set('hide',np.zeros(len(collection),bool))
            collection.foreach_set('select',np.ones(len(collection),bool))
        mesh.update();mesh.calc_loop_triangles()
        if not mesh.loop_triangles:raise ValueError('The mesh has no faces to paint.')
        points=world.astype(np.float32).astype(float)
        corners=np.empty(len(mesh.loop_triangles)*3,np.int32);mesh.loop_triangles.foreach_get('vertices',corners)
        triangles=points[corners.reshape(-1,3)]
        areas=np.linalg.norm(np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0]),axis=1)
        if np.any(areas<=1e-14):raise ValueError('Zero-area faces cannot receive paint. Merge or remove degenerate geometry first.')
        layer=scene.view_layers[0];layer.objects.active=clone;clone.select_set(True,view_layer=layer)
        with context.temp_override(scene=scene,view_layer=layer,object=clone,active_object=clone,
                                   selected_objects=[clone],selected_editable_objects=[clone]):
            bpy.ops.object.mode_set(mode='EDIT')
            try:
                with context.temp_override(edit_object=clone,objects_in_mode=[clone],objects_in_mode_unique_data=[clone]):
                    bpy.ops.mesh.select_all(action='SELECT')
                    # Small projection cones trade extra seams for low distortion.
                    # scale_to_bounds=False prevents independent U/V stretching.
                    bpy.ops.uv.smart_project(angle_limit=radians(projection_angle),island_margin=island_margin,
                                             correct_aspect=False,scale_to_bounds=False)
            finally:bpy.ops.object.mode_set(mode='OBJECT')
        report=uv_audit.measure(clone,mesh.uv_layers.active.name,1024,1024)
        if (report['degenerate_faces'] or report['outside_0_1_faces'] or
                (max_distortion is not None and report['distortion_max']>max_distortion)):
            # Even planar triangles can stretch when Smart Project groups their
            # normals. Retry smaller cones before blaming repaired geometry.
            if projection_angle>1 and all(p.loop_total==3 for p in mesh.polygons):
                return layout(context,obj,projection_angle=1,max_distortion=max_distortion,island_margin=island_margin)
            raise WarpedFacesError('This mesh contains warped faces that cannot unwrap without stretching. Triangulate the warped faces, then retry.')
        report['projection_angle_degrees']=projection_angle
        data=np.empty(len(mesh.loops)*2,np.float32);mesh.uv_layers.active.data.foreach_get('uv',data)
        return data,report
    finally:
        if clone:bpy.data.objects.remove(clone,do_unlink=True)
        if mesh and mesh.users==0:bpy.data.meshes.remove(mesh)
        if scene:bpy.data.scenes.remove(scene)


def transfer(context,obj,source,old_uv,coordinates,extension='EXTEND'):
    """Bake only mask values between UV maps, without evaluating the user's shader."""
    from . import core
    width,height=core.image_size(source)
    if not obj.data.uv_layers.get(old_uv):raise ValueError('Restore the painted mask UV: '+old_uv)
    if len(obj.data.uv_layers)>=8:raise ValueError('Mask transfer needs one temporary UV slot. Free an unused UV map first.')
    scene=clone=mesh=material=image=None;success=False
    try:
        scene=bpy.data.scenes.new('TW mask transfer');scene.render.engine='CYCLES'
        scene.cycles.device='CPU';scene.cycles.samples=1
        scene.render.bake.margin=8;scene.render.bake.use_clear=True
        mesh=obj.data.copy();mesh.materials.clear()
        clone=bpy.data.objects.new('TW mask transfer',mesh);scene.collection.objects.link(clone)
        mesh.polygons.foreach_set('material_index',np.zeros(len(mesh.polygons),np.int32))
        mesh.polygons.foreach_set('hide',np.zeros(len(mesh.polygons),bool))
        uv=mesh.uv_layers.new(name='TW transfer target');uv.data.foreach_set('uv',coordinates)
        mesh.uv_layers.active=uv;uv.active_render=True
        material=bpy.data.materials.new('TW mask transfer');material.use_nodes=True
        mesh.materials.append(material);nt=material.node_tree;nt.nodes.clear()
        output=nt.nodes.new('ShaderNodeOutputMaterial');emission=nt.nodes.new('ShaderNodeEmission')
        texture=nt.nodes.new('ShaderNodeTexImage');texture.image=source;texture.extension=extension
        coord=nt.nodes.new('ShaderNodeUVMap');coord.uv_map=old_uv
        nt.links.new(coord.outputs[0],texture.inputs['Vector'])
        nt.links.new(texture.outputs['Color'],emission.inputs['Color']);nt.links.new(emission.outputs[0],output.inputs['Surface'])
        image=bpy.data.images.new(source.name+' | repaired UV',width=width,height=height,alpha=False,float_buffer=True)
        image.colorspace_settings.name='Non-Color'
        for key in source.keys():image[key]=source[key]
        image['tw_owned']=True;image['tw_material_mask']=True
        target=nt.nodes.new('ShaderNodeTexImage');target.image=image;nt.nodes.active=target
        layer=scene.view_layers[0];layer.objects.active=clone;clone.select_set(True,view_layer=layer)
        with context.temp_override(scene=scene,view_layer=layer,object=clone,active_object=clone,
                                   selected_objects=[clone],selected_editable_objects=[clone]):
            bpy.ops.object.bake(type='EMIT',uv_layer=uv.name)
        image.pack();success=True;return image
    finally:
        if clone:bpy.data.objects.remove(clone,do_unlink=True)
        if mesh and mesh.users==0:bpy.data.meshes.remove(mesh)
        if material and material.users==0:bpy.data.materials.remove(material)
        if scene:bpy.data.scenes.remove(scene)
        if image and not success:bpy.data.images.remove(image)


def prepare(context,obj,force=False):
    """Stage every UV/material/image change; commit only after every mask transfers."""
    from . import bake,material_paint
    if obj.library or obj.data.library:raise ValueError('Paint preparation requires a local editable mesh.')
    fingerprint=signature(obj);owned=obj.data.get(UV_KEY);current=obj.data.uv_layers.get(owned or '')
    if (not force and current and obj.data.get('tw_paint_uv_version')==VERSION
            and obj.data.get('tw_paint_shape')==fingerprint and obj.data.get('tw_paint_uv_hash')==uv_hash(current)):
        return current.name
    from . import mask_memory
    # Transfer full-resolution coverage into the new layout, never optimized stand-ins.
    mask_memory.restore_object(obj)
    coordinates,report=layout(context,obj)
    original=obj.data;slots=[(s.link,s.material) for s in obj.material_slots]
    mode=obj.mode;active_slot=obj.active_material_index
    mesh=original.copy();materials=[];groups=[];images=[];committed=False
    render=next((u.name for u in original.uv_layers if u.active_render),'')
    try:
        uv=mesh.uv_layers.get(owned or '') if original.get('tw_paint_uv_version')==VERSION else None
        if uv is None:
            if len(mesh.uv_layers)>=8:raise ValueError('Free an unused UV map before preparing paint UVs.')
            uv=mesh.uv_layers.new(name='TW Paint UV')
        uv.data.foreach_set('uv',coordinates);name=uv.name
        replacements={}
        for index,(_,mat) in enumerate(slots):
            if not mat or not mat.use_nodes:continue
            keys={n.get('tw_material_key') for n in mat.node_tree.nodes if n.get('tw_material_part')=='mask'}
            if not keys:continue
            copy=mat.copy();copy.use_fake_user=False;materials.append(copy);replacements[index]=copy
            # Pin implicit base UVs and isolate normal-map groups before changing them.
            bake.copy_tree(copy.node_tree,groups,render)
            for key in keys:
                parts=material_paint.nodes_for(copy,key)
                if not {'uv','mask','surface','tiling'}<=parts.keys():raise ValueError('Restore the incomplete painted layer before UV repair.')
                old_uv=parts['uv'].uv_map
                for part in ('mask','detail_mask'):
                    if part not in parts:continue
                    node=parts[part]
                    if node.image is None:raise ValueError('Restore the missing painted mask image before UV repair.')
                    image=transfer(context,obj,node.image,old_uv,coordinates,node.extension)
                    images.append(image);node.image=image
                parts['uv'].uv_map=name
                if 'source_uv' in parts:parts['source_uv'].uv_map=name
                parts['surface']['tw_source_uv']=name
                # Tangent-space normals must use the same basis as the PBR textures.
                for node in parts['surface'].node_tree.nodes:
                    if node.type=='NORMAL_MAP':node.uv_map=name
        mesh.uv_layers.active=mesh.uv_layers[name]
        if render and mesh.uv_layers.get(render):mesh.uv_layers[render].active_render=True
        mesh[UV_KEY]=name;mesh[SOURCE_KEY]=render or name
        mesh['tw_paint_uv_version']=VERSION;mesh['tw_paint_shape']=fingerprint
        mesh['tw_paint_uv_hash']=uv_hash(mesh.uv_layers[name])
        report.update(object=obj.name,uv=name,scope='Paint UV generated from physical base-mesh dimensions',transferred_masks=len(images))
        mesh['tw_paint_uv_report']=json.dumps(report)
        for _,mat in slots:
            if mat and mat.use_nodes:
                for node in mat.node_tree.nodes:
                    if node.get('tw_material_part') in {'mask','detail_mask'} and node.image:node.image.pack()
        if mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
        try:
            obj.data=mesh
            for index,copy in replacements.items():
                obj.material_slots[index].link='OBJECT';obj.material_slots[index].material=copy
            obj.active_material_index=active_slot
            if mode!='OBJECT':bpy.ops.object.mode_set(mode=mode)
        except Exception:
            obj.data=original
            for slot,(link,mat) in zip(obj.material_slots,slots):slot.link=link;slot.material=mat
            obj.active_material_index=active_slot
            if mode!='OBJECT' and obj.mode=='OBJECT':bpy.ops.object.mode_set(mode=mode)
            raise
        committed=True
        # Retain the old datablocks for recovery as well as operator Undo.
        original.use_fake_user=True
        for _,mat in slots:
            if mat and mat.use_nodes:
                mat.use_fake_user=True
                for node in mat.node_tree.nodes:
                    if node.get('tw_material_part') in {'mask','detail_mask'} and node.image:
                        node.image.use_fake_user=True
        return name
    finally:
        if not committed:
            if mesh.users==0:bpy.data.meshes.remove(mesh)
            for mat in materials:
                if mat.users==0:bpy.data.materials.remove(mat)
            for group in reversed(groups):bpy.data.node_groups.remove(group,do_unlink=True)
            for image in images:
                if image.users==0:bpy.data.images.remove(image)


def ensure(context,obj,source_name):
    return prepare(context,obj)


def prepare_for_paint(context,obj):
    """Repair only a failed warped-face layout; keep other validation failures."""
    try:
        return prepare(context,obj)
    except WarpedFacesError:
        repair_faces(context,obj)
        return obj.data[UV_KEY]


def repair_faces(context,obj):
    """Triangulate a private mesh, then use the transactional paint UV transfer."""
    import bmesh
    if obj.library or obj.data.library:
        raise ValueError('Face repair requires a local editable mesh.')
    original=obj.data;mode=obj.mode
    slots=[(s.link,s.material) for s in obj.material_slots]
    stage=original.copy();committed=False
    try:
        bm=bmesh.new()
        try:
            bm.from_mesh(stage)
            bmesh.ops.triangulate(bm,faces=list(bm.faces),quad_method='FIXED',ngon_method='EAR_CLIP')
            bm.to_mesh(stage);stage.update()
        finally:bm.free()
        if mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
        obj.data=stage
        prepare(context,obj,force=True)
        original.use_fake_user=True
        obj.data['tw_face_repair_backup']=original.name
        committed=True
    finally:
        if not committed:
            obj.data=original
            for slot,(link,mat) in zip(obj.material_slots,slots):
                slot.link=link;slot.material=mat
        stage.use_fake_user=False
        if stage.users==0:bpy.data.meshes.remove(stage)
        if obj.mode!=mode:bpy.ops.object.mode_set(mode=mode)


class TW_OT_RepairFaces(bpy.types.Operator):
    bl_idname='tw.repair_paint_faces';bl_label='Auto-fix warped faces';bl_options={'REGISTER','UNDO'}
    bl_description='Triangulate a private mesh and rebuild paint UVs, transferring existing masks; retain the original mesh for recovery'
    @classmethod
    def poll(cls,context):
        return context.active_object is not None and context.active_object.type=='MESH' and context.active_object.mode in {'OBJECT','TEXTURE_PAINT'}
    def execute(self,context):
        from . import core,layers,material_paint
        try:
            obj=core.selected_mesh(context);parts=layers.active_parts(context)
            key=parts['mask']['tw_material_key'] if parts else None
            repair_faces(context,obj)
            if key:material_paint.activate_existing(context,key)
            self.report({'INFO'},'Faces repaired and paint UVs rebuilt. Original mesh retained; Ctrl+Z undoes.')
            return {'FINISHED'}
        except (ValueError,RuntimeError) as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}


class TW_OT_PreparePaint(bpy.types.Operator):
    bl_idname='tw.prepare_paint';bl_label='Repair paint UVs / all faces';bl_options={'REGISTER','UNDO'}
    bl_description='Rebuild low-distortion paint UVs using physical dimensions and transfer existing masks; original base UVs and paint datablocks are retained'
    def execute(self,context):
        from . import core,layers,material_paint
        try:
            obj=core.selected_mesh(context);parts=layers.active_parts(context)
            key=parts['mask']['tw_material_key'] if parts else None
            prepare(context,obj,force=True)
            if key:material_paint.activate_existing(context,key)
            self.report({'INFO'},'Paint UVs repaired; existing masks transferred. Base UVs retained.');return {'FINISHED'}
        except (ValueError,RuntimeError) as error:self.report({'ERROR'},str(error));return {'CANCELLED'}


def register():
    bpy.utils.register_class(TW_OT_PreparePaint)
    bpy.utils.register_class(TW_OT_RepairFaces)
def unregister():
    bpy.utils.unregister_class(TW_OT_RepairFaces)
    bpy.utils.unregister_class(TW_OT_PreparePaint)
