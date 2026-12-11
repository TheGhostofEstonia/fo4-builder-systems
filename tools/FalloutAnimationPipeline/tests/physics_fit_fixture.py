import json,sys
from pathlib import Path
import bpy
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from blender_physics_fit import build
from installation import digest
out=Path(sys.argv[sys.argv.index('--')+1]);out.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.object.armature_add();arm=bpy.context.object;arm.name='TestRig';bpy.ops.object.mode_set(mode='EDIT')
parent=arm.data.edit_bones[0];parent.name='Root';parent.head=(0,0,0);parent.tail=(0,0,1)
bone=arm.data.edit_bones.new('Body');bone.head=(0,0,1);bone.tail=(0,0,2);bone.parent=parent
bpy.ops.object.mode_set(mode='OBJECT');bpy.ops.mesh.primitive_cube_add();bpy.context.object.name='TestBody'
source=out/'Source.blend';bpy.ops.wm.save_as_mainfile(filepath=str(source));before=digest(source)
results={}
for kind,extra in (('static_collision',{'objects':['TestBody']}),('ragdoll_fit',{'armature':'TestRig'})):
    project=out/(kind+'.json');project.write_text(json.dumps({'kind':kind,'source':str(source),'output':str(out/kind),**extra}))
    results[kind]=build(project)
assert digest(source)==before
assert results['static_collision']['collision_readback']
assert len(results['ragdoll_fit']['bodies'])==2 and len(results['ragdoll_fit']['joints'])==1
(out/'verification.json').write_text(json.dumps({'source_preserved':True,'static_collision':True,'ragdoll_preview':True,'gameplay_verified':False},indent=2))
