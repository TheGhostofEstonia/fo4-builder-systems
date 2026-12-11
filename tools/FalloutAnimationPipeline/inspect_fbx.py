"""Read-only FBX animation inspection using Blender; no source file is saved.
blender --background --factory-startup --python inspect_fbx.py -- --input FILE --output REPORT.json
"""
import argparse,sys,json,math,pathlib,bpy

def finite(values):return all(math.isfinite(float(x)) for x in values)
def matrix_rows(matrix):return [[float(v) for v in row] for row in matrix]

def fcurves(obj):
    data=obj.animation_data;action=data.action if data else None
    if action is None:return []
    try:
        from bpy_extras.anim_utils import action_get_channelbag_for_slot
        bag=action_get_channelbag_for_slot(action,data.action_slot);return list(bag.fcurves) if bag else []
    except ImportError:return list(action.fcurves)

def compensate_importer_timing(scene,start,end):
    """FBXImporter keeps only the first N frames of an N-interval take, and HCT spreads
    them over the whole take: the final pose is lost and the clip runs 1/N slow.
    Resample so those N frames hold the source poses at N evenly spaced times from
    start to end; the importer then drops only the repeated final key."""
    count=end-start
    if count<2:raise ValueError('Animation needs at least three frames')
    times=[start+j*count/(count-1) for j in range(count)]+[end]
    for obj in scene.objects:
        for curve in fcurves(obj):
            values=[curve.evaluate(t) for t in times];points=curve.keyframe_points
            points.clear();points.add(len(values))
            for frame,(point,value) in enumerate(zip(points,values),start):
                point.co=(frame,value);point.interpolation='LINEAR'
            curve.update()
    return dict(mode='importer-compensated',source_frames=count+1,hkx_samples=count,
                note='Samples span the exact source duration and include the final pose; spacing is duration/(samples-1).')

def heading(matrix):
    forward=matrix.to_3x3().col[1];return math.atan2(-forward.x,forward.y)

def motion_summary(arm,scene,start,end,root_name):
    """World-space travel of the game Root and of top-level bones, for motion-mode suggestions."""
    heads=[arm.matrix_world@b.head_local for b in arm.data.bones]
    height=max((h.z for h in heads),default=0)-min((h.z for h in heads),default=0)
    def root_matrix():
        pb=next((p for p in arm.pose.bones if p.name==root_name and p.parent is None),None)
        return arm.matrix_world@pb.matrix if pb else arm.matrix_world.copy()
    scene.frame_set(start);first=root_matrix();tops={b.name:(arm.matrix_world@b.matrix).translation.copy() for b in arm.pose.bones if b.parent is None and b.name!=root_name}
    scene.frame_set(end);last=root_matrix()
    travel=last.translation-first.translation;yaw=heading(last)-heading(first)
    yaw=(yaw+math.pi)%math.tau-math.pi
    bones={}
    for b in arm.pose.bones:
        if b.name in tops:
            delta=(arm.matrix_world@b.matrix).translation-tops[b.name];bones[b.name]=dict(horizontal=math.hypot(delta.x,delta.y),vertical=delta.z)
    return dict(rig_height=height,root=dict(horizontal=math.hypot(travel.x,travel.y),vertical=travel.z,yaw_degrees=math.degrees(yaw)),top_bones=bones)

