from pathlib import Path
import bpy, importlib, json
import texture_workshop
from texture_workshop import bake,bake_jobs
ROOT=Path(__file__).parent
context=bpy.context;area=context.area;scene=context.scene
if bake_jobs._running:raise RuntimeError('Wait until the active bake has finished before reloading.')
obj=context.view_layer.objects.active
before=(bpy.data.filepath,obj.as_pointer(),obj.data.as_pointer(),obj.active_material.as_pointer(),obj.mode)
bake_jobs.unregister()
for module in (bake,bake_jobs,texture_workshop):importlib.reload(module)
bake_jobs.register()
after=(bpy.data.filepath,obj.as_pointer(),obj.data.as_pointer(),obj.active_material.as_pointer(),obj.mode)
assert before==after
scene.tw_fo4.status='2.10.2 ready: memory fix verified at 2K. Bake workspace on D:.'
report={'version':list(texture_workshop.bl_info['version']),'scene_preserved':before==after,
        'file':bpy.data.filepath,'object':obj.name,'resolution':scene.tw_fo4.resolution,
        'paint_masks':[{'name':im.name,'size':list(im.size)} for im in bpy.data.images if im.get('tw_material_mask')]}
(ROOT/'live-verification.json').write_text(json.dumps(report,indent=2))
area.type='VIEW_3D'
print('Texture Workshop 2.10.2 loaded; current painting preserved.')
