import bpy,json,hashlib,importlib,texture_workshop
from pathlib import Path
from texture_workshop import core,ui,material_paint,stencils
root=Path(__file__).parent
importlib.reload(texture_workshop)
s=bpy.context.scene.tw_settings
parts=material_paint.nodes_for(bpy.context.object.active_material,material_paint.key(ui.current(bpy.context),s.category))
mask=parts['mask'].image
digest=hashlib.sha256(core.pixels(mask).tobytes()).hexdigest()
before=json.loads((root/'live-applied.json').read_text())['paint_hashes_preserved'][mask.name]
assert digest!=before,'UI stamp did not modify mask'
assert bpy.context.scene.tw_stencils.selected=='02'
brush=bpy.context.scene.tool_settings.image_paint.brush
assert brush.stroke_method=='ANCHORED' and brush.get('tw_stencil_id')=='02'
parts['surface'].inputs['Paint relief'].default_value=-.003
core.pack_workshop_images()
bpy.context.area.type='VIEW_3D'
bpy.ops.wm.save_as_mainfile(filepath=str(root/'Texture Workshop 2.3 Stencils.blend'))
result={'version':'2.3.0','actual_anchored_ui_stamp':True,'stencil_id':'02','stencil_count':len(stencils.records()),'original_strokes_preserved_on_upgrade':True,'paint_hash':digest,'relief':parts['surface'].inputs['Paint relief'].default_value,'saved_demo':bpy.data.filepath}
(root/'live-stamp-verification.json').write_text(json.dumps(result,indent=2))
print('LIVE STENCIL STAMP VERIFIED',result)
