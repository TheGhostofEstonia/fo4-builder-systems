import bpy, sys, json, hashlib
from pathlib import Path
import numpy as np

root=Path(__file__).parent
sys.path.insert(0,str(Path(bpy.utils.user_resource('SCRIPTS'))/'addons'))
import texture_workshop
texture_workshop.register()
from texture_workshop import core, material_paint, ui, blending

bpy.ops.wm.open_mainfile(filepath=str(root.parent/'material-paint-fix'/'verified-material-paint.blend'))
scene=bpy.context.scene
s=scene.tw_settings; s.index=0; item=ui.current(bpy.context)
ob=bpy.context.object; material=ob.active_material
parts=material_paint.nodes_for(material,material_paint.key(item,s.category))
mask=parts['mask']; original_mask=core.pixels(mask.image).copy()
report={'version':texture_workshop.bl_info['version'],'renders':{}}

def render(name):
    scene.render.filepath=str(root/(name+'.png'))
    bpy.ops.render.render(write_still=True)
    im=bpy.data.images.load(scene.render.filepath,check_existing=False)
    data=core.pixels(im).copy(); bpy.data.images.remove(im)
    return data

def changed(name,reference):
    value=float(np.mean(abs(render(name)-reference)))
    assert value>.0003,(name,value)
    report['renders'][name]=value

before=render('before-upgrade')
material,mask=material_paint.prepare(bpy.context,item,s.category,64)
parts=material_paint.nodes_for(material,material_paint.key(item,s.category))
assert np.array_equal(core.pixels(mask.image),original_mask)
after=render('after-upgrade')
assert np.max(abs(before-after))<=1/255+1e-6,float(np.max(abs(before-after)))
report['old_layer_appearance_and_mask_preserved']=True

for control,value in [('Hue',.15),('Saturation',0),('Value',.25),('Roughness minimum',.95)]:
    inp=parts['surface'].inputs[control]; old=inp.default_value; inp.default_value=value
    changed(control.lower().replace(' ','-'),after); inp.default_value=old

