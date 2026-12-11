from pathlib import Path
import bpy
HERE=Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\FalloutAnimationPipeline')
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=str(HERE/'research/hct/WPNUnequip_casecorrect95.fbx'),use_anim=True,automatic_bone_orientation=False,ignore_leaf_bones=False)
arm=next(x for x in bpy.data.objects if x.type=='ARMATURE')
scene=bpy.context.scene
action=arm.animation_data.action
scene.frame_start=int(action.frame_range[0]);scene.frame_end=int(action.frame_range[1])
fix=['WeaponIKTargetR','WeaponIKTargetRMirror']
poses={}
for frame in range(scene.frame_start,scene.frame_end+1):
 scene.frame_set(frame);poses[frame]={name:arm.pose.bones[name].matrix.copy() for name in fix}
bpy.ops.object.select_all(action='DESELECT');arm.select_set(True);bpy.context.view_layer.objects.active=arm
bpy.ops.object.mode_set(mode='EDIT')
for name in fix: arm.data.edit_bones[name].parent=arm.data.edit_bones['WEAPON']
bpy.ops.object.mode_set(mode='POSE')
for frame in range(scene.frame_start,scene.frame_end+1):
 scene.frame_set(frame)
 for name in fix:
  pb=arm.pose.bones[name];pb.matrix=poses[frame][name]
  pb.keyframe_insert(data_path='location',frame=frame);pb.keyframe_insert(data_path='rotation_quaternion' if pb.rotation_mode=='QUATERNION' else 'rotation_euler',frame=frame)
bpy.ops.object.mode_set(mode='OBJECT')
scene.frame_set(scene.frame_start)
(HERE/'examples').mkdir(exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'examples/CharacterAnimation.blend'))
bpy.ops.export_scene.fbx(filepath=str(HERE/'examples/CharacterAnimation.fbx'),use_selection=True,object_types={'ARMATURE'},add_leaf_bones=False,armature_nodetype='ROOT',use_armature_deform_only=False,bake_anim=True,bake_anim_use_all_bones=True,bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,bake_anim_force_startend_keying=True,bake_anim_step=1.0,bake_anim_simplify_factor=0.0)
