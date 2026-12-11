import bpy
from mathutils import Matrix, Quaternion, Vector
from pathlib import Path
import json
import math

HERE=Path(__file__).resolve().parent
ref=json.loads((HERE.parent/'skeleton_backend/2-H3-reference.json').read_text())
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.render.fps=30
scene.frame_start=1
scene.frame_end=31
data=bpy.data.armatures.new('Fallout4_Human_ThirdPerson_95')
arm=bpy.data.objects.new('FO4_Export',data)
scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active=arm
arm.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
worlds=[]
for index,(name,parent,pose) in enumerate(zip(ref['bones'],ref['parents'],ref['reference_pose'])):
    x,y,z,w=pose['rotation']
    local=Matrix.LocRotScale(Vector(pose['translation']),Quaternion((w,x,y,z)),Vector((1,1,1)))
    world=worlds[parent]@local if parent>=0 else local
    worlds.append(world)
    bone=data.edit_bones.new(name)
    bone.head=(0,0,0)
    bone.tail=(0,1,0)
    bone.matrix=world
    bone.length=2
    if parent>=0:
        bone.parent=data.edit_bones[ref['bones'][parent]]
bpy.ops.object.mode_set(mode='POSE')
arm.show_in_front=True
data.display_type='STICK'
bone=arm.pose.bones['RArm_UpperArm']
bone.rotation_mode='QUATERNION'
for frame,angle in ((1,0),(8,-0.25),(16,0.4),(24,-0.25),(31,0)):
    scene.frame_set(frame)
    bone.rotation_quaternion=Quaternion((0,0,1),angle)
    bone.keyframe_insert('rotation_quaternion',frame=frame)
arm.animation_data.action.name='FO4_Reference95_ArmGesture'
scene.frame_set(1)
bpy.ops.object.mode_set(mode='OBJECT')
bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'FO4_Reference95_ArmGesture.blend'))
bpy.ops.export_scene.fbx(filepath=str(HERE/'FO4_Reference95_ArmGesture.fbx'),use_selection=True,object_types={'ARMATURE'},add_leaf_bones=False,armature_nodetype='NULL',use_armature_deform_only=False,bake_anim=True,bake_anim_use_all_bones=True,bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,bake_anim_force_startend_keying=True,bake_anim_step=1.0,bake_anim_simplify_factor=0.0)
