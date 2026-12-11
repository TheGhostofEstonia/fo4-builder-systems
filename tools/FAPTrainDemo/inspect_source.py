import bpy,json
from pathlib import Path
from mathutils import Vector
out=Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\FAPTrainDemo')
info={'file':bpy.data.filepath,'units':{'system':bpy.context.scene.unit_settings.system,'scale_length':bpy.context.scene.unit_settings.scale_length},'objects':[]}
for o in bpy.context.scene.objects:
    info['objects'].append({'name':o.name,'type':o.type,'dimensions':list(o.dimensions),'location':list(o.location),
       'rotation':list(o.rotation_euler),'scale':list(o.scale),'vertices':len(o.data.vertices) if o.type=='MESH' else 0,
       'bounds_world':[list(o.matrix_world @ Vector(c)) for c in o.bound_box] if o.type=='MESH' else []})
(out/'source-inspection.json').write_text(json.dumps(info,indent=2))
bpy.ops.wm.save_as_mainfile(filepath=str(out/'UserTrain-original.blend'),copy=True)
print(json.dumps(info))
