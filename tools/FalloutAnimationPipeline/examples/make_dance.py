"""Author an eight-second planted-foot dance on the native human skeleton."""
from pathlib import Path
import json, math, sys
import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from anatomy import body_frame, palm_frame

profile = json.loads((ROOT/'profiles/human_third.json').read_text())
names, parents = profile['bones'], profile['parents']
local, rest = {}, {}
for i, name in enumerate(names):
    pose = profile['reference_pose'][i]; q = pose['rotation']
    local[name] = Matrix.LocRotScale(Vector(pose['translation']), Quaternion((q[3], *q[:3])), Vector((1,1,1)))
    rest[name] = rest[names[parents[i]]] @ local[name] if parents[i] >= 0 else local[name]
joints = {n:list(m.translation) for n,m in rest.items()}
axes = body_frame(joints)
right, forward, up = (Vector(axes[n]) for n in ('right','forward','up'))
def direction(side, front, height):
    return right*side + forward*front + up*height
def aimed(bone, end, target):
    original = rest[end].translation-rest[bone].translation
    return original.normalized().rotation_difference(target.normalized()) @ rest[bone].to_quaternion()
def oriented(mat, rotation):
    return Matrix.LocRotScale(mat.translation, rotation, Vector((1,1,1)))
def knee_position(hip, foot, thigh_length, calf_length):
    """Two-link IK keeps both feet fixed while the pelvis bobs and sways."""
    delta = foot-hip; distance = delta.length
    if distance >= thigh_length+calf_length or distance <= abs(thigh_length-calf_length):
        raise ValueError('Dance asks a leg to reach outside its joint lengths')
    axis = delta.normalized()
    bend = (forward-axis*forward.dot(axis)).normalized()
    along = (thigh_length**2-calf_length**2+distance**2)/(2*distance)
    height = math.sqrt(max(0, thigh_length**2-along**2))
    return hip+axis*along+bend*height

bpy.ops.wm.read_factory_settings(use_empty=True)
data = bpy.data.armatures.new('FalloutDance')
arm = bpy.data.objects.new('DanceRig',data)
bpy.context.collection.objects.link(arm); arm.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='EDIT')
for i,name in enumerate(names):
    bone=data.edit_bones.new(name); bone.length=2; bone.matrix=rest[name]
    if parents[i]>=0: bone.parent=data.edit_bones[names[parents[i]]]
bpy.ops.object.mode_set(mode='OBJECT')
scene=bpy.context.scene; scene.render.fps=30; scene.frame_start=1; scene.frame_end=241
palms={}
for side in ('L','R'):
    palm=palm_frame(joints,side)
    palms[side]=Matrix(tuple(Vector(palm[n]) for n in ('thumb','fingers','normal'))).transposed()
