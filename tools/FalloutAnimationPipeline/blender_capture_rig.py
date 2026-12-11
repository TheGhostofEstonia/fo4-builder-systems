"""Bake 33 hip-relative joints onto the actual FO4 human reference skeleton, preserving its bind pose."""
import json,math,sys
from pathlib import Path
import bpy
from mathutils import Matrix,Quaternion,Vector
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
from pipeline import profile_data

# Target bone, reference endpoint, captured start/end landmark (midpoints represented by tuples).
BONES=[('SPINE1','SPINE2',(23,24),(11,12)),('SPINE2','Chest',(23,24),(11,12)),('Chest','Neck',(23,24),(11,12)),('Neck','HEAD',(11,12),0)]
for side,shoulder,elbow,wrist,hip,knee,ankle,foot,pinky,index in [('L',11,13,15,23,25,27,31,17,19),('R',12,14,16,24,26,28,32,18,20)]:
    BONES += [(side+'Arm_Collarbone',side+'Arm_UpperArm',(11,12),shoulder),(side+'Arm_UpperArm',side+'Arm_ForeArm1',shoulder,elbow),
        (side+'Arm_ForeArm1',side+'Arm_Hand',elbow,wrist),(side+'Arm_Hand',side+'Arm_Finger21',wrist,(pinky,index)),
        (side+'Leg_Thigh',side+'Leg_Calf',hip,knee),(side+'Leg_Calf',side+'Leg_Foot',knee,ankle),(side+'Leg_Foot',side+'Leg_Toe1',ankle,foot)]

def build(source,output):
    data=json.loads(Path(source).read_text());profile=profile_data('human_third');names=profile['bones'];parents=profile['parents'];local=[];world=[]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for i,p in enumerate(profile['reference_pose']):
        q=p['rotation'];m=Matrix.LocRotScale(Vector(p['translation']),Quaternion((q[3],*q[:3])),Vector(p['scale']));local.append(m);world.append(world[parents[i]]@m if parents[i]>=0 else m)
    by_name=dict(zip(names,world))
    arm=bpy.data.objects.new(names[0],bpy.data.armatures.new('CaptureNativeHuman'));bpy.context.collection.objects.link(arm);bpy.context.view_layer.objects.active=arm;arm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    for i,name in enumerate(names[1:],1):
        bone=arm.data.edit_bones.new(name);bone.length=3;bone.matrix=world[i]
        if parents[i]>0:bone.parent=arm.data.edit_bones[names[parents[i]]]
    bpy.ops.object.mode_set(mode='OBJECT')
    def point(points,key):return sum((points[i] for i in key),Vector())/len(key) if isinstance(key,tuple) else points[key]
    def frame(left,right,up):
        lateral=(right-left).normalized();up=up-lateral*up.dot(lateral)
        if lateral.length<.5 or up.length<1e-5:raise ValueError('Cannot infer a stable body frame')
        up.normalize();forward=up.cross(lateral).normalized();return Matrix((lateral,forward,up)).transposed()
    def body(points):
        hips=point(points,(23,24));shoulders=point(points,(11,12));return frame(points[23],points[24],shoulders-hips)
    first=[Vector(p) for p in data['frames'][0]['landmarks']]
    target_frame=frame(by_name['LLeg_Thigh'].translation,by_name['RLeg_Thigh'].translation,by_name['Chest'].translation-by_name['COM'].translation)
    align=target_frame@body(first).inverted()
    scales=[]
    for prefix,start,end in [('LLeg_',23,25),('LLeg_',25,27),('RLeg_',24,26),('RLeg_',26,28)]:
        a,b=('Thigh','Calf') if start in (23,24) else ('Calf','Foot');distance=(first[end]-first[start]).length
        if distance>1e-5:scales.append((by_name[prefix+b].translation-by_name[prefix+a].translation).length/distance)
    import statistics
    scale=statistics.median(scales);ground=point(first,(23,24)).z-min(first[j].z for j in (27,28,31,32))
    scene=bpy.context.scene;scene.render.fps=data['fps'];scene.frame_start=1;scene.frame_end=len(data['frames']);maximum_angle=0
    for index,sample in enumerate(data['frames']):
        scene.frame_set(index+1);points=[Vector(p) for p in sample['landmarks']];rotations={}
        for name,endpoint,start,end in BONES:
            desired=align@(point(points,end)-point(points,start));reference=by_name[endpoint].translation-by_name[name].translation
            if desired.length<1e-5:raise ValueError('Coincident tracked joints for '+name)
            q=reference.rotation_difference(desired);rotations[name]=q@by_name[name].to_quaternion();maximum_angle=max(maximum_angle,q.angle)
        body_rotation=(align@body(points)@target_frame.inverted()).to_quaternion()
        for name in ('COM','Pelvis'):rotations[name]=body_rotation@by_name[name].to_quaternion()
        cache={0:world[0]};arm.matrix_world=world[0];arm.rotation_mode='QUATERNION'
        for channel in ('location','rotation_quaternion','scale'):arm.keyframe_insert(channel,frame=index+1)
        for i,name in enumerate(names[1:],1):
            m=cache[parents[i]]@local[i]
            if name in rotations:m=Matrix.LocRotScale(m.translation,rotations[name],m.to_scale())
            if name=='COM':m.translation.z=ground*scale
            pb=arm.pose.bones[name];pb.rotation_mode='QUATERNION';pb.matrix_basis=local[i].inverted()@cache[parents[i]].inverted()@m;cache[i]=m
            for channel in ('location','rotation_quaternion','scale'):pb.keyframe_insert(channel,frame=index+1)
    scene.frame_set(1);bpy.ops.export_scene.fbx(filepath=str(Path(output).resolve()),use_selection=True,object_types={'ARMATURE'},add_leaf_bones=False,armature_nodetype='ROOT',
        bake_anim_use_all_bones=True,bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,bake_anim_simplify_factor=0)
    report={'profile':'human_third','bone_count':len(names),'frames':scene.frame_end,'fps':data['fps'],'translation_scale_units_per_m':scale,'max_rotation_delta_rad':maximum_angle,
        'bind_pose':'Actual native reference skeleton; never inferred from the first animated pose','limitations':['No measured global translation','Finger articulation remains at reference','Twist is not fully observable from one camera']}
    Path(output).with_suffix('.rig.json').write_text(json.dumps(report,indent=2));return report

if __name__=='__main__':
    args=sys.argv[sys.argv.index('--')+1:];print(json.dumps(build(*args)))
