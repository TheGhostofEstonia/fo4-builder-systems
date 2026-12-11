import bpy,json
from pathlib import Path
from mathutils import Vector
ROOT=Path('E:/000UEProjects/Meshes/ER2_PostApocalyptic')
source=ROOT/'ER2_PostApocalyptic.blend'
if not bpy.data.objects:
    bpy.ops.wm.open_mainfile(filepath=str(source));mode='Opened saved train in previously empty Blender scene'
else:
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'Live_scene_before_append.blend'),copy=True)
    with bpy.data.libraries.load(str(source),link=False) as (available,loaded):
        loaded.collections=['ER2_FourCar_Consist']
    for collection in loaded.collections:bpy.context.scene.collection.children.link(collection)
    mode='Appended train; preserved existing objects and saved a pre-append snapshot'
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            space=area.spaces.active;space.clip_end=500;space.shading.type='MATERIAL'
            space.region_3d.view_distance=70;space.region_3d.view_location=(0,22,2)
            space.region_3d.view_rotation=Vector((-34,53,-20)).to_track_quat('-Z','Y')
report=dict(mode=mode,filepath=bpy.data.filepath,scene_objects=len(bpy.context.scene.objects),train_objects=len([o for o in bpy.context.scene.objects if o.get('er2_car')]),dirty=bpy.data.is_dirty)
(ROOT/'live_loaded.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