def inspect(path, prepared=None, allow_root_motion=False, root_name='Root', compensate=True):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(path),use_anim=True,automatic_bone_orientation=False,ignore_leaf_bones=False)
    scene=bpy.context.scene;fps=scene.render.fps/scene.render.fps_base
    report=dict(input=str(path),blender_version=bpy.app.version_string,fps=fps,unit_scale=scene.unit_settings.scale_length,frame_start=scene.frame_start,frame_end=scene.frame_end,armatures=[],actions=[],warnings=[],errors=[],limitations=['FBX import changes coordinate representation; compare local/rest transforms through a canonical export rig, not raw component equality.','Motion sampling uses each armature active action; additional action/slot combinations are listed but not sampled.','This report does not retarget arbitrary skeletons or verify animation behavior in-game.'])
    for action in bpy.data.actions:
        start,end=[float(v) for v in action.frame_range]
        report['actions'].append(dict(name=action.name,frame_start=start,frame_end=end,duration_seconds=(end-start)/fps,slots=[dict(identifier=s.identifier,target_id_type=s.target_id_type) for s in action.slots]))
    for arm in (x for x in bpy.data.objects if x.type=='ARMATURE'):
        active=arm.animation_data.action if arm.animation_data else None
        rows=[]
        for index,bone in enumerate(arm.data.bones):
            local=bone.parent.matrix_local.inverted_safe() @ bone.matrix_local if bone.parent else bone.matrix_local
            rows.append(dict(index=index,name=bone.name,parent=bone.parent.name if bone.parent else None,parent_index=arm.data.bones.find(bone.parent.name) if bone.parent else -1,use_deform=bone.use_deform,rest_local=matrix_rows(local),rest_scale=list(local.to_scale()),finite=finite(v for row in local for v in row)))
        roots=[bone.name for bone in arm.data.bones if bone.parent is None]
        record=dict(name=arm.name,active_action=active.name if active else None,bone_count=len(rows),roots=roots,object_scale=list(arm.scale),object_matrix_world=matrix_rows(arm.matrix_world),bones=rows,sampling={})
        if active:
            start,end=[int(v) for v in active.frame_range]
            samples={name:[] for name in roots};object_positions=[];object_matrices=[];true_root_matrices=[];nonfinite=[];scaled=[]
            for frame in range(start,end+1):
                scene.frame_set(frame);deps=bpy.context.evaluated_depsgraph_get();deps.update();ev=arm.evaluated_get(deps)
                object_positions.append(list(ev.matrix_world.translation));object_matrices.append(matrix_rows(ev.matrix_world))
                root_pb=next((pb for pb in ev.pose.bones if pb.name==root_name and pb.parent is None),None)
                true_root_matrices.append(matrix_rows(root_pb.matrix) if root_pb else matrix_rows(ev.matrix_world))
                for name in roots:samples[name].append(list(ev.pose.bones[name].matrix.translation))
                for pb in ev.pose.bones:
                    mat=pb.parent.matrix.inverted_safe() @ pb.matrix if pb.parent else pb.matrix
                    if not finite(v for row in mat for v in row):nonfinite.append(dict(frame=frame,bone=pb.name))
                    if any(abs(v-1.0)>1e-4 for v in mat.to_scale()):scaled.append(dict(frame=frame,bone=pb.name,scale=list(mat.to_scale())))
            def motion(seq):
                initial=seq[0]
                return dict(start=initial,end=seq[-1],max_displacement=max(math.dist(initial,x) for x in seq),ranges=[max(x[i] for x in seq)-min(x[i] for x in seq) for i in range(3)])
            record['sampling']=dict(start=start,end=end,frames=end-start+1,top_bone_motion={n:motion(s) for n,s in samples.items()},object_motion=motion(object_positions),object_transform_max_delta=max(abs(m[r][c]-object_matrices[0][r][c]) for m in object_matrices for r in range(4) for c in range(4)),root_transform_max_delta=max(abs(m[r][c]-true_root_matrices[0][r][c]) for m in true_root_matrices for r in range(4) for c in range(4)),nonfinite=nonfinite[:100],nonfinite_count=len(nonfinite),nonunit_scale=scaled[:100],nonunit_scale_count=len(scaled))
            if end>start:record['motion_summary']=motion_summary(arm,scene,start,end,root_name)
        promoted=arm.name==root_name and not any(b['name']==root_name for b in rows)
        record['armature_object_is_root']=promoted
        record['canonical_bones']=([dict(name=arm.name,parent=None)]+[dict(name=b['name'],parent=b['parent'] or arm.name) for b in rows]) if promoted else [dict(name=b['name'],parent=b['parent']) for b in rows]
        report['armatures'].append(record)
    if len(report['armatures'])!=1:report['errors'].append('Expected exactly one armature; found '+str(len(report['armatures'])))
    if len(report['actions'])!=1:report['errors'].append('Expected exactly one animation take/action; found '+str(len(report['actions'])))
    for arm in report['armatures']:
        if len(arm['roots'])!=1 and not arm['armature_object_is_root']:report['warnings'].append(arm['name']+': multiple bone roots; canonical skeleton projection is required')
        sampling=arm['sampling']
        if sampling.get('nonfinite_count',0):report['errors'].append(arm['name']+': nonfinite evaluated transforms')
        if sampling.get('nonunit_scale_count',0):report['errors'].append(arm['name']+': animated/rest bone scale differs from one')
        if not allow_root_motion and (sampling.get('object_transform_max_delta',0)>1e-4 or sampling.get('root_transform_max_delta',0)>1e-4):report['errors'].append(arm['name']+': the Root moves or turns, which in_place mode does not allow. Use motion planar (travel + turning), full (also vertical) or auto')
        if not arm['active_action']:report['errors'].append(arm['name']+': no active animation action')
        if sampling and sampling['end']<=sampling['start']:report['errors'].append(arm['name']+': zero duration animation')
    if prepared and not report['errors']:
        arm=next(x for x in bpy.data.objects if x.type=='ARMATURE')
        bpy.ops.object.select_all(action='DESELECT');arm.select_set(True);bpy.context.view_layer.objects.active=arm
        action=arm.animation_data.action
        scene.frame_start=math.floor(action.frame_range[0]);scene.frame_end=math.ceil(action.frame_range[1])
        report['timing']=compensate_importer_timing(scene,scene.frame_start,scene.frame_end) if compensate else dict(mode='legacy')
        scene.frame_set(scene.frame_start)
        bpy.ops.export_scene.fbx(filepath=str(prepared),use_selection=True,object_types={'ARMATURE'},add_leaf_bones=False,armature_nodetype='ROOT',use_armature_deform_only=False,bake_anim=True,bake_anim_use_all_bones=True,bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,bake_anim_force_startend_keying=True,bake_anim_step=1.0,bake_anim_simplify_factor=0.0)
        report['prepared_fbx']=str(prepared)
    return report

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--input',required=True);parser.add_argument('--output',required=True);parser.add_argument('--prepared')
    parser.add_argument('--allow-root-motion',action='store_true')
    parser.add_argument('--root-name',default='Root')
    parser.add_argument('--legacy-timing',action='store_true',help='Export the prepared FBX without FBXImporter frame compensation')
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    try:result=inspect(pathlib.Path(args.input).resolve(),pathlib.Path(args.prepared).resolve() if args.prepared else None,args.allow_root_motion,args.root_name,not args.legacy_timing)
    except Exception as exc:result=dict(input=str(pathlib.Path(args.input).resolve()),armatures=[],actions=[],fps=None,warnings=[],errors=[str(exc)])
    out=pathlib.Path(args.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(dict(errors=result['errors'],warnings=result['warnings'],output=str(out),fps=result['fps'],actions=result['actions'],armatures=[dict(name=a['name'],bone_count=a['bone_count'],roots=a['roots'],active_action=a['active_action'],sampling=a['sampling']) for a in result['armatures']]),indent=2))
    if result['errors']:raise SystemExit(1)
if __name__=='__main__':main()
