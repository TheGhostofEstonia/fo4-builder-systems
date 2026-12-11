"""Bake optional foot contacts and local rotation offsets onto an isolated FBX."""
import argparse
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
from contact_correction import FEET,settings,plan,blend_weight


def solve_knee(hip,knee,ankle,target):
    """Two fixed-length segments; preserve the authored knee bend direction."""
    from mathutils import Vector
    a=(knee-hip).length;b=(ankle-knee).length;delta=target-hip;distance=delta.length
    if min(a,b,distance)<1e-6:raise ValueError('Degenerate leg geometry')
    if distance>a+b+1e-4 or distance<abs(a-b)+1e-4:
        raise ValueError('Foot target is outside leg reach; shorten contact or reduce drift')
    axis=delta.normalized();bend=knee-hip-axis*(knee-hip).dot(axis)
    if bend.length<1e-5:
        bend=axis.cross(Vector((0,1,0)))
        if bend.length<1e-5:bend=axis.cross(Vector((1,0,0)))
    along=(a*a-b*b+distance*distance)/(2*distance)
    return hip+axis*along+bend.normalized()*math.sqrt(max(0,a*a-along*along))


def correct(source,output,config_path,report_path):
    import bpy
    from mathutils import Matrix,Vector,Euler
    from installation import digest
    config=settings(json.loads(Path(config_path).read_text(encoding='utf-8-sig')))
    source,output=Path(source).resolve(),Path(output).resolve()
    if source==output:raise ValueError('Corrections require a separate output FBX')
    source_hash=digest(source)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(source),use_anim=True,automatic_bone_orientation=False)
    arms=[o for o in bpy.data.objects if o.type=='ARMATURE']
    if len(arms)!=1:raise ValueError('Contact correction requires one armature')
    arm=arms[0];action=arm.animation_data.action if arm.animation_data else None
    if action is None or len(bpy.data.actions)!=1:raise ValueError('Contact correction requires one Action')
    if any(p.constraints for p in arm.pose.bones):raise ValueError('Bake source constraints before contact correction')
    offsets=config.get('rotation_offsets_degrees',{})
    missing=set(offsets)-set(arm.pose.bones.keys())
    if missing:raise ValueError('Rotation-offset bones missing: '+', '.join(sorted(missing)))
    requested={c['bone'] for c in config.get('contacts',[])}
    if config['auto_feet']:requested.update(FEET)
    if not requested and not offsets:raise ValueError('Enable auto_feet, add contacts or supply rotation offsets')
    chains={}
    for foot in requested:
        prefix=foot.split('_')[0];names=(prefix+'_Thigh',prefix+'_Calf',foot)
        if any(n not in arm.pose.bones for n in names):raise ValueError('Missing humanoid leg chain: '+foot)
        if arm.pose.bones[names[2]].parent.name!=names[1] or arm.pose.bones[names[1]].parent.name!=names[0]:
            raise ValueError('Unsupported leg hierarchy: '+foot)
        chains[foot]=names
    scene=bpy.context.scene;start,end=map(round,action.frame_range);fps=scene.render.fps/scene.render.fps_base
    if end<=start:raise ValueError('Clip needs a positive duration')
    scene.frame_start,scene.frame_end=start,end
    samples=[];points={n:[] for n in requested}
    # Snapshot every authored frame first; inserting corrected keys must never
    # change later source samples through interpolation.
    for frame in range(start,end+1):
        scene.frame_set(frame);bpy.context.view_layer.update()
        if (arm.matrix_world.to_scale()-Vector((1,1,1))).length>.001:
            raise ValueError('Apply armature scale before contact correction')
        samples.append((arm.matrix_world.copy(),{p.name:p.matrix_basis.copy() for p in arm.pose.bones}))
        for n in points:points[n].append(tuple(arm.matrix_world@arm.pose.bones[n].matrix.translation))
    # Contact ranges are one-based samples relative to the clip, independent
    # from FBX import's frame offset (which can change on each round trip).
    segments=plan(points,fps,1,config)
    arm.animation_data.action=bpy.data.actions.new(action.name+'_ContactCorrected')
    metrics=[{**s,'before':[],'after':[]} for s in segments]
    maximum_reach_error=0.
    for index,(object_matrix,bases) in enumerate(samples):
        scene.frame_set(start+index);arm.matrix_world=object_matrix
        for pb in arm.pose.bones:pb.matrix_basis=bases[pb.name]
        bpy.context.view_layer.update()
        for metric in metrics:
            a,b=metric['start_index'],metric['end_index']
            weight=blend_weight(index,a,b,config['blend_frames'])
            if weight<=0:continue
            names=chains[metric['bone']];thigh,calf,foot=(arm.pose.bones[n] for n in names)
            inv=arm.matrix_world.inverted();anchor=Vector(metric['anchor'])
            current=arm.matrix_world@foot.matrix.translation;goal_world=current.lerp(anchor,weight);goal=inv@goal_world
            old_foot=foot.matrix.copy();hip=thigh.matrix.translation.copy();knee=calf.matrix.translation.copy();ankle=foot.matrix.translation.copy()
            solved=solve_knee(hip,knee,ankle,goal)
            matrix=thigh.matrix.copy();rotation=(knee-hip).rotation_difference(solved-hip)
            thigh.matrix=Matrix.Translation(hip)@rotation.to_matrix().to_4x4()@Matrix.Translation(-hip)@matrix
            bpy.context.view_layer.update()
            knee_now=calf.matrix.translation.copy();ankle_now=foot.matrix.translation.copy()
            rotation=(ankle_now-knee_now).rotation_difference(goal-knee_now)
            calf.matrix=Matrix.Translation(knee_now)@rotation.to_matrix().to_4x4()@Matrix.Translation(-knee_now)@calf.matrix
            bpy.context.view_layer.update()
            # Retain the authored foot orientation while solving its position.
            foot_matrix=foot.matrix.copy();foot_matrix=Matrix.LocRotScale(foot_matrix.translation,old_foot.to_quaternion(),old_foot.to_scale())
            foot.matrix=foot_matrix;bpy.context.view_layer.update()
            actual=arm.matrix_world@foot.matrix.translation
            maximum_reach_error=max(maximum_reach_error,(actual-goal_world).length)
            if weight>.999:
                metric['before'].append((current-anchor).length);metric['after'].append((actual-anchor).length)
        for name,degrees in offsets.items():
            pb=arm.pose.bones[name];matrix=pb.matrix_basis
            pb.matrix_basis=Matrix.LocRotScale(matrix.translation,matrix.to_quaternion()@Euler(tuple(math.radians(v) for v in degrees),'XYZ').to_quaternion(),matrix.to_scale())
        for pb in arm.pose.bones:
            pb.rotation_mode='QUATERNION';pb.keyframe_insert('location',frame=start+index)
            pb.keyframe_insert('rotation_quaternion',frame=start+index);pb.keyframe_insert('scale',frame=start+index)
        arm.rotation_mode='QUATERNION'
        for channel in ('location','rotation_quaternion','scale'):arm.keyframe_insert(channel,frame=start+index)
    if maximum_reach_error>.02:raise ValueError(f'Foot solver error {maximum_reach_error:.4f} units exceeds tolerance')
    for m in metrics:
        m['before_rms_units']=math.sqrt(sum(v*v for v in m['before'])/len(m['before'])) if m['before'] else None
        m['after_rms_units']=math.sqrt(sum(v*v for v in m['after'])/len(m['after'])) if m['after'] else None
        del m['before'];del m['after']
    bpy.ops.object.select_all(action='DESELECT');arm.select_set(True);bpy.context.view_layer.objects.active=arm
    scene.frame_set(start);output.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.export_scene.fbx(filepath=str(output),use_selection=True,object_types={'ARMATURE'},add_leaf_bones=False,
        armature_nodetype='ROOT',bake_anim_use_all_bones=True,bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,
        bake_anim_force_startend_keying=True,bake_anim_step=1.,bake_anim_simplify_factor=0.)
    if digest(source)!=source_hash:raise ValueError('Source changed during correction')
    report={'valid':True,'source':str(source),'source_sha256':source_hash,'output':str(output),'settings':config,
            'frames':len(samples),'fps':fps,'contacts':metrics,'maximum_solver_error_units':maximum_reach_error,
            'imported_start_frame':start,'contact_frame_origin':'one-based clip sample',
            'warnings':['No foot contacts detected; no foot corrections applied'] if config['auto_feet'] and not segments else [],
            'scope':'Offline humanoid foot locks and authored local rotation offsets; no mesh collision or runtime IK',
            'gameplay_verified':False}
    Path(report_path).write_text(json.dumps(report,indent=2));return report


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for field in ('input','output','settings','report'):parser.add_argument('--'+field,required=True)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    try:correct(args.input,args.output,args.settings,args.report)
    except Exception as error:
        Path(args.report).parent.mkdir(parents=True,exist_ok=True)
        Path(args.report).write_text(json.dumps({'valid':False,'error':str(error)},indent=2));raise
