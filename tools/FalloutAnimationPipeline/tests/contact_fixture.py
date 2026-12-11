"""Deliberately sliding bent leg, moving Root and wrist rotation calibration."""
import json,math,sys
from pathlib import Path
import bpy
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from correct_fbx import correct
from installation import digest
out=Path(sys.argv[sys.argv.index('--')+1]);out.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.object.armature_add();arm=bpy.context.object;arm.name='Root'
bpy.ops.object.mode_set(mode='EDIT');data=arm.data.edit_bones;data.remove(data[0])
specs=[('Pelvis',None,(0,0,10),(0,0,11)),('LLeg_Thigh','Pelvis',(-1,0,10),(-1,-2,5)),
       ('LLeg_Calf','LLeg_Thigh',(-1,-2,5),(-1,0,0)),('LLeg_Foot','LLeg_Calf',(-1,0,0),(-1,1,0)),
       ('RArm_Hand','Pelvis',(2,0,11),(3,0,11))]
for name,parent,head,tail in specs:
    b=data.new(name);b.head=head;b.tail=tail
    if parent:b.parent=data[parent]
bpy.ops.object.mode_set(mode='OBJECT');scene=bpy.context.scene;scene.render.fps=30;scene.frame_start=1;scene.frame_end=31
for frame in range(1,32):
    # Translation moves the whole pose; the foot lock must compensate the leg,
    # preserving this authored Root trajectory exactly.
    arm.location.x=(frame-1)*.035;arm.keyframe_insert('location',frame=frame)
    for pb in arm.pose.bones:
        pb.rotation_mode='QUATERNION';pb.keyframe_insert('rotation_quaternion',frame=frame)
scene.frame_set(1)
source=out/'sliding.fbx'
bpy.ops.export_scene.fbx(filepath=str(source),use_selection=True,object_types={'ARMATURE'},add_leaf_bones=False,
    armature_nodetype='ROOT',bake_anim_use_all_actions=False,bake_anim_use_nla_strips=False,bake_anim_simplify_factor=0)
source_hash=digest(source)
config=out/'corrections.json';config.write_text(json.dumps({'contacts':[{'bone':'LLeg_Foot','start':1,'end':31}],
    'rotation_offsets_degrees':{'RArm_Hand':[0,0,15]},'blend_frames':3,'max_correction_units':3}))


def sample(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(path),use_anim=True,automatic_bone_orientation=False)
    rig=next(o for o in bpy.data.objects if o.type=='ARMATURE');frames=[]
    first,last=map(round,rig.animation_data.action.frame_range)
    for f in range(first,last+1):
        bpy.context.scene.frame_set(f);bpy.context.view_layer.update()
        frames.append({'root':rig.matrix_world.copy(),'bones':{pb.name:rig.matrix_world@pb.matrix for pb in rig.pose.bones}})
    return frames


before=sample(source)
report=correct(source,out/'corrected.fbx',config,out/'correction-report.json')
assert digest(source)==source_hash
after=sample(out/'corrected.fbx')
assert len(before)==len(after)
anchor=before[3]['bones']['LLeg_Foot'].translation
drift_before=max((f['bones']['LLeg_Foot'].translation-anchor).length for f in before[3:-3])
drift_after=max((f['bones']['LLeg_Foot'].translation-anchor).length for f in after[3:-3])
root_error=max((a['root'].translation-b['root'].translation).length for a,b in zip(before,after))
length_error=0
for a,b in zip(before,after):
    for head,tail in (('LLeg_Thigh','LLeg_Calf'),('LLeg_Calf','LLeg_Foot')):
        length_error=max(length_error,abs((a['bones'][head].translation-a['bones'][tail].translation).length-(b['bones'][head].translation-b['bones'][tail].translation).length))
angle=math.degrees(before[10]['bones']['RArm_Hand'].to_quaternion().rotation_difference(after[10]['bones']['RArm_Hand'].to_quaternion()).angle)
result={'before_maximum_drift_units':drift_before,'after_maximum_drift_units':drift_after,'root_error_units':root_error,
        'maximum_segment_length_change':length_error,'wrist_adjustment_degrees':angle,'source_unchanged':True,
        'gameplay_verified':False}
(out/'readback.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
