"""Exercise actual object duplication, mask editing and stale-canvas rejection."""
import sys,json
from pathlib import Path
from types import SimpleNamespace
import bpy
import numpy as np

root=Path(__file__).parent
sys.path.insert(0,str(Path(bpy.utils.user_resource('SCRIPTS'))/'addons'))
import texture_workshop
texture_workshop.register()
from texture_workshop import core,material_paint

fixture=root/'ownership-fixture.png'
image=bpy.data.images.new('Ownership fixture',width=16,height=16,alpha=True)
values=np.ones((16,16,4),np.float32); values[:,:,:3]=.6
image.pixels.foreach_set(values.ravel()); image.filepath_raw=str(fixture); image.file_format='PNG'; image.save()
bpy.data.images.remove(image)
item=SimpleNamespace(name='Ownership verification',source_folder='Verification',**{r:str(fixture) if r=='color' else '' for r in core.ROLES})
layer_key=material_paint.key(item,'CUSTOM')
ob=bpy.context.object
material,mask=material_paint.prepare(bpy.context,item,'CUSTOM',32)
paint=np.ones((32,32,4),np.float32); paint[:,:,:3]=.8
mask.image.pixels.foreach_set(paint.ravel()); mask.image.update()
original_pixels=core.pixels(mask.image).copy()
original_image=mask.image
area=next(a for a in bpy.context.screen.areas if a.type=='VIEW_3D')
region=next(r for r in area.regions if r.type=='WINDOW')
with bpy.context.temp_override(area=area,region=region):
    material_paint.activate(bpy.context,material,mask)
    assert material_paint.active_brush(bpy.context)
    bpy.ops.object.mode_set(mode='OBJECT')
    clone=ob.copy(); clone.data=ob.data.copy(); clone.name='Duplicated paint target'
    bpy.context.collection.objects.link(clone)
    ob.select_set(False); clone.select_set(True); bpy.context.view_layer.objects.active=clone
    bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
    assert clone.active_material==material
    try: material_paint.active_brush(bpy.context)
    except ValueError as error: assert 'Paint or Erase' in str(error)
    else: raise AssertionError('Shared target accepted without explicit activation')
    # This path must work without consulting the texture source file.
    item.color=str(root/'unavailable-source.png')
    brush=material_paint.activate_existing(bpy.context,layer_key,erase=True)
    clone_material=clone.active_material
    clone_mask=material_paint.nodes_for(clone_material,layer_key)['mask']
    assert clone_material!=material and clone_mask.image!=original_image
    assert np.array_equal(core.pixels(clone_mask.image),original_pixels)
    assert brush.color[:]==(0,0,0)
    erased=core.pixels(clone_mask.image); erased[:,:,:3]=0
    clone_mask.image.pixels.foreach_set(erased.ravel()); clone_mask.image.update()
    assert np.array_equal(core.pixels(original_image),original_pixels)
    assert material_paint.active_brush(bpy.context)==brush
    before=len(bpy.data.textures)
    for _ in range(12): material_paint.set_brush_mask(bpy.context,str(fixture))
    assert len(bpy.data.textures)==before+1
    assert brush.mask_texture.get('tw_brush_mask') and brush.mask_texture.image.get('tw_data')
    assert brush.texture is None
    # Same canvas/brush but a different active object/material must be rejected.
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.mesh.primitive_cube_add(location=(4,0,0))
    unrelated=bpy.context.object
    bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
    try: material_paint.active_brush(bpy.context)
    except ValueError as error: assert 'Paint or Erase' in str(error)
    else: raise AssertionError('Stale canvas accepted for another object')
    # A copied material can still refer to a shared mask: detect and isolate it.
    bpy.ops.object.mode_set(mode='OBJECT')
    unrelated.select_set(False); ob.select_set(True); bpy.context.view_layer.objects.active=ob
    other=material.copy(); unrelated.data.materials.append(other)
    material_paint.activate_existing(bpy.context,layer_key)
    isolated=material_paint.nodes_for(ob.active_material,layer_key)['mask'].image
    assert isolated!=original_image
    assert material_paint.nodes_for(other,layer_key)['mask'].image==original_image
    assert np.array_equal(core.pixels(isolated),original_pixels)

report={'duplicate_erase_isolates_material_and_mask':True,'source_files_not_required_for_erase':True,
        'original_pixels_preserved':True,'shared_canvas_requires_activation':True,'stale_object_canvas_rejected':True,
        'copied_material_mask_isolated':True,'twelve_mask_loads_add_one_texture':True}
(root/'ownership-verification.json').write_text(json.dumps(report,indent=2))
print('OWNERSHIP VERIFIED',json.dumps(report))
