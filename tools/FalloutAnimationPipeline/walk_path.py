"""Bake a native human gait along an open path, then convert with HCT.

Uses the user's installed walking cycle; does not distribute game animation data.
"""
from pathlib import Path
import argparse,bisect,json,math,subprocess

def route_samples(points,corner_radius=.6,spacing=.04):
    points=[tuple(map(float,p)) for p in points]
    if len(points)<2 or any(len(p)!=2 or not all(map(math.isfinite,p)) for p in points):raise ValueError('Path needs at least two finite XY points in meters')
    if points[0]!=(0.,0.):raise ValueError('Path must start at [0, 0]')
    if not math.isfinite(corner_radius) or corner_radius<=0 or not math.isfinite(spacing) or spacing<=0:raise ValueError('Corner radius and sample spacing must be positive')
    lengths=[math.dist(a,b) for a,b in zip(points,points[1:])]
    if min(lengths)<.01:raise ValueError('Consecutive path points must be distinct')
    result=[points[0]]
    def segment(end):
        start=result[-1];count=max(1,math.ceil(math.dist(start,end)/spacing))
        result.extend(tuple(a+(b-a)*i/count for a,b in zip(start,end)) for i in range(1,count+1))
    for i,vertex in enumerate(points[1:-1],1):
        before,after=points[i-1],points[i+1];radius=min(corner_radius,lengths[i-1]*.35,lengths[i]*.35)
        entry=tuple(v+(b-v)*radius/lengths[i-1] for v,b in zip(vertex,before))
        leave=tuple(v+(a-v)*radius/lengths[i] for v,a in zip(vertex,after))
        segment(entry);count=max(2,math.ceil(2*radius/spacing))
        for j in range(1,count+1):
            u=j/count;result.append(tuple((1-u)**2*a+2*u*(1-u)*v+u*u*b for a,v,b in zip(entry,vertex,leave)))
    segment(points[-1]);distances=[0.]
    for a,b in zip(result,result[1:]):distances.append(distances[-1]+math.dist(a,b))
    return result,distances

def trajectory(config):
    speed=float(config.get('speed_m_s',1.3));fps=int(config.get('fps',30));units=float(config.get('units_per_meter',70))
    if not math.isfinite(speed) or speed<=0 or not math.isfinite(units) or units<=0 or not 15<=fps<=120:raise ValueError('Use positive speed/scale and 15 to 120 FPS')
    points,distances=route_samples(config['points_m'],float(config.get('corner_radius_m',.6)));length=distances[-1]
    ramp=min(.6,length/speed/2);duration=length/speed+ramp;frames=math.ceil(duration*fps)
    def ramp_distance(t):
        u=t/ramp;return speed*ramp*(u**3-.5*u**4)
    samples=[];previous_yaw=0
    for i in range(frames+1):
        t=min(duration,i/fps)
        distance=ramp_distance(t) if t<ramp else length-ramp_distance(duration-t) if t>duration-ramp else speed*(t-ramp/2)
        index=min(len(points)-2,max(0,bisect.bisect_right(distances,distance)-1))
        a,b=points[index:index+2];u=(distance-distances[index])/max(1e-9,distances[index+1]-distances[index])
        x,y=(a[k]+(b[k]-a[k])*u for k in range(2));yaw=math.atan2(-(b[0]-a[0]),b[1]-a[1])
        while yaw-previous_yaw>math.pi:yaw-=math.tau
        while yaw-previous_yaw<-math.pi:yaw+=math.tau
        previous_yaw=yaw;weight=min(1,t/ramp,(duration-t)/ramp);weight=weight*weight*(3-2*weight)
        samples.append({'time':i/fps,'point':[x*units,y*units,0],'yaw':yaw,'distance':distance*units,'gait_weight':max(0,weight)})
    return {'fps':fps,'duration':frames/fps,'distance_units':length*units,'samples':samples}

def build(config_path):
    from pipeline import ROOT,load_config,game_directory,profile_data,convert
    from ba2_assets import extract
    from validate_hkx import load_reader
    from root_motion import read_root_motion
    from installation import digest,write
    path=Path(config_path).resolve();config=json.loads(path.read_text());output=(path.parent/config.get('output','../examples/PathWalk')).resolve();output.mkdir(parents=True,exist_ok=True)
    data=trajectory(config);tools=load_config();reader=load_reader();profile=profile_data('human_third')
    gait_path=extract(game_directory()/'Data/Fallout4 - Animations.ba2','meshes/actors/character/animations/mt/neutral/walkforward.hkx',output/'source/WalkForward.hkx')
    gait=reader.load_fo4_animation(gait_path);neutral=reader.load_fo4_animation(ROOT/'exports/SubgraphNeutralHCT.hkx')
    if gait.track_to_bone_indices!=list(range(len(profile['bones']))) or gait.blend_hint!=0:raise ValueError('Walking source is not the complete native human skeleton')
    motion=read_root_motion(gait_path);cycle_distance=motion['path_length']
    if cycle_distance<=0:raise ValueError('Walking source has no measurable stride distance')
    def tracks(animation):return [{'t':t.translations,'q':t.rotations,'s':t.scales} for t in animation.tracks]
    payload={**data,'profile':profile,'gait':tracks(gait),'neutral':tracks(neutral),'gait_frames':gait.num_frames,'cycle_distance':cycle_distance,'output':str(output)}
    write(output/'bake-input.json',json.dumps(payload).encode())
    result=subprocess.run([tools['blender'],'--background','--factory-startup','--python-exit-code','1','--python',str(ROOT/'blender_walk_path.py'),'--',str(output/'bake-input.json')],capture_output=True,text=True,timeout=180)
    (output/'blender.log').write_text(result.stdout+'\n'+result.stderr)
    if result.returncode:raise RuntimeError('Path bake failed: '+str(output/'blender.log'))
    receipt=convert(output/'PathWalk.fbx',output/'PathWalk.hkx',motion='planar',retarget=True,overwrite=True)
    report={'source_project':str(path),'source_gait':str(gait_path),'source_gait_sha256':digest(gait_path),'blend':str(output/'PathWalk.blend'),'fbx':str(output/'PathWalk.fbx'),'hkx':str(output/'PathWalk.hkx'),'authored_duration':data['duration'],'authored_path_length_units':data['distance_units'],'expected_endpoint':data['samples'][-1]['point'],'root_motion':receipt['root_motion'],'gameplay_verified':False}
    write(output/'path-walk-report.json',json.dumps(report,indent=2).encode());return report

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('project',type=Path);args=parser.parse_args();print(json.dumps(build(args.project),indent=2))
