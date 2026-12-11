import bpy
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/'skeleton_backend/WPNUnequip_2013_binary.fbx'
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=str(SOURCE),use_anim=True,automatic_bone_orientation=False,ignore_leaf_bones=False)
arm=next(x for x in bpy.data.objects if x.type=='ARMATURE')
names={'Head':'HEAD','Spine1':'SPINE1','Spine2':'SPINE2','Weapon':'WEAPON'}
for old,new in names.items():
    arm.data.bones[old].name=new
scene=bpy.context.scene
action=arm.animation_data.action
scene.frame_start=int(action.frame_range[0]);scene.frame_end=int(action.frame_range[1])
bpy.ops.object.select_all(action='DESELECT')
arm.select_set(True);bpy.context.view_layer.objects.active=arm
bpy.ops.export_scene.fbx(filepath=str(HERE/'WPNUnequip_casecorrect95.fbx'),use_selection=True,object_types={'ARMATURE'},add_leaf_bones=False,armature_nodetype='ROOT',use_armature_deform_only=False,bake_anim=True,bake_anim_use_all_bones=True,bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,bake_anim_force_startend_keying=True,bake_anim_step=1.0,bake_anim_simplify_factor=0.0)
(HERE/'fixture-generation.json').write_text(json.dumps({'blender':bpy.app.version_string,'source':str(SOURCE),'renames':names,'bones':len(arm.data.bones),'object':arm.name,'action':action.name,'frames':[scene.frame_start,scene.frame_end],'fps':scene.render.fps/scene.render.fps_base},indent=2))
