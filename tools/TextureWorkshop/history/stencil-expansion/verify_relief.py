"""Rendered proof for neutral upgrade and signed painted surface relief."""
import bpy,sys,json
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from mathutils import Vector

root=Path(__file__).parent
sys.path.insert(0,str(Path(bpy.utils.user_resource('SCRIPTS'))/'addons'))
from texture_workshop import ui,core,material_paint,blending,atlas_ui
# Stencil image installation is independent of this material shader check.
ui.register(); blending.register(); atlas_ui.register()
bpy.ops.wm.open_mainfile(filepath=str(root.parent/'workflow-improvements'/'verified-workflow.blend'))
scene=bpy.context.scene
scene.render.engine='CYCLES'; scene.cycles.device='CPU'; scene.cycles.samples=32
scene.cycles.use_denoising=False
scene.render.resolution_x=160; scene.render.resolution_y=160; scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG'
report={'signed_relief':{},'version':'2.3.0'}

def render(name):
    scene.render.filepath=str(root/('relief-'+name+'.png'))
    bpy.ops.render.render(write_still=True)
    image=bpy.data.images.load(scene.render.filepath,check_existing=False)
    values=core.pixels(image).copy(); bpy.data.images.remove(image)
    return values[:,:,:3]

s=scene.tw_settings; s.index=0; item=ui.current(bpy.context)
parts=material_paint.nodes_for(bpy.context.object.active_material,material_paint.key(item,s.category))
assert 'Paint relief' not in parts['surface'].inputs, 'Upgrade fixture must predate relief'
saved_mask=core.pixels(parts['mask'].image).copy()
saved_controls={socket.name:socket.default_value for socket in parts['surface'].inputs if socket.type not in {'VECTOR'} and not socket.is_linked}
old=render('old-22-baseline')
material,mask=material_paint.prepare(bpy.context,item,s.category,64)
parts=material_paint.nodes_for(material,material_paint.key(item,s.category))
surface=parts['surface']
assert surface.inputs['Paint relief'].default_value==0
assert np.array_equal(core.pixels(mask.image),saved_mask)
assert all(surface.inputs[name].default_value==value for name,value in saved_controls.items())
upgraded=render('upgraded-neutral')
neutral_difference=float(np.max(abs(old-upgraded)))
assert neutral_difference<=1/255+1e-6,neutral_difference
report['22_upgrade']={'mask_preserved':True,'controls_preserved':True,'maximum_render_difference':neutral_difference}

# A controlled real lit plane separates normal response from colour/coverage.
if bpy.context.mode!='OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
scene.world.use_nodes=True
scene.world.node_tree.nodes.get('Background').inputs['Color'].default_value=(.2,.2,.2,1)
scene.world.node_tree.nodes.get('Background').inputs['Strength'].default_value=.1
bpy.ops.mesh.primitive_plane_add(size=3)
ob=bpy.context.object
base=bpy.data.materials.new('Relief base'); base.use_nodes=True
base.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.25,.25,.25,1)
base.node_tree.nodes.get('Principled BSDF').inputs['Roughness'].default_value=.65
ob.data.materials.append(base)
camera_data=bpy.data.cameras.new('Relief camera'); camera=bpy.data.objects.new('Relief camera',camera_data)
scene.collection.objects.link(camera); camera.location=(0,0,5)
camera.rotation_euler=(Vector((0,0,0))-camera.location).to_track_quat('-Z','Y').to_euler()
camera_data.type='ORTHO'; camera_data.ortho_scale=3.5; scene.camera=camera
lamp_data=bpy.data.lights.new('Relief directional area','AREA'); lamp=bpy.data.objects.new('Relief directional area',lamp_data)
scene.collection.objects.link(lamp); lamp.location=(-3,-2,3)
lamp.rotation_euler=(-lamp.location).to_track_quat('-Z','Y').to_euler(); lamp_data.energy=400; lamp_data.size=1

def fixture(name,values):
    image=bpy.data.images.new(name,width=64,height=64,alpha=True)
    if len(values)==4:
        data=np.empty((64,64,4),np.float32); data[:]=values
    else: data=values
    image.pixels.foreach_set(data.ravel()); image.filepath_raw=str(root/('relief-'+name+'.png'))
    image.file_format='PNG'; image.save(); path=image.filepath_raw; bpy.data.images.remove(image)
    return path

