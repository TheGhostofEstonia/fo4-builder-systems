"""Export a frozen neutral authoring pose for the behavior demo's idle."""
from pathlib import Path
import bpy
ROOT=Path(__file__).resolve().parents[1]
bpy.ops.wm.open_mainfile(filepath=str(ROOT/'examples/HandWave.blend'))
arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
bpy.context.scene.frame_set(1);arm.animation_data.action=None
for bone in arm.pose.bones:
    for frame in (1,31):
        bone.keyframe_insert('location',frame=frame)
        bone.keyframe_insert('rotation_quaternion' if bone.rotation_mode=='QUATERNION' else 'rotation_euler',frame=frame)
        bone.keyframe_insert('scale',frame=frame)
bpy.context.scene.frame_start=1;bpy.context.scene.frame_end=31
bpy.context.scene.render.fps=30
bpy.ops.object.select_all(action='DESELECT');arm.select_set(True);bpy.context.view_layer.objects.active=arm
bpy.ops.export_scene.fbx(filepath=str(ROOT/'examples/SubgraphNeutral.fbx'),use_selection=True,object_types={'ARMATURE'},
    add_leaf_bones=False,armature_nodetype='ROOT',bake_anim=True,bake_anim_use_all_bones=True,
    bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,bake_anim_step=1,bake_anim_simplify_factor=0)
