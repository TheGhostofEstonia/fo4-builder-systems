import bpy, json
from pathlib import Path
from texture_workshop import core,material_paint,ui
root=Path(__file__).parent
ob=bpy.context.active_object
assert ob and ob.type=='MESH'
s=bpy.context.scene.tw_settings
s.category='CUSTOM'; s.items.clear(); s.index=0
item=s.items.add(); item.name='Concrete - workflow check'; item.source_folder='Workflow verification'
folder=Path(r'E:\000EXTRACT\SM_Concrete_07\Materials\Concrete_07\MT00183-Rough_Concrete')
for role,suffix in [('color','basecolor'),('roughness','roughness'),('normal','normal'),('height','height')]:
    setattr(item,role,str(folder/('T_MT00183_'+suffix+'.dds')))
core.load_maps(item)
base=ob.active_material
base.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.025,.055,.09,1)
mat,mask=material_paint.prepare(bpy.context,item,s.category,1024)
area=bpy.context.area; area.type='VIEW_3D'
area.spaces.active.region_3d.view_distance=6
area.spaces.active.region_3d.view_location=(0,0,0)
area.spaces.active.show_region_ui=True
with bpy.context.temp_override(area=area,region=next(r for r in area.regions if r.type=='WINDOW')):
    brush=material_paint.activate(bpy.context,mat,mask)
    brush=material_paint.set_brush_mask(bpy.context,str(root/'grunge.png'))
    brush.size=90; brush.strength=.65
    brush.curve_distance_falloff_preset='SMOOTH'
    brush.use_pressure_strength=False
    brush.mask_overlay_alpha=0
parts=material_paint.nodes_for(mat,material_paint.key(item,s.category))
parts['surface'].inputs['Edge breakup'].default_value=.7
core.pack_workshop_images()
bpy.ops.wm.save_as_mainfile(filepath=str(root/'Texture Workshop 2.2 Demo.blend'))
(root/'demo-setup.json').write_text(json.dumps({'object':ob.name,'mask':mask.image.name,'maps':[n.image.get('tw_source') for n in parts['surface'].node_tree.nodes if n.type=='TEX_IMAGE'],'paint_before':float(core.pixels(mask.image)[:,:,:3].max())},indent=2))
print('TEXTURE WORKSHOP 2.2 DEMO READY')
