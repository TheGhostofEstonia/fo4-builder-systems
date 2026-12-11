import bpy,json
from pathlib import Path
p=Path('E:/000UEProjects/Meshes/ER2_PostApocalyptic')
r=dict(filepath=bpy.data.filepath,dirty=bpy.data.is_dirty,objects=[dict(name=o.name,type=o.type) for o in bpy.data.objects])
if bpy.data.objects:
    bpy.ops.wm.save_as_mainfile(filepath=str(p/'Live_scene_before_ER2.blend'),copy=True)
(p/'live_before.json').write_text(json.dumps(r,indent=2))
print(json.dumps(r))
