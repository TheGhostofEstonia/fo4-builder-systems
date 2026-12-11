from pathlib import Path
import sys,json
HERE=Path(__file__).resolve().parent;GAME=HERE.parents[1]
sys.path.insert(0,str(GAME/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
from pyn.pynifly import NifFile
p=HERE/'staging/Meshes/Static/RailwayTrackKit/SM_Track_01_StandardStraight_12m.nif'
with NifFile(str(p)) as n:
 print(json.dumps({'game':n.game,'root':n.rootNode.name,'root_type':n.rootNode.blockname,'shapes':len(n.shapes),'triangles':sum(len(s.tris) for s in n.shapes),'nodes':[{'name':v.name,'type':v.blockname,'collision':v.collision_object.blockname if v.collision_object else None,'extra':[(e.blockname,getattr(e,'flags',None)) for e in v.extra_data()]} for v in n.nodes.values()]},indent=2))
