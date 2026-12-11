"""Bounded, recoverable game probe using a generated CK sandbox."""
from pathlib import Path
import argparse,json,math,shutil,threading
from behavior_pipeline import GAME,safe_relative
from behavior_registration import checked_plan
from installation import digest,write
import test_session

def automatic_returns(lines,build):
    prefix='FAPBehaviorProbe['+build['id']+']: ';request=None;seen=False;completed=[]
    for line in lines:
        if not line.startswith(prefix):continue
        event=line[len(prefix):]
        if event.startswith('REQUEST '):
            request=next((s for s in build['states'] if s['event']==event[8:]),None);seen=False
        elif request and event=='ENTERED '+request['entered_event']:seen=True
        elif request and seen and request.get('return_to'):
            target=next(s for s in build['states'] if s['name']==request['return_to'])
            if event=='ENTERED '+target['entered_event'] and request['name'] not in completed:completed.append(request['name'])
    expected=[s['name'] for s in build['states'] if s.get('return_to')]
    return {'completed_one_shots':completed,'missing_automatic_returns':[n for n in expected if n not in completed],
        'automatic_returns_verified':all(n in completed for n in expected)}

def path_evidence(text,build):
    """Compare measured travel/turns to the authored motion and two resets."""
    expected=[s for s in build['states'] if s.get('reset_actor')]
    if not expected:return {'required':False,'verified':True,'cycles':[]}
    home=None;points=[];pending=None;cycles=[]
    for line in text.splitlines():
        at=line.find('FAP_PATH_')
        if at<0:continue
        parts=line[at:].split('|')
        if len(parts)!=6 or parts[1]!=build['id']:continue
        try:pose=list(map(float,parts[2:]))
        except ValueError:continue
        if not all(map(math.isfinite,pose)):continue
        kind=parts[0]
        if kind=='FAP_PATH_HOME':home=pose;points=[pose]
        elif home and kind=='FAP_PATH_SAMPLE':points.append(pose)
        elif home and kind=='FAP_PATH_END':pending=pose;points.append(pose)
        elif home and kind=='FAP_PATH_RESET' and pending:
            deltas=[(b[3]-a[3]+180)%360-180 for a,b in zip(points,points[1:])]
            reference=expected[0].get('motion_reference',{});offset=reference.get('displacement',[0,0,0]);yaw=math.radians(home[3])
            target=[home[0]+offset[0]*math.cos(yaw)+offset[1]*math.sin(yaw),home[1]-offset[0]*math.sin(yaw)+offset[1]*math.cos(yaw),home[2]+offset[2]]
            cycle={'distance_from_start':math.dist(home[:2],pending[:2]),'path_length_units':sum(math.dist(a[:2],b[:2]) for a,b in zip(points,points[1:])),
                'positive_turn_degrees':sum(max(0,d) for d in deltas),'negative_turn_degrees':-sum(min(0,d) for d in deltas),
                'endpoint_error_units':math.dist(pending[:2],target[:2]),'reset_error_units':math.dist(pose[:3],home[:3]),
                'reset_yaw_error_degrees':abs((pose[3]-home[3]+180)%360-180),'sample_count':len(points)}
            length=reference.get('path_length',math.dist([0,0,0],offset))
            authored_turns=reference.get('turn_magnitudes_degrees',[0,0]);measured_turns=sorted([cycle['positive_turn_degrees'],cycle['negative_turn_degrees']])
            cycle['verified']=cycle['path_length_units']>=length*.7 and cycle['endpoint_error_units']<max(2,min(75,length*.1+1)) and all(a+2>=b*.65 for a,b in zip(measured_turns,authored_turns)) and cycle['reset_error_units']<2 and cycle['reset_yaw_error_degrees']<2
            cycles.append(cycle);points=[pose];pending=None
    return {'required':True,'verified':len(cycles)>=2 and all(c['verified'] for c in cycles),'cycles':cycles,
        'note':'Measured travel and turn magnitudes compared with the authored motion; reset tolerance 2 units/degrees; two complete cycles required. Does not certify foot contact or collision.'}

