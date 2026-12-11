"""Refresh only library UI/preferences; preserve all live mesh/material edits."""
import bpy,json
from pathlib import Path
from texture_workshop import ui
root=Path(__file__).resolve().parent
scene=bpy.context.scene
obj=bpy.context.active_object
before=dict(filepath=bpy.data.filepath,objects=len(bpy.data.objects),active_object=obj.name if obj else None,
    mode=bpy.context.mode,custom_folder=ui.prefs(bpy.context).custom_folder,category=scene.tw_settings.category)
(root/'live_before_military.json').write_text(json.dumps(before,indent=2))
ui.prefs(bpy.context).custom_folder='E:\\000EXTRACT'
scene.tw_settings.category='CUSTOM';scene.tw_settings.recursive=True
result=bpy.ops.tw.scan()
found=[(i,item.name) for i,item in enumerate(scene.tw_settings.items) if item.name.startswith('gaz51_')]
expected=len(json.loads((root/'catalog.json').read_text())['materials'])
assert result=={'FINISHED'} and len(found)==expected,(result,len(found))
scene.tw_settings.index=next((i for i,n in found if 'military' in n),found[0][0])
bpy.ops.wm.save_userpref()
after=dict(filepath=bpy.data.filepath,objects=len(bpy.data.objects),active_object=bpy.context.active_object.name if bpy.context.active_object else None,mode=bpy.context.mode)
assert all(after[k]==before[k] for k in after)
(root/'live_library.json').write_text(json.dumps(dict(materials=[n for i,n in found],folder=ui.prefs(bpy.context).custom_folder,preserved_scene=after),indent=2))
area=bpy.context.area
def restore():
    if area and area.type=='CONSOLE':area.type='VIEW_3D'
    return None
bpy.app.timers.register(restore,first_interval=.8)
print(f'GAZ51: {len(found)} materials available; live scene preserved.')
