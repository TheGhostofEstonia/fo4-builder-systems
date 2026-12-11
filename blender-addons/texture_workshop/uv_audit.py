"""Read-only density and anisotropic distortion diagnostics for paint/export UVs."""
import json
import bpy
import numpy as np
from . import core, layers


def measure(obj,uv_name,width,height,unit_scale=1):
    if width<=0 or height<=0 or unit_scale<=0:raise ValueError('Resolution and unit scale must be positive.')
    if obj.mode=='EDIT':raise ValueError('Leave Edit Mode before inspecting stored UV coordinates.')
    mesh=obj.data;uv=mesh.uv_layers.get(uv_name)
    if uv is None:raise ValueError('Choose an existing UV map.')
    mesh.calc_loop_triangles()
    if not mesh.loop_triangles:raise ValueError('The mesh has no triangles.')
    # Bulk foreach_get reads; per-element Python access dominated dense meshes.
    def read(collection,attribute,width,dtype):
        values=np.empty(len(collection)*width,dtype);collection.foreach_get(attribute,values)
        return values.reshape(-1,width) if width>1 else values
    vertex=read(mesh.vertices,'co',3,np.float32).astype(float)
    transform=np.array(obj.matrix_world,dtype=float)
    vertex=(vertex@transform[:3,:3].T+transform[:3,3])*unit_scale
    tex=read(uv.data,'uv',2,np.float32).astype(float)
    if not np.isfinite(vertex).all() or not np.isfinite(tex).all():raise ValueError('Mesh or UV coordinates contain non-finite values.')
    tri=read(mesh.loop_triangles,'vertices',3,np.int32)
    loops=read(mesh.loop_triangles,'loops',3,np.int32)
    faces=read(mesh.loop_triangles,'polygon_index',1,np.int32)
    p=vertex[tri];t=tex[loops];e1=p[:,1]-p[:,0];e2=p[:,2]-p[:,0]
    world_area=np.linalg.norm(np.cross(e1,e2),axis=1)*.5
    delta=t[:,1:]-t[:,:1]
    signed=delta[:,0,0]*delta[:,1,1]-delta[:,0,1]*delta[:,1,0]
    pixel_area=np.abs(signed)*.5*width*height
    valid=(world_area>1e-14)&(pixel_area>1e-10)
    if not valid.any():raise ValueError('Every triangle has zero world area or collapsed UVs.')
    density=np.sqrt(pixel_area[valid]/world_area[valid])
    # Build an orthonormal surface basis, then measure pixel-space singular values.
    a=np.linalg.norm(e1[valid],axis=1);b=np.sum(e1[valid]*e2[valid],axis=1)/a
    c=world_area[valid]*2/a
    world=np.zeros((len(a),2,2));world[:,0,0]=a;world[:,0,1]=b;world[:,1,1]=c
    pixels=delta[valid].transpose(0,2,1)*np.array([width,height])[None,:,None]
    singular=np.linalg.svd(pixels@np.linalg.inv(world),compute_uv=False)
    distortion=singular[:,0]/np.maximum(singular[:,1],1e-15)
    bad=np.unique(faces[~valid]).tolist()
    outside=np.unique(faces[np.any((t<-.000001)|(t>1.000001),axis=(1,2))]).tolist()
    stretched=np.unique(faces[valid][distortion>2]).tolist()
    return {'object':obj.name,'uv':uv_name,'resolution':[int(width),int(height)],
            'scope':'Base mesh; world transform included; modifiers not evaluated',
            'triangles':len(tri),'density_area_weighted':float(np.sqrt(pixel_area[valid].sum()/world_area[valid].sum())),
            'density_min':float(density.min()),'density_median':float(np.median(density)),
            'density_max':float(density.max()),'distortion_max':float(distortion.max()),
            'degenerate_faces':bad,'outside_0_1_faces':outside,'distortion_over_2_faces':stretched,
            'mirrored_triangles':int((signed<0).sum()),
            'overlap_checked':False}


class TW_OT_UVAudit(bpy.types.Operator):
    bl_idname='tw.uv_audit';bl_label='Inspect UV density and distortion'
    bl_description='Report base-mesh UV density, collapsed/out-of-bounds UVs and anisotropic stretching without modifying the mesh'
    def execute(self,context):
        try:
            obj=core.selected_mesh(context);p=layers.active_parts(context)
            if p:
                uv=p['uv'].uv_map;w,h=core.image_size(p['mask'].image)
            else:
                if not obj.data.uv_layers.active:raise ValueError('Unwrap the mesh first.')
                uv=obj.data.uv_layers.active.name
                w=h=int(context.scene.tw_fo4.resolution)
            unit=context.scene.unit_settings
            scale=unit.scale_length if unit.system!='NONE' else 1
            result=measure(obj,uv,w,h,scale);result['density_unit']='pixels / metre' if unit.system!='NONE' else 'pixels / Blender unit'
            report=bpy.data.texts.get('TW UV audit') or bpy.data.texts.new('TW UV audit')
            report.clear();report.write(json.dumps(result,indent=2))
            self.report({'INFO'},f"{uv}: {result['density_area_weighted']:.1f} {result['density_unit']}; report in Texture Lab")
            return {'FINISHED'}
        except (ValueError,RuntimeError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}


class TW_PT_UVAudit(bpy.types.Panel):
    bl_label='UV quality report';bl_parent_id='TW_PT_main'
    bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Texture Lab';bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        col=self.layout;col.operator('tw.uv_audit')
        col.label(text='Paint coverage UV, otherwise active UV.')
        text=bpy.data.texts.get('TW UV audit')
        if not text:return
        try:r=json.loads(text.as_string())
        except (ValueError,TypeError):return
        if r.get('object')!=(context.active_object.name if context.active_object else None):return
        col.label(text='Last report: '+r['uv'])
        col.label(text=f"Density: {r['density_area_weighted']:.1f} {r['density_unit']}")
        col.label(text=f"Range: {r['density_min']:.1f} - {r['density_max']:.1f}")
        col.label(text=f"Maximum directional stretch: {r['distortion_max']:.2f}x")
        for name,label in [('degenerate_faces','Collapsed'),('outside_0_1_faces','Outside 0-1'),('distortion_over_2_faces','Stretch over 2x')]:
            col.label(text=f'{label}: {len(r[name])} faces',icon='ERROR' if r[name] else 'CHECKMARK')
        col.label(text='Base mesh only. Overlap is not checked.')
        col.label(text='Refresh after edits. Full data: TW UV audit.')


CLASSES=(TW_OT_UVAudit,TW_PT_UVAudit)
def register():
    for cls in CLASSES:bpy.utils.register_class(cls)
def unregister():
    for cls in reversed(CLASSES):bpy.utils.unregister_class(cls)