def run(metadata_path,seconds=75,stop=None,emit=print,debug=False):
    path=Path(metadata_path).resolve();metadata=json.loads(path.read_text());plan,build=checked_plan(metadata['plan'])
    if metadata.get('exit_code')!=0:raise ValueError('Run CK generation successfully before the game probe')
    if digest(metadata['plan'])!=metadata['plan_sha256']:raise ValueError('Test plan changed since CK generation')
    sandbox=Path(metadata['work']).resolve()
    from behavior_ck import sandbox_root,archive_preflight
    if sandbox!=path.parent or not sandbox.is_relative_to(sandbox_root(build).resolve()):raise ValueError('Expected this project\'s isolated CK directory')
    archive_preflight()
    if not 15<=seconds<=600:raise ValueError('Probe duration must be 15 to 600 seconds')
    from behavior_cache import checked_sandbox
    if not checked_sandbox(metadata,plan,build):raise ValueError('Sandbox plugin, script or assets changed; run Build & check again')
    for relative,sha in build['files'].items():
        if digest(sandbox/'Data'/safe_relative(relative))!=sha:raise ValueError('Sandbox behavior changed')
    for relative,info in metadata['outputs'].items():
        if digest(sandbox/'Data'/safe_relative(relative))!=info['sha256']:raise ValueError('Sandbox metadata changed')
    for name in ('Fallout4.exe','Fallout4_Default.ini'):shutil.copyfile(GAME/name,sandbox/name)
    for name in ('FAPLabNPC.pex','FAPLabDancer.pex'):
        source=GAME/'Data/Scripts'/name
        if source.exists():shutil.copyfile(source,sandbox/'Data/Scripts'/name)
    stop=stop or threading.Event();timer=threading.Timer(seconds,stop.set);timer.start()
    factory=None
    if debug:
        from windows_debug import Process
        factory=lambda *a,**kw:Process(*a,log=sandbox/'native-exceptions.json',**kw)
    try:session=test_session.run(plan['cell'],[Path(plan['plugin']).name],stop,emit,game=sandbox,process_factory=factory)
    finally:timer.cancel()
    evidence=json.loads((Path(session['journal']).parent/'evidence.json').read_text())
    logfile=Path(session['settings'])/'Logs/Script/Papyrus.0.log'
    if logfile.exists() and logfile.stat().st_mtime>=session['started']:shutil.copyfile(logfile,sandbox/'runtime-papyrus.log')
    lines=evidence.get('subgraph_events',[]);tag='FAPBehaviorProbe['+plan['id']+']: ENTERED '
    entered=[s['name'] for s in build['states'] if any(tag+s['entered_event'] in line for line in lines)]
    played=[s['name'] for s in build['states'] if s.get('clip_event') and any(tag+s['clip_event'] in line for line in lines)]
    progressed=[s['name'] for s in build['states'] if s.get('progress_event') and any(tag+s['progress_event'] in line for line in lines)]
    result={'metadata':str(path),'metadata_sha256':digest(path),'plan_sha256':digest(metadata['plan']),'session':session['journal'],'profile_restored':session['state']=='restored',
        'exit_code':session['exit_code'],'stopped_at_limit_or_requested':stop.is_set(),'entered_states':entered,
        'missing_states':[s['name'] for s in build['states'] if s['name'] not in entered],
        'state_transitions_verified':len(entered)==len(build['states']),'gameplay_verified':False,
        'clip_playback_observed':played,'all_clips_observed':len(played)==len(build['states']),
        'clip_clock_observed':progressed,'all_clip_clocks_observed':len(progressed)==len(build['states']),
        'events':lines,'note':'State-entry notifications verify graph activation, not rendered pose quality, collision or production AI behavior.'}
    result.update(automatic_returns(lines,build))
    text=logfile.read_text(errors='replace') if logfile.exists() and logfile.stat().st_mtime>=session['started'] else ''
    result['path_evidence']=path_evidence(text,build)
    write(sandbox/'runtime-probe.json',json.dumps(result,indent=2).encode());return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('metadata',type=Path);parser.add_argument('--seconds',type=int,default=75)
    args=parser.parse_args();print(json.dumps(run(args.metadata,args.seconds),indent=2))
