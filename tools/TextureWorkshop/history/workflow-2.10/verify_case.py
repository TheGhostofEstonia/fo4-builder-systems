from pathlib import Path
import bpy,sys,numpy as np,json,hashlib
root=Path(__file__).parent
sys.path.insert(0,str(Path(bpy.utils.user_resource('SCRIPTS'))/'addons'))
import texture_workshop
texture_workshop.register()
from texture_workshop import core,material_paint,paint_uv,uv_audit,bake
bpy.ops.wm.open_mainfile(filepath=str(root.parent/'workflow-2.9.1'/'user-case.blend'))
ctx=bpy.context
if ctx.object and ctx.object.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
for o in ctx.selected_objects:o.select_set(False)
obj=bpy.data.objects['001'];obj.hide_set(False);obj.select_set(True);ctx.view_layer.objects.active=obj
original=obj.data;co=[tuple(v.co) for v in original.vertices];matrix=obj.matrix_world.copy()
uvs={u.name:[tuple(d.uv) for d in u.data] for u in original.uv_layers}
mat=obj.active_material
if mat is None:
    mat=core.owned_material(obj)
    color=bpy.data.images.new('Case texture',width=8,height=8);color.generated_color=(.3,.2,.1,1);color.pack()
    mat,mask=material_paint.add_layer(obj,mat,{'color':color},original.uv_layers.active.name,'case','Case',4096)
    y,x=np.mgrid[:4096,:4096];pixels=np.ones((4096,4096,4),np.float32)
    pixels[:,:,:3]=(((x//128+y//128)%2)*.8)[:,:,None]
    mask.image.pixels.foreach_set(pixels.ravel());mask.image.update();mask.image.pack()
    del pixels,x,y
keys=[n['tw_material_key'] for n in mat.node_tree.nodes if n.get('tw_material_part')=='mask']
hashes={}
for key in keys:
    image=material_paint.nodes_for(mat,key)['mask'].image
    hashes[image.name]=hashlib.sha256(core.pixels(image).tobytes()).hexdigest()
old=uv_audit.measure(obj,original.uv_layers.active.name,4096,4096)
uv=paint_uv.prepare(ctx,obj)
new=uv_audit.measure(obj,uv,4096,4096)
assert new['distortion_max']<1.01 and not new['degenerate_faces']
assert co==[tuple(v.co) for v in obj.data.vertices] and matrix==obj.matrix_world
assert all(coords==[tuple(d.uv) for d in obj.data.uv_layers[name].data] for name,coords in uvs.items())
assert all(hashlib.sha256(core.pixels(bpy.data.images[name]).tobytes()).hexdigest()==h for name,h in hashes.items())
for key in keys:
    p=material_paint.nodes_for(obj.active_material,key)
    assert p['uv'].uv_map==uv and p['surface']['tw_source_uv']==uv
    assert p['mask'].image.size[:]==(4096,4096)
# The same unwrap owner is used by the Fallout export path, without modifying source.
with bake.isolated(ctx,obj,new_uv=True,evaluated=False,projection_target=True) as (_,clone,materials,game_uv):
    export=uv_audit.measure(clone,game_uv,1024,1024)
    assert export['distortion_max']<1.01
assert co==[tuple(v.co) for v in obj.data.vertices]
report={'user_mesh':obj.name,'before_stretch':old['distortion_max'],'after_stretch':new['distortion_max'],
 'export_stretch':export['distortion_max'],'masks_transferred':len(keys),'original_geometry_uvs_pixels_preserved':True}
(root/'case-verification.json').write_text(json.dumps(report,indent=2))
bpy.ops.wm.save_as_mainfile(filepath=str(root/'verified-user-case.blend'))
print('USER CASE VERIFIED',report)
