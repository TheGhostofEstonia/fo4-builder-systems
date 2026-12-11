"""Blender worker: compose native gait poses with the sampled Root trajectory."""
from pathlib import Path
import json,math,sys
import bpy
from mathutils import Matrix,Quaternion,Vector

data=json.loads(Path(sys.argv[sys.argv.index('--')+1]).read_text());profile=data['profile'];output=Path(data['output'])
bpy.ops.wm.read_factory_settings(use_empty=True)
names=profile['bones'];parents=profile['parents'];local=[];world=[]
def matrix(t,q,s):return Matrix.LocRotScale(Vector(t),Quaternion((q[3],*q[:3])).normalized(),Vector(s))
for i,p in enumerate(profile['reference_pose']):
    m=matrix(p['translation'],p['rotation'],[1,1,1]);local.append(m);world.append(world[parents[i]]@m if parents[i]>=0 else m)
arm=bpy.data.objects.new('Root',bpy.data.armatures.new('PathWalkNative95'));bpy.context.collection.objects.link(arm)
bpy.context.view_layer.objects.active=arm;arm.select_set(True);bpy.ops.object.mode_set(mode='EDIT')
for i,name in enumerate(names[1:],1):
    bone=arm.data.edit_bones.new(name);bone.length=3;bone.matrix=world[i]
    if parents[i]>0:bone.parent=arm.data.edit_bones[names[parents[i]]]
bpy.ops.object.mode_set(mode='OBJECT');arm.rotation_mode='QUATERNION'
scene=bpy.context.scene;scene.render.fps=data['fps'];scene.frame_start=1;scene.frame_end=len(data['samples'])
for frame,sample in enumerate(data['samples'],1):
    scene.frame_set(frame);arm.location=sample['point'];arm.rotation_quaternion=Quaternion((0,0,1),sample['yaw'])
    arm.keyframe_insert('location',frame=frame);arm.keyframe_insert('rotation_quaternion',frame=frame)
    phase=(sample['distance']/data['cycle_distance']%1)*(data['gait_frames']-1);a=int(phase);b=a+1;u=phase-a;weight=sample['gait_weight']
    for i,name in enumerate(names[1:],1):
        gait=data['gait'][i];neutral=data['neutral'][i]
        t=Vector(gait['t'][a]).lerp(Vector(gait['t'][b]),u)
        q=Quaternion((gait['q'][a][3],*gait['q'][a][:3])).slerp(Quaternion((gait['q'][b][3],*gait['q'][b][:3])),u)
        t=Vector(neutral['t'][0]).lerp(t,weight);nq=neutral['q'][0];q=Quaternion((nq[3],*nq[:3])).slerp(q,weight)
        bone=arm.pose.bones[name];bone.rotation_mode='QUATERNION';bone.matrix_basis=local[i].inverted()@Matrix.LocRotScale(t,q,Vector((1,1,1)))
        for channel in ('location','rotation_quaternion','scale'):bone.keyframe_insert(channel,frame=frame)
# An editable route overlay is saved in Blender, but excluded from FBX export.
curve=bpy.data.curves.new('Walk path (game units)','CURVE');curve.dimensions='3D';curve.bevel_depth=1
spline=curve.splines.new('POLY');spline.points.add(len(data['samples'])-1)
for point,sample in zip(spline.points,data['samples']):point.co=(*sample['point'],1)
overlay=bpy.data.objects.new('Walk path',curve);bpy.context.collection.objects.link(overlay)
scene.frame_set(1);bpy.ops.wm.save_as_mainfile(filepath=str(output/'PathWalk.blend'))
bpy.ops.object.select_all(action='DESELECT');arm.select_set(True);bpy.context.view_layer.objects.active=arm
bpy.ops.export_scene.fbx(filepath=str(output/'PathWalk.fbx'),use_selection=True,object_types={'ARMATURE'},add_leaf_bones=False,armature_nodetype='ROOT',bake_anim=True,bake_anim_use_all_bones=True,bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,bake_anim_force_startend_keying=True,bake_anim_step=1,bake_anim_simplify_factor=0)
