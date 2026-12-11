import bpy,sys,json
from pathlib import Path
root=Path(__file__).parent
sys.path.insert(0,str(Path.home()/r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons'))
import texture_workshop
texture_workshop.register()
from texture_workshop import paint_uv
bpy.ops.wm.open_mainfile(filepath=str(root/'before.blend'),load_ui=False)
meta=json.loads((root/'current.json').read_text());bpy.context.window.scene=bpy.data.scenes[meta['scene']]
obj=bpy.context.scene.objects[meta['object']];bpy.context.view_layer.objects.active=obj
obj.select_set(True)
original=obj.data
try:paint_uv.layout(bpy.context,obj);before='passed'
except ValueError as e:before=str(e)
paint_uv.repair_faces(bpy.context,obj)
_,audit=paint_uv.layout(bpy.context,obj)
assert original!=obj.data and original.use_fake_user
assert all(p.loop_total==3 for p in obj.data.polygons)
assert audit['distortion_max']<=1.02 and not audit['degenerate_faces']
(root/'verification.json').write_text(json.dumps({'before':before,'after':audit,'original_preserved':True},indent=2))
print('REPAIR PASS',before,audit['distortion_max'])
