"""Author an explicit neutral -> right-hand wave -> neutral game-skeleton test."""
from pathlib import Path
import json, math, sys
import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from anatomy import body_frame,palm_frame
profile = json.loads((ROOT / "profiles/human_third.json").read_text())
names, parents = profile["bones"], profile["parents"]
local, rest = {}, {}
for i, name in enumerate(names):
    p = profile["reference_pose"][i];q = p["rotation"]
    local[name] = Matrix.LocRotScale(Vector(p["translation"]), Quaternion((q[3], *q[:3])), Vector((1,1,1)))
    rest[name] = rest[names[parents[i]]] @ local[name] if parents[i] >= 0 else local[name]
frame=body_frame({n:list(m.translation) for n,m in rest.items()})
right,forward,up=(Vector(frame[n]) for n in ('right','forward','up'))
def direction(side,front,height):return right*side+forward*front+up*height

bpy.ops.wm.read_factory_settings(use_empty=True)
data = bpy.data.armatures.new("FalloutHandWave")
arm = bpy.data.objects.new("HandWaveRig", data)
bpy.context.collection.objects.link(arm);arm.select_set(True);bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode="EDIT")
for i, name in enumerate(names):
    b = data.edit_bones.new(name);b.length = 2;b.matrix = rest[name]
    if parents[i] >= 0:b.parent = data.edit_bones[names[parents[i]]]
bpy.ops.object.mode_set(mode="OBJECT")
scene = bpy.context.scene;scene.render.fps=30;scene.frame_start=1;scene.frame_end=121

def aimed(bone, end, direction):
    original = (rest[end].translation - rest[bone].translation).normalized()
    return original.rotation_difference(Vector(direction).normalized()) @ rest[bone].to_quaternion()

neutral = {
    "LArm_UpperArm": aimed("LArm_UpperArm", "LArm_ForeArm1", direction(-.12,.08,-1)),
    "RArm_UpperArm": aimed("RArm_UpperArm", "RArm_ForeArm1", direction(.12,.08,-1)),
    "LArm_ForeArm1": aimed("LArm_ForeArm1", "LArm_Hand", direction(-.1,.14,-1)),
    "RArm_ForeArm1": aimed("RArm_ForeArm1", "RArm_Hand", direction(.1,.14,-1)),
}
raised = {
    "RArm_UpperArm": aimed("RArm_UpperArm", "RArm_ForeArm1", direction(.55,.20,-.81)),
    "RArm_ForeArm1": aimed("RArm_ForeArm1", "RArm_Hand", direction(.02,.20,.98)),
}
source_palm=palm_frame({n:list(m.translation) for n,m in rest.items()})
source_basis=Matrix((Vector(source_palm['thumb']),Vector(source_palm['fingers']),Vector(source_palm['normal']))).transposed()
target_basis=Matrix((-right,up,forward)).transposed()
raised_hand=(target_basis @ source_basis.inverted()).to_quaternion() @ rest['RArm_Hand'].to_quaternion()
def smooth(value):
    x = max(0,min(1,value));return x*x*(3-2*x)

expected=[]
for frame in range(1,122):
    scene.frame_set(frame);t=(frame-1)/30
    strength = smooth((t-.5)/.8) * (1-smooth((t-2.8)/.8))
    wave = math.radians(13)*math.sin((t-1.3)*math.tau*1.8)*smooth((t-1.3)/.2)*(1-smooth((t-2.6)/.2))
    world={}
    for i,name in enumerate(names):
        parent = names[parents[i]] if parents[i]>=0 else None
        mat = world[parent] @ local[name] if parent else local[name].copy()
        if name in neutral:
            rotation = neutral[name].slerp(raised[name],strength) if name in raised else neutral[name]
            mat = Matrix.LocRotScale(mat.translation,rotation,Vector((1,1,1)))
        if name=='RArm_Hand':
            hand_rotation=mat.to_quaternion().slerp(raised_hand,strength)
            mat = Matrix.LocRotScale(mat.translation,Quaternion(forward,wave) @ hand_rotation,Vector((1,1,1)))
        if name.startswith('RArm_Finger'):
            finger,segment=int(name[-2]),int(name[-1])
            if finger>=2:
                spread=(finger-3.5)*.035
                target_direction=up-right*spread
            else:
                target_direction=-right*.65+up*.65
            target_direction=Quaternion(forward,wave) @ target_direction
            if segment<3:
                original=(rest[name[:-1]+str(segment+1)].translation-rest[name].translation).normalized()
            else:
                original=(rest[name].translation-rest[name[:-1]+str(segment-1)].translation).normalized()
            hand_delta=world['RArm_Hand'].to_quaternion() @ rest['RArm_Hand'].to_quaternion().inverted()
            posed_direction=hand_delta @ original
            desired=posed_direction.lerp(target_direction.normalized(),strength).normalized()
            rotation=posed_direction.rotation_difference(desired) @ hand_delta @ rest[name].to_quaternion()
            mat=Matrix.LocRotScale(mat.translation,rotation,Vector((1,1,1)))
        world[name]=mat
        posed_local = world[parent].inverted_safe() @ mat if parent else mat
        basis=local[name].inverted_safe() @ posed_local
        pb=arm.pose.bones[name];pb.rotation_mode='QUATERNION';pb.location=basis.translation
        pb.rotation_quaternion=basis.to_quaternion().normalized();pb.scale=(1,1,1)
        for channel in ('location','rotation_quaternion','scale'):pb.keyframe_insert(channel,frame=frame)
    expected.append({name:list(world[name].translation) for name in names})
arm.animation_data.action.name='Neutral_RightHandWave_Neutral'
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'examples/HandWave.blend'))
bpy.ops.export_scene.fbx(filepath=str(ROOT/'examples/HandWave.fbx'),use_selection=True,object_types={'ARMATURE'},
    add_leaf_bones=False,armature_nodetype='ROOT',bake_anim_use_all_bones=True,bake_anim_use_all_actions=False,
    bake_anim_use_nla_strips=False,bake_anim_simplify_factor=0,bake_anim_step=1)
(ROOT/'test-output/hand-diagnosis/wave-authored-joints.json').write_text(json.dumps(expected,indent=2))
