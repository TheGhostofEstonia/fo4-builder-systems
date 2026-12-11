from pathlib import Path
from types import SimpleNamespace
import bpy,sys,json,numpy as np
from mathutils import Matrix
root=Path(__file__).parent
sys.path.insert(0,str(Path(bpy.utils.user_resource('SCRIPTS'))/'addons'))
import texture_workshop
texture_workshop.register()
from texture_workshop import core,material_paint,paint_uv,uv_audit,surface_detail,layers
ctx=bpy.context;obj=ctx.object
obj.scale=(10,10,.1);ctx.view_layer.update()
original_uv=obj.data.uv_layers.active.name
mat=core.owned_material(obj)
image=bpy.data.images.new('Fixture color',width=8,height=8);image.generated_color=(.3,.2,.1,1);image.pack()
mat,mask=material_paint.add_layer(obj,mat,{'color':image},original_uv,'fixture','Fixture',1024)
v,u=np.mgrid[:1024,:1024];values=.1+.5*(u+.5)/1024+.3*(v+.5)/1024
rgba=np.ones((1024,1024,4),np.float32);rgba[:,:,:3]=values[:,:,None]
mask.image.pixels.foreach_set(rgba.ravel());mask.image.update();mask.image.pack()
old_pixels=core.pixels(mask.image).copy();old_mesh=obj.data;old_mat=obj.active_material
old_uv=np.array([tuple(d.uv) for d in old_mesh.uv_layers[original_uv].data])
old_co=np.array([tuple(v.co) for v in old_mesh.vertices]);old_matrix=obj.matrix_world.copy()
other=bpy.data.objects.new('Shared original',old_mesh);ctx.collection.objects.link(other)
before=uv_audit.measure(obj,original_uv,1024,1024)
name=paint_uv.prepare(ctx,obj)
after=uv_audit.measure(obj,name,1024,1024)
assert after['distortion_max']<1.001 and not after['degenerate_faces'],after
assert np.array_equal(old_co,np.array([tuple(v.co) for v in obj.data.vertices]))
assert obj.matrix_world==old_matrix
assert np.array_equal(old_uv,np.array([tuple(d.uv) for d in obj.data.uv_layers[original_uv].data]))
assert other.data==old_mesh and other.active_material==old_mat
assert np.array_equal(core.pixels(mask.image),old_pixels)
parts=material_paint.nodes_for(obj.active_material,'fixture');new=core.pixels(parts['mask'].image)
obj.data.calc_loop_triangles();errors=[]
for triangle in obj.data.loop_triangles:
    loops=list(triangle.loops)
    source=old_uv[loops].mean(axis=0)
    target=np.array([tuple(obj.data.uv_layers[name].data[i].uv) for i in loops]).mean(axis=0)
    x,y=np.clip((target*1024).astype(int),0,1023)
    errors.append(abs(float(new[y,x,0])-(.1+.5*source[0]+.3*source[1])))
assert max(errors)<.025,errors
count=len(obj.data.uv_layers);pointer=obj.data.as_pointer();mask_pointer=parts['mask'].image.as_pointer()
assert paint_uv.prepare(ctx,obj)==name and obj.data.as_pointer()==pointer
obj.rotation_euler.z=.4;obj.scale*=2;ctx.view_layer.update()
assert paint_uv.prepare(ctx,obj)==name and obj.data.as_pointer()==pointer
assert parts['mask'].image.as_pointer()==mask_pointer
# A second base material must remain itself while receiving an independently editable mask.
second=bpy.data.materials.new('Second base');second.use_nodes=True
second.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(0,0,1,1)
obj.data.materials.append(second)
for face in obj.data.polygons:face.material_index=face.index%2;face.select=False;face.hide=True
obj.data.use_paint_mask=True
paint=ctx.scene.tool_settings.image_paint;paint.use_normal_falloff=True;paint.use_backface_culling=True
material_paint.activate_existing(ctx,'fixture')
assert not paint.use_normal_falloff and not paint.use_backface_culling and paint.use_occlude
assert not obj.data.use_paint_mask and not any(f.hide for f in obj.data.polygons)
assert not paint.brush.use_frontface and not paint.brush.use_frontface_falloff
assert paint.mode=='MATERIAL'
masks=[]
for slot in obj.material_slots:
    p=material_paint.nodes_for(slot.material,'fixture');masks.append(p['mask'].image)
    assert slot.material.node_tree.nodes.active==p['mask']
    assert slot.material.texture_paint_images[slot.material.paint_active_slot]==p['mask'].image
assert masks[0]!=masks[1]
assert obj.material_slots[1].material.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value[:]==(0,0,1,1)
assert material_paint.active_brush(ctx)==paint.brush
ctx.scene.tw_settings.paint_through=True;assert not paint.use_occlude
ctx.scene.tw_settings.paint_through=False;assert paint.use_occlude
# Detail paint remains independently routed across both slots.
assert bpy.ops.tw.detail_paint()=={'FINISHED'}
for slot in obj.material_slots:
    p=material_paint.nodes_for(slot.material,'fixture')
    assert slot.material.texture_paint_images[slot.material.paint_active_slot]==p['detail_mask'].image
assert bpy.ops.tw.layer_paint(layer_key='fixture',erase=True)=={'FINISHED'}
assert material_paint.active_brush(ctx).color[:]==(0,0,0)
# Failure during transfer must leave the complete live target unchanged.
old_data=obj.data;old_slots=[s.material for s in obj.material_slots]
old_images=[n.image for m in old_slots for n in m.node_tree.nodes if n.type=='TEX_IMAGE']
transfer=paint_uv.transfer
def fail(*a,**kw):raise RuntimeError('Injected transfer failure')
paint_uv.transfer=fail
try:
    try:paint_uv.prepare(ctx,obj,force=True);raise AssertionError('Expected failure')
    except RuntimeError as e:assert str(e)=='Injected transfer failure'
finally:paint_uv.transfer=transfer
assert obj.data==old_data and [s.material for s in obj.material_slots]==old_slots
assert all(im.name in bpy.data.images for im in old_images)
assert ctx.mode=='PAINT_TEXTURE'
# Recheck nonuniform scaling with existing detail masks; reuse the owned UV slot.
obj.scale.x*=1.5;ctx.view_layer.update()
paint_uv.prepare(ctx,obj)
assert len(obj.data.uv_layers)==count
assert uv_audit.measure(obj,obj.data.get(paint_uv.UV_KEY),1024,1024)['distortion_max']<1.001
for slot in obj.material_slots:
    p=material_paint.nodes_for(slot.material,'fixture')
    assert 'detail_mask' in p and p['detail_mask'].image.packed_file
bpy.ops.object.mode_set(mode='OBJECT')
texture_workshop.unregister();texture_workshop.register()
report={'version':texture_workshop.bl_info['version'],'before_stretch':before['distortion_max'],
 'after_stretch':after['distortion_max'],'mask_transfer_max_error':max(errors),
 'original_geometry_uv_pixels_and_shared_object_preserved':True,'cached_no_op_and_rigid_transform':True,
 'two_material_slots_route_independent_masks':True,'detail_masks_and_eraser':True,
 'angle_selection_hidden_face_restrictions_cleared':True,'paint_through_toggle':True,'failure_rollback':True,
 'registration_cycle':True}
(root/'verification.json').write_text(json.dumps(report,indent=2))
bpy.ops.wm.save_as_mainfile(filepath=str(root/'verified.blend'))
print('PAINT UV WORKFLOW VERIFIED',json.dumps(report))
