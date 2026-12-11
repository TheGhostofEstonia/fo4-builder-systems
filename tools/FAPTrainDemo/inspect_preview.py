import bpy,json
from pathlib import Path
from mathutils import Vector
here=Path(__file__).resolve().parent
bpy.ops.wm.open_mainfile(filepath=str(here/'preview/ExportedTrainPreview.blend'))
bpy.context.scene.frame_set(1);bpy.context.view_layer.update()
out=[]
for o in bpy.data.objects:
    if o.type in ('MESH','ARMATURE','CAMERA') or o.animation_data:
        out.append({'name':o.name,'type':o.type,'loc':list(o.location),'world':list(o.matrix_world.translation),
          'dim':list(o.dimensions),'parent':o.parent.name if o.parent else None,'hidden':o.hide_render,
          'bounds':[list(o.matrix_world@Vector(c)) for c in o.bound_box] if o.type=='MESH' else None,
          'modifiers':[str(m.type) for m in o.modifiers]})
(here/'preview/inspection.json').write_text(json.dumps(out,indent=2))
