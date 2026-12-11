"""Rebake a decoded vanilla clip through FBX/HCT without rewriting its HKX."""
from pathlib import Path
import argparse,json,math,sys
import bpy
from mathutils import Matrix,Vector,Quaternion
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
from pipeline import profile_data
from validate_hkx import load_reader
from root_motion import read_root_motion
from hkx_annotations import read_annotations

def build(source,output,profile_name='human_third'):
    source=Path(source);output=Path(output);profile=profile_data(profile_name);animation=load_reader().load_fo4_animation(source)
    if animation.track_to_bone_indices!=list(range(len(profile['bones']))) or animation.blend_hint!=0:
        raise ValueError('Native rebake requires a complete non-additive skeleton')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    def matrix(t,q,s):return Matrix.LocRotScale(Vector(t),Quaternion((q[3],*q[:3])),Vector(s))
    local=[];world=[];names=profile['bones'];parents=profile['parents']
    for i,p in enumerate(profile['reference_pose']):
        m=matrix(p['translation'],p['rotation'],p['scale']);local.append(m);world.append(world[parents[i]]@m if parents[i]>=0 else m)
    arm=bpy.data.objects.new(names[0],bpy.data.armatures.new('NativeClipRig'));bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active=arm;arm.select_set(True);bpy.ops.object.mode_set(mode='EDIT')
    for i,n in enumerate(names[1:],1):
        bone=arm.data.edit_bones.new(n);bone.length=3;bone.matrix=world[i]
        if parents[i]>0:bone.parent=arm.data.edit_bones[names[parents[i]]]
    bpy.ops.object.mode_set(mode='OBJECT');arm.rotation_mode='QUATERNION';motion=read_root_motion(source)
    scene=bpy.context.scene;scene.render.fps=round(1/animation.frame_duration);scene.frame_start=1;scene.frame_end=animation.num_frames
    for sample in range(animation.num_frames):
        scene.frame_set(sample+1);root=animation.tracks[0];root_matrix=matrix(root.translations[sample],root.rotations[sample],root.scales[sample])
        if motion['present']:
            values=motion['samples'];position=sample*(len(values)-1)/max(1,animation.num_frames-1);lo=int(position);hi=min(lo+1,len(values)-1);u=position-lo
            t=[a+(b-a)*u for a,b in zip(values[lo],values[hi])]
            root_matrix=Matrix.Translation(Vector(t[:3]))@Matrix.Rotation(t[3],4,'Z')@root_matrix
        arm.matrix_world=root_matrix
        for channel in ('location','rotation_quaternion','scale'):arm.keyframe_insert(channel,frame=sample+1)
        for i,n in enumerate(names[1:],1):
            track=animation.tracks[i];pb=arm.pose.bones[n];pb.rotation_mode='QUATERNION'
            pb.matrix_basis=local[i].inverted()@matrix(track.translations[sample],track.rotations[sample],track.scales[sample])
            for channel in ('location','rotation_quaternion','scale'):pb.keyframe_insert(channel,frame=sample+1)
    scene.frame_set(1);output.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.export_scene.fbx(filepath=str(output),use_selection=True,object_types={'ARMATURE'},add_leaf_bones=False,armature_nodetype='ROOT',
        bake_anim_use_all_bones=True,bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,bake_anim_simplify_factor=0)
    annotations=[{'time':e['time'],'text':e['text']} for e in read_annotations(source) if e.get('track',0)==0]
    output.with_suffix('.annotations.json').write_text(json.dumps({'annotations':annotations},indent=2))
    return {'fbx':str(output),'events':len(annotations)}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('output');a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);print(json.dumps(build(a.source,a.output)))
