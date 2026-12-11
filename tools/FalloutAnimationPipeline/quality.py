"""Decoded pose diagnostics. Contact/collision results are review candidates, not anatomy guarantees."""
from pathlib import Path
import json,math
from pipeline import profile_data,load_config
from validate_hkx import load_reader
from skeleton_pose import world_positions
from root_motion import read_root_motion

def analyze(source,profile='human_third',loop=False):
    source=Path(source);skeleton=profile_data(profile)
    from validate_hkx import validate
    reader=load_config()['pynifly_reader']
    check=validate(source,skeleton['bones'],skeleton_name=skeleton['bones'][0],reader_path=reader)
    if not check['valid']:raise ValueError('; '.join(check['errors']))
    animation=load_reader(reader).load_fo4_animation(source)
    if animation.num_frames<2 or animation.frame_duration<=0:raise ValueError('Diagnostics need at least two frames and positive frame duration')
    if len(animation.tracks)!=len(skeleton['bones']):raise ValueError('Animation track count does not match the selected profile')
    names=skeleton['bones'];frames=[world_positions(animation,skeleton['parents'],i) for i in range(animation.num_frames)]
    warnings=[];metrics={};dt=animation.frame_duration
    motion=read_root_motion(source,reader_path=reader)
    world=frames
    if motion['present']:
        world=[];samples=motion['samples']
        for i,frame in enumerate(frames):
            position=i*(len(samples)-1)/max(1,len(frames)-1);lo=int(position);hi=min(lo+1,len(samples)-1);f=position-lo
            t=[a+(b-a)*f for a,b in zip(samples[lo],samples[hi])];c=math.cos(t[3]);sn=math.sin(t[3])
            world.append([[c*p[0]-sn*p[1]+t[0],sn*p[0]+c*p[1]+t[1],p[2]+t[2]] for p in frame])
    for name in ('LLeg_Foot','RLeg_Foot'):
        if name not in names:continue
        i=names.index(name);points=[f[i] for f in world];low=min(p[2] for p in points)
        candidates=[j for j in range(1,len(points)) if max(points[j][2],points[j-1][2])<low+1.5 and abs(points[j][2]-points[j-1][2])/dt<5]
        speed=max((math.dist(points[j][:2],points[j-1][:2])/dt for j in candidates),default=0)
        metrics[name]={'low_height_candidate_samples':len(candidates),'maximum_horizontal_speed_units_s':speed}
        if speed>12:warnings.append(name+': possible foot sliding near the lowest sampled height; inspect contact frames')
    joints=[n for n in ('Pelvis','Chest','HEAD','LArm_Hand','RArm_Hand','LLeg_Foot','RLeg_Foot') if n in names]
    seams={n:math.dist(frames[0][names.index(n)],frames[-1][names.index(n)]) for n in joints}
    metrics['loop_pose_seam_units']=seams
    if loop and max(seams.values(),default=0)>2:warnings.append('Loop poses differ by more than 2 game units; inspect the restart boundary')
    angles={}
    for name,track in zip(names,animation.tracks):
        first,last=track.rotations[0],track.rotations[-1]
        denominator=math.sqrt(sum(v*v for v in first)*sum(v*v for v in last))
        if denominator<1e-8:raise ValueError('Invalid zero-length quaternion: '+name)
        angles[name]=math.degrees(2*math.acos(min(1,abs(sum(a*b for a,b in zip(first,last)))/denominator)))
    metrics['loop_rotation_seam']={'maximum_degrees':max(angles.values(),default=0),'bones_above_5_degrees':{n:v for n,v in angles.items() if v>5}}
    if loop and max(angles.values(),default=0)>5:warnings.append('Loop rotations differ by more than 5 degrees; inspect wrist, finger and body orientations at restart')
    jump_frames=[]
    for name in joints:
        i=names.index(name);steps=[math.dist(a[i],b[i]) for a,b in zip(frames,frames[1:])]
        typical=sorted(steps)[int(.95*(len(steps)-1))] if steps else 0
        jump_frames.extend({'bone':name,'frame':j+2,'step_units':v} for j,v in enumerate(steps) if v>max(8,4*typical))
    if jump_frames:warnings.append('Large frame-to-frame pose jumps were found')
    intersections=[]
    if 'Chest' in names:
        for hand in ('LArm_Hand','RArm_Hand'):
            if hand in names:
                hits=[i+1 for i,f in enumerate(frames) if math.dist(f[names.index(hand)],f[names.index('Chest')])<8]
                if hits:intersections.append({'hand':hand,'frames':hits})
    if intersections:warnings.append('Wrist/chest proximity needs review; this is a coarse joint check, not mesh collision')
    result={'input':str(source.resolve()),'frames':animation.num_frames,'duration':animation.duration,'loop_expected':loop,
        'warnings':warnings,'metrics':metrics,'jump_frames':jump_frames,'proximity_candidates':intersections,
        'root_motion':{k:v for k,v in motion.items() if k!='samples'},
        'limitation':'Heuristic diagnostics do not establish natural movement, true ground contact or gameplay correctness'}
    source.with_suffix('.hkx.quality.json').write_text(json.dumps(result,indent=2));return result


def compare(before,after,profile='human_third',loop=False):
    """Measure changes without labelling a numerically different pose as better."""
    a=analyze(before,profile,loop);b=analyze(after,profile,loop)
    reader=load_reader(load_config()['pynifly_reader'])
    left=reader.load_fo4_animation(before);right=reader.load_fo4_animation(after)
    if left.num_frames!=right.num_frames or abs(left.duration-right.duration)>1e-4:
        raise ValueError('Comparison needs matching frame counts and duration')
    skeleton=profile_data(profile);names=skeleton['bones'];maximum={};angles={}
    for frame in range(left.num_frames):
        p=world_positions(left,skeleton['parents'],frame);q=world_positions(right,skeleton['parents'],frame)
        for name in ('Root','Pelvis','LArm_Hand','RArm_Hand','LLeg_Foot','RLeg_Foot'):
            if name in names:
                i=names.index(name);maximum[name]=max(maximum.get(name,0),math.dist(p[i],q[i]))
                x=left.tracks[i].rotations[frame];y=right.tracks[i].rotations[frame]
                norm=math.sqrt(sum(v*v for v in x)*sum(v*v for v in y))
                angle=math.degrees(2*math.acos(min(1,abs(sum(a*b for a,b in zip(x,y)))/max(norm,1e-12))))
                angles[name]=max(angles.get(name,0),angle)
    return {'before':str(Path(before).resolve()),'after':str(Path(after).resolve()),'frames':left.num_frames,
            'maximum_joint_change_units':maximum,
            'maximum_local_rotation_change_degrees':angles,
            'feet':{n:{'before':a['metrics'][n],'after':b['metrics'][n]} for n in ('LLeg_Foot','RLeg_Foot') if n in a['metrics']},
            'warnings_before':a['warnings'],'warnings_after':b['warnings'],
            'root_motion_before':a['root_motion'],'root_motion_after':b['root_motion'],
            'scope':'Decoded joint comparison; no automatic claim of visual quality or collision correctness'}