height=np.ones((64,64,4),np.float32)
y,x=np.mgrid[0:64,0:64]/63
height[:,:,:3]=(.5+.25*np.sin(x*8*np.pi)*np.cos(y*6*np.pi))[:,:,None]
paths={'color':fixture('source-colour',(.5,.5,.5,1)),
       'roughness':fixture('source-roughness',(.65,.65,.65,1)),
       'normal':fixture('source-normal',(.7,.5,.96,1)),
       'height':fixture('source-height',height)}
item=SimpleNamespace(name='Signed relief proof',source_folder='Verification',**{r:paths.get(r,'') for r in core.ROLES})
material,mask=material_paint.prepare(bpy.context,item,'CUSTOM',128)
parts=material_paint.nodes_for(material,material_paint.key(item,'CUSTOM')); surface=parts['surface']
surface.inputs['Height distance'].default_value=.025

def mask_values(value):
    values=np.ones((128,128,4),np.float32)
    values[:,:,:3]=value[:,:,None] if hasattr(value,'shape') else value
    mask.image.pixels.foreach_set(values.ravel()); mask.image.update()

mask_values(0); zero=render('unpainted-zero')
surface.inputs['Paint relief'].default_value=.05
assert np.max(abs(render('unpainted-relief')-zero))<=1/255+1e-6
report['unpainted_mask_remains_neutral']=True

yy,xx=np.mgrid[-1:1:128j,-1:1:128j]
# Two separated organic creases leave visible shoulders under directional light.
stamp=np.exp(-((yy-.24*np.sin(xx*3))/.1)**2)*(1-np.clip((abs(xx)-.65)/.2,0,1))
stamp=np.maximum(stamp,.8*np.exp(-(((xx+.28)/.16)**2+((yy-.35)/.25)**2)))
mask_values(stamp.astype(np.float32))
surface.inputs['Paint relief'].default_value=0; neutral=render('painted-neutral')
surface.inputs['Paint relief'].default_value=.035; positive=render('raised')
surface.inputs['Paint relief'].default_value=-.035; negative=render('recessed')
plus=positive-neutral; minus=negative-neutral
plus_difference=float(np.mean(abs(plus))); minus_difference=float(np.mean(abs(minus)))
assert plus_difference>.0003 and minus_difference>.0003,(plus_difference,minus_difference)
relevant=(np.max(abs(plus),axis=2)+np.max(abs(minus),axis=2))>.008
correlation=float(np.corrcoef(plus.mean(axis=2)[relevant],minus.mean(axis=2)[relevant])[0,1])
assert correlation<-.25,correlation
report['signed_relief']={'raised_mean_render_change':plus_difference,'recessed_mean_render_change':minus_difference,
                        'opposite_shading_correlation':correlation}

# Existing source detail must still affect the result when painted relief is on.
surface.inputs['Paint relief'].default_value=.035
for name in ('Normal strength','Height strength'):
    old_value=surface.inputs[name].default_value; surface.inputs[name].default_value=0
    difference=float(np.mean(abs(render('without-'+name.lower().replace(' ','-'))-positive)))
    assert difference>.0003,(name,difference)
    report[name+'_still_effective']=difference
    surface.inputs[name].default_value=old_value

saved=core.pixels(mask.image).copy()
material_paint.prepare(bpy.context,item,'CUSTOM',128,update_only=True)
assert abs(surface.inputs['Paint relief'].default_value-.035)<1e-6
assert np.array_equal(core.pixels(mask.image),saved)
updated=render('updated-retains-depth')
assert np.max(abs(updated-positive))<=1/255+1e-6
report['update_preserves_depth_pixels_and_appearance']=True
core.pack_workshop_images()
bpy.ops.wm.save_as_mainfile(filepath=str(root/'verified-signed-relief.blend'))
mask_name=mask.image.name
bpy.ops.wm.open_mainfile(filepath=str(root/'verified-signed-relief.blend'))
scene=bpy.context.scene
assert np.array_equal(core.pixels(bpy.data.images[mask_name]),saved)
reopened=render('reopened')
assert np.max(abs(reopened-positive))<=1/255+1e-6
report['save_reopen_preserves_pixels_and_relief']=True
(root/'relief-verification.json').write_text(json.dumps(report,indent=2))
print('RELIEF VERIFIED',json.dumps(report))
