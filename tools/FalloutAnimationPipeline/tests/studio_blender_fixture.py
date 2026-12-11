"""Real Blender fixtures for add-on FBX export, model export and spline export."""
from pathlib import Path
import bpy,json,sys,math
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'test-output/studio';OUT.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(ROOT/'blender_addon'))
import fap_animation_studio as addon
addon.register()
bpy.ops.wm.open_mainfile(filepath=str(ROOT/'examples/HandWave.blend'))
arm=next(o for o in bpy.data.objects if o.type=='ARMATURE')
bpy.ops.object.mode_set(mode='OBJECT') if bpy.context.object and bpy.context.object.mode!='OBJECT' else None
bpy.ops.object.select_all(action='DESELECT');arm.select_set(True);bpy.context.view_layer.objects.active=arm
s=bpy.context.scene.fap_studio;s.pipeline=str(ROOT);s.output=str(OUT/'addon');s.preview=False
commands=[]
addon.launch=lambda context,command,log:commands.append({'command':[str(v) for v in command],'log':str(log)})
assert bpy.ops.fap_studio.export_animation()=={'FINISHED'}
from mathutils import Quaternion
arm.animation_data.action=arm.animation_data.action.copy();arm.animation_data.action.name='StudioMovingWave'
controller=arm.pose.bones['Root'];controller.rotation_mode='QUATERNION'
for frame in range(1,122):
    fraction=(frame-1)/120;controller.location=(60*fraction,20*fraction,0)
    controller.rotation_quaternion=Quaternion((0,0,1),math.pi*.5*fraction)
    controller.keyframe_insert('location',frame=frame);controller.keyframe_insert('rotation_quaternion',frame=frame)
s.motion='planar';assert bpy.ops.fap_studio.export_animation()=={'FINISHED'}
(OUT/'addon-export-command.json').write_text(json.dumps(commands,indent=2))
bpy.ops.wm.read_factory_settings(use_empty=True)
data=bpy.data.armatures.new('CustomSkeleton');arm=bpy.data.objects.new('CustomRig',data);bpy.context.collection.objects.link(arm)
bpy.context.view_layer.objects.active=arm;arm.select_set(True);bpy.ops.object.mode_set(mode='EDIT')
root=data.edit_bones.new('Root');root.head=(0,0,0);root.tail=(0,0,3)
tip=data.edit_bones.new('Tip');tip.head=(0,0,3);tip.tail=(0,0,8);tip.parent=root
bpy.ops.object.mode_set(mode='OBJECT')
bpy.ops.mesh.primitive_cube_add(size=2,location=(0,0,3));mesh=bpy.context.object;mesh.name='CustomBody';mesh.scale=(2,2,3)
bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
for name in ('Root','Tip'):mesh.vertex_groups.new(name=name)
for v in mesh.data.vertices:mesh.vertex_groups['Tip' if v.co.z>0 else 'Root'].add([v.index],1,'REPLACE')
mod=mesh.modifiers.new('Skin','ARMATURE');mod.object=arm
arm.select_set(True);bpy.context.view_layer.objects.active=arm
bpy.context.scene.frame_start=1;bpy.context.scene.frame_end=31
for frame in range(1,32):
    arm.pose.bones['Tip'].rotation_mode='XYZ';arm.pose.bones['Tip'].rotation_euler.z=math.sin((frame-1)/30*math.pi)*.5
    arm.pose.bones['Tip'].keyframe_insert('rotation_euler',frame=frame)
bpy.context.scene.frame_set(1)
source=OUT/'custom.blend';bpy.ops.wm.save_as_mainfile(filepath=str(source))
bpy.ops.export_scene.fbx(filepath=str(OUT/'custom.fbx'),use_selection=True,object_types={'ARMATURE'},add_leaf_bones=False,
    armature_nodetype='ROOT',bake_anim_use_all_bones=True,bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,bake_anim_simplify_factor=0)
(OUT/'model-project.json').write_text(json.dumps({'source':str(source),'output':str(OUT/'custom-model'),'armature':arm.name,'meshes':[mesh.name],'profile':'studio_custom','category':'prop'},indent=2))
# Export a custom closed spline through the actual add-on operator.
bpy.ops.curve.primitive_bezier_circle_add(radius=8);curve=bpy.context.object
s=bpy.context.scene.fap_studio;s.output=str(OUT/'curve');s.curve_units=1
assert bpy.ops.fap_studio.export_curve()=={'FINISHED'}