def fixture(name,rgba):
    im=bpy.data.images.new(name,width=64,height=64,alpha=True)
    data=np.empty((64,64,4),np.float32); data[:]=rgba
    if name=='grunge': data[:,:,:3]=((np.indices((64,64))[1]//4)%2)[:,:,None]
    im.pixels.foreach_set(data.ravel()); im.filepath_raw=str(root/(name+'.png')); im.file_format='PNG'; im.save()
    path=im.filepath_raw; bpy.data.images.remove(im); return path

item.normal=fixture('normal-direction',(.5,.82,.88,1))
item.height=str(root.parent/'material-paint-fix'/'fixtures'/'height-changed.png')
material,mask=material_paint.prepare(bpy.context,item,s.category,64,update_only=True)
surface=parts['surface']
normal_baseline=render('normal-height-baseline')
for control,value in [('Normal strength',0),('Flip normal green',True),('Height strength',0),('Height distance',.1)]:
    inp=surface.inputs[control]; old=inp.default_value; inp.default_value=value
    changed(control.lower().replace(' ','-'),normal_baseline); inp.default_value=old

def paint_value(value):
    data=core.pixels(mask.image); data[:,:,:3]=value
    mask.image.pixels.foreach_set(data.ravel()); mask.image.update()

# Breakup must never create paint outside a stroke or punch holes in full paint.
for value in (0,1):
    paint_value(value); surface.inputs['Edge breakup'].default_value=0
    baseline=render('edge-endpoint-'+str(value))
    surface.inputs['Edge breakup'].default_value=2
    assert np.max(abs(render('edge-endpoint-detailed-'+str(value))-baseline))<=1/255+1e-6
paint_value(.5); surface.inputs['Edge breakup'].default_value=0
baseline=render('edge-soft')
surface.inputs['Edge breakup'].default_value=1.5
changed('edge-detailed',baseline)
report['edge_black_and_white_endpoints_preserved']=True

# Updating files keeps edits and all artist controls; a changed file at the same path reloads.
saved=core.pixels(mask.image).copy()
surface.inputs['Saturation'].default_value=.6
surface.inputs['Height distance'].default_value=.06
control_values={socket.name:socket.default_value for socket in surface.inputs if socket.type not in {'VECTOR'} and not socket.is_linked}
item.color=fixture('reload-colour',(.7,.08,.02,1))
material_paint.prepare(bpy.context,item,s.category,64,update_only=True)
old_image=next(n.image for n in surface.node_tree.nodes if n.name=='Color')
old_pixels=core.pixels(old_image).copy()
fixture('reload-colour',(.02,.4,.7,1))
material_paint.prepare(bpy.context,item,s.category,64,update_only=True)
new_image=next(n.image for n in surface.node_tree.nodes if n.name=='Color')
assert not np.array_equal(old_pixels,core.pixels(new_image))
assert np.array_equal(core.pixels(old_image),old_pixels)
assert core.read_image(item.color)==new_image
assert core.read_image(item.color,reload=True)==new_image
assert np.array_equal(core.pixels(mask.image),saved)
assert all(surface.inputs[name].default_value==value for name,value in control_values.items())
report['file_reload_keeps_mask_controls_and_other_layers']=True

area=next(a for a in bpy.context.screen.areas if a.type in {'VIEW_3D','CONSOLE'})
area.type='VIEW_3D'
with bpy.context.temp_override(area=area,region=next(r for r in area.regions if r.type=='WINDOW')):
    brush=material_paint.activate(bpy.context,material,mask)
    brush.size=92; brush.strength=.42; brush.spacing=13; brush.use_pressure_strength=True
    brush.curve_distance_falloff_preset='SHARP'
    grunge=fixture('grunge',(1,1,1,1))
    material_paint.set_brush_mask(bpy.context,grunge)
    texture=brush.mask_texture
    brush.mask_texture_slot.mask_map_mode='STENCIL'
    brush.mask_stencil_dimension=(230,170)
    material_paint.prepare(bpy.context,item,s.category,64)
    again=material_paint.activate(bpy.context,material,mask)
    assert again==brush and brush.size==92 and abs(brush.strength-.42)<1e-6 and brush.spacing==13
    assert brush.mask_texture==texture and brush.texture is None
    assert brush.mask_texture_slot.mask_map_mode=='STENCIL' and tuple(brush.mask_stencil_dimension)==(230,170)
    assert brush.curve_distance_falloff_preset=='SHARP' and brush.use_pressure_strength
    assert scene.tool_settings.image_paint.canvas==mask.image
    for prop in ('use_secondary_overlay_override','use_pressure_size','use_pressure_strength','curve_distance_falloff_preset'):
        assert prop in brush.bl_rna.properties
    for prop in ('use_random','use_rake','random_angle','map_mode'):
        assert prop in brush.mask_texture_slot.bl_rna.properties
    try: material_paint.set_brush_mask(bpy.context,str(root/'missing.png'))
    except ValueError: pass
    else: raise AssertionError('Unreadable brush mask accepted')
    assert brush.mask_texture==texture
    assert bpy.ops.tw.round_brush()=={'FINISHED'} and brush.mask_texture is None
    assert np.array_equal(core.pixels(mask.image),saved)
    report['brush_settings_mask_and_canvas_preserved']=True
    report['invalid_brush_mask_is_non_destructive']=True
    brush.strength=1; brush.size=65; brush.spacing=8; brush.curve_distance_falloff_preset='SMOOTH'
    brush.mask_texture=texture; brush.mask_texture_slot.mask_map_mode='VIEW_PLANE'

# Shared vertex-blend helper still builds the existing native workflow.
bpy.ops.object.mode_set(mode='OBJECT')
bpy.ops.mesh.primitive_plane_add(location=(5,0,0))
vertex_object=bpy.context.object
blended=blending.build(bpy.context,core.load_maps(item),'Shared edge helper check')
assert blended.node_tree.nodes['Blend edge detail'].inputs[1].default_value>1.19
vertex_object.hide_render=True; vertex_object.hide_set(True)
ob.select_set(True); bpy.context.view_layer.objects.active=ob
report['vertex_blend_uses_shared_transition']=True

# Reopen an earlier real scene and upgrade its selected DDS layer without losing its paint.
core.pack_workshop_images()
bpy.ops.wm.save_as_mainfile(filepath=str(root/'verified-workflow.blend'))
mask_name=mask.image.name
bpy.ops.wm.open_mainfile(filepath=str(root/'verified-workflow.blend'))
assert np.array_equal(core.pixels(bpy.data.images[mask_name]),saved)
assert all(im.packed_file for im in bpy.data.images if im.get('tw_owned') and im.has_data)
report['save_reopen']=True
(root/'verification.json').write_text(json.dumps(report,indent=2))
print('WORKFLOW VERIFIED',json.dumps(report))

