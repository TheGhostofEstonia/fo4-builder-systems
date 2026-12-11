"""Headless Blender: list a .blend's mesh objects with world-space size and centre (Blender units = metres) as JSON.
blender --background --factory-startup --python blender_scan_meshes.py -- SOURCE.blend OUTPUT.json   (used by route_plan.scan_blend)"""
import bpy,json,sys
from pathlib import Path
from mathutils import Vector
source,output=sys.argv[sys.argv.index('--')+1:][:2]
bpy.ops.wm.open_mainfile(filepath=source)
meshes=[]
for o in bpy.context.scene.objects:
    if o.type!='MESH':continue
    corners=[o.matrix_world@Vector(c) for c in o.bound_box];lo=[min(c[i] for c in corners) for i in range(3)];hi=[max(c[i] for c in corners) for i in range(3)]
    meshes.append({'name':o.name,'size_m':[b-a for a,b in zip(lo,hi)],'center_m':[(a+b)/2 for a,b in zip(lo,hi)],'vertices':len(o.data.vertices)})
Path(output).write_text(json.dumps({'source':source,'meshes':meshes},indent=2),encoding='utf-8')