previous={}; expected=[]
for sample in range(241):
    scene.frame_set(sample+1); t=sample/30
    # Four two-second phrases; the omitted terminal source sample leaves a normal one-frame loop seam.
    phase=math.pi*t
    world={}; knees={}
    for i,name in enumerate(names):
        parent=names[parents[i]] if parents[i]>=0 else None
        mat=world[parent] @ local[name] if parent else local[name].copy()
        if name=='COM':
            mat.translation += direction(3.3*math.sin(phase), .7*math.sin(2*phase), -4-1.5*(1-math.cos(2*phase)))
        elif name=='Pelvis':
            mat=oriented(mat,Quaternion(up,math.radians(7)*math.sin(phase)) @ Quaternion(forward,math.radians(3)*math.sin(phase)) @ mat.to_quaternion())
        elif name in ('SPINE2','Chest'):
            mat=oriented(mat,Quaternion(up,-math.radians(5)*math.sin(phase)) @ Quaternion(forward,-math.radians(2)*math.sin(phase)) @ mat.to_quaternion())
        elif name=='HEAD':
            mat=oriented(mat,Quaternion(up,math.radians(4)*math.sin(phase)) @ mat.to_quaternion())
        elif name.endswith('Leg_Thigh'):
            side=name[0]; calf=side+'Leg_Calf'; foot=side+'Leg_Foot'
            l1=(rest[calf].translation-rest[name].translation).length
            l2=(rest[foot].translation-rest[calf].translation).length
            knees[side]=knee_position(mat.translation,rest[foot].translation,l1,l2)
            mat=oriented(mat,aimed(name,calf,knees[side]-mat.translation))
        elif name.endswith('Leg_Calf'):
            foot=name[0]+'Leg_Foot'
            mat=oriented(mat,aimed(name,foot,rest[foot].translation-mat.translation))
        elif name.endswith('Leg_Foot'):
            mat=oriented(mat,rest[name].to_quaternion())
        elif name.endswith('Arm_UpperArm'):
            sign=1 if name[0]=='R' else -1
            lift=math.sin(phase+sign*math.pi/2)
            mat=oriented(mat,aimed(name,name[0]+'Arm_ForeArm1',direction(sign*.72,.20+.12*math.cos(phase),-.65+.32*lift)))
        elif name.endswith('Arm_ForeArm1'):
            sign=1 if name[0]=='R' else -1
            lift=math.sin(phase+sign*math.pi/2)
            mat=oriented(mat,aimed(name,name[0]+'Arm_Hand',direction(-sign*.20+.14*math.sin(phase),.82,.25+.50*lift)))
        elif name.endswith('Arm_Hand'):
            side=name[0]; sign=1 if side=='R' else -1
            finger=(mat.translation-world[side+'Arm_ForeArm1'].translation).normalized()
            thumb=(right*sign-finger*(right*sign).dot(finger)).normalized()
            normal=thumb.cross(finger)*(1 if side=='R' else -1)
            target=Matrix((thumb,finger,normal)).transposed()
            mat=oriented(mat,(target @ palms[side].inverted()).to_quaternion() @ rest[name].to_quaternion())
        elif 'Arm_Finger' in name:
            side=name[0]; digit,segment=int(name[-2]),int(name[-1])
            hand=side+'Arm_Hand'
            hand_delta=world[hand].to_quaternion() @ rest[hand].to_quaternion().inverted()
            palm=palm_frame(joints,side)
            # Relax the reference fist: fingers follow the hand with a small natural curl.
            target=Vector(palm['fingers']) if digit>1 else Vector(palm['fingers'])*.65+Vector(palm['thumb'])*.65
            target=(hand_delta @ target).normalized()
            target=Quaternion(hand_delta @ Vector(palm['thumb']),math.radians(8*(segment-1))) @ target
            end=name[:-1]+str(segment+1) if segment<3 else name[:-1]+str(segment-1)
            original=rest[end].translation-rest[name].translation
            if segment==3:original=-original
            rotation=(hand_delta @ original).normalized().rotation_difference(target) @ hand_delta @ rest[name].to_quaternion()
            mat=oriented(mat,rotation)
        world[name]=mat
        current=world[parent].inverted_safe() @ mat if parent else mat
        basis=local[name].inverted_safe() @ current
        pb=arm.pose.bones[name]; pb.rotation_mode='QUATERNION'; pb.location=basis.translation
        rotation=basis.to_quaternion().normalized()
        if name in previous:rotation.make_compatible(previous[name])
        previous[name]=rotation.copy(); pb.rotation_quaternion=rotation; pb.scale=(1,1,1)
        for channel in ('location','rotation_quaternion','scale'):pb.keyframe_insert(channel,frame=sample+1)
    expected.append({name:list(world[name].translation) for name in names})
arm.animation_data.action.name='StandingDance_PlantedFeet_8s'
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'examples/FAPDance.blend'))
bpy.ops.export_scene.fbx(filepath=str(ROOT/'examples/FAPDance.fbx'),use_selection=True,object_types={'ARMATURE'},
    add_leaf_bones=False,armature_nodetype='ROOT',bake_anim_use_all_bones=True,bake_anim_use_all_actions=False,
    bake_anim_use_nla_strips=False,bake_anim_simplify_factor=0,bake_anim_step=1)
audit=ROOT/'test-output/dance';audit.mkdir(parents=True,exist_ok=True)
(audit/'authored-joints.json').write_text(json.dumps(expected))
