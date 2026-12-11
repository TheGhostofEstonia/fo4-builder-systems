"""Compile saved locomotion, interaction and mechanism projects into real assets."""
from pathlib import Path
import argparse,json,math,re,subprocess
from installation import digest,write
from pipeline import ROOT,game_directory

def name(value):
    if not isinstance(value,str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,39}',value):raise ValueError('Use a short identifier beginning with a letter')
    return value

def scalar(value,minimum=0):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<minimum:raise ValueError('Expected a finite numeric value >= '+str(minimum))
    return float(value)

def compile_script(path,output):
    game=game_directory();base=game/'Data/Scripts/Source/Base'
    result=subprocess.run([str(game/'Papyrus Compiler/PapyrusCompiler.exe'),str(path),'-f=Institute_Papyrus_Flags.flg',
        '-i='+str(base),'-o='+str(output)],cwd=base,capture_output=True,text=True,timeout=120)
    write(output/'papyrus.log',(result.stdout+'\n'+result.stderr).encode())
    target=output/(path.stem+'.pex')
    if result.returncode or not target.is_file() or target.read_bytes()[:4]!=bytes.fromhex('dec057fa'):
        raise RuntimeError('Generated script failed compilation: '+str(output/'papyrus.log'))
    return target

ROLES={'Idle':'posea_idle1.hkx','Walk':'walkforward.hkx','Run':'runforward.hkx','TurnLeft':'turninplaceleft45.hkx','TurnRight':'turninplaceright45.hkx'}
EXTRA_ROLES={'Jog':'jogforward.hkx','Sprint':'sprintforward.hkx','StartWalk':'stand_to_walk.hkx','StopWalk':'walk_to_stand.hkx'}
RETURNS={'TurnLeft':'Idle','TurnRight':'Idle','StartWalk':'Walk','StopWalk':'Idle'}  # one-shot roles and the state each returns to
TIERS=('Walk','Jog','Run','Sprint');DEFAULT_GATES={'Walk':15,'Jog':150,'Run':250,'Sprint':400};MIN_SPEED=5.0
# Root yaw sign: vanilla turninplaceleft45 extracts +45 degrees, turninplaceright45 -45 degrees.
TURN_SIGN={'TurnLeft':1,'TurnRight':-1};MIN_TURN_DEGREES=10.0

def check_roles(clips):
    unknown=sorted(set(clips)-set(ROLES)-set(EXTRA_ROLES))
    if unknown:raise ValueError('Unknown locomotion role(s): '+', '.join(unknown)+'; roles are '+', '.join([*ROLES,*EXTRA_ROLES]))
    if not set(ROLES)<=set(clips):raise ValueError('Locomotion needs Idle, Walk, Run, TurnLeft and TurnRight clips')
    return clips

def clip_events(events,source_duration,target_duration):
    """Track-0 events of a source clip re-timed onto a converted clip (the retime creature.transfer_annotations uses)."""
    from hkx_annotations import retime
    return retime([e for e in events if e.get('track',0)==0],source_duration,target_duration)

def measure_motion(motion,duration=None):
    """Planar travel, speed (game units/s) and yaw (degrees, +left) of a clip from read_root_motion output."""
    present=bool(motion.get('present'));d=motion.get('displacement',[0,0,0]) if present else [0,0,0]
    duration=float(duration or motion.get('duration') or 0);travel=math.hypot(d[0],d[1])
    return {'duration_s':round(duration,4),'travel_units':round(travel,2),'speed_units_s':round(travel/duration,2) if duration>0 else 0.0,
            'yaw_degrees':round(float(motion.get('yaw_degrees',0)) if present else 0.0,2),'root_motion':present}

def measure(path):
    import hkx_annotations as notes
    from root_motion import read_root_motion
    try:
        result=measure_motion(read_root_motion(path),notes.duration(path));events=[e for e in notes.read_annotations(path) if e['track']==0]
        result.update(events=len(events),footsteps=sum(e['text'].startswith('Foot') for e in events))
    except Exception as error:result={**measure_motion({}),'events':0,'footsteps':0,'error':str(error)}
    return result

def clip_warnings(measured):
    """Problems visible in the clips' root motion and events; reported, never fatal."""
    warnings=[];speed=lambda r:measured[r]['speed_units_s']
    for role,m in measured.items():
        if m.get('error'):warnings.append(f'{role}: could not measure the clip ({m["error"]})')
    idle=measured.get('Idle')
    if idle and (idle['travel_units']>5 or abs(idle['yaw_degrees'])>5):warnings.append(f'Idle moves ({idle["travel_units"]} units, {idle["yaw_degrees"]} degrees); the actor drifts while standing')
    previous=None
    for role in (r for r in TIERS if r in measured):
        m=measured[role]
        if speed(role)<MIN_SPEED:warnings.append(f'{role} has no forward root motion ({m["travel_units"]} units over {m["duration_s"]} s); the actor slides or stands still')
        elif previous and speed(previous)>=MIN_SPEED and speed(role)<=speed(previous):warnings.append(f'{role} ({speed(role)} units/s) is not faster than {previous} ({speed(previous)} units/s)')
        if not m.get('footsteps'):warnings.append(f'{role} has no Foot* annotation events; the actor moves silently')
        previous=role
    for role,sign in TURN_SIGN.items():
        if role not in measured:continue
        yaw=measured[role]['yaw_degrees']
        if yaw*sign<0:warnings.append(f'{role} turns the wrong way ({yaw} degrees; root yaw should be {"positive" if sign>0 else "negative"} like vanilla turninplace{role[4:].lower()}45)')
        elif abs(yaw)<MIN_TURN_DEGREES:warnings.append(f'{role} barely turns ({yaw} degrees)')
    return warnings

def derive_thresholds(config,measured,hysteresis=5.0):
    """Speed gate per tier: project value, else derived from clip speeds, else default. Returns ({role:{value,source}}, warnings)."""
    gates={};warnings=[];previous=None;speed=lambda r:measured.get(r,{}).get('speed_units_s',0)
    for role in (r for r in TIERS if r in measured):
        key=role.lower()+'_threshold'
        if key in config:value,source=scalar(config[key],1),'project'
        elif role=='Walk' and speed(role)>=MIN_SPEED:value,source=round(.4*speed(role),1),'derived: 40% of Walk clip speed'
        elif role!='Walk' and speed(previous)>=MIN_SPEED and speed(role)>speed(previous):
            value,source=round((speed(previous)+speed(role))/2,1),f'derived: midpoint of {previous} and {role} clip speeds'
        else:value,source=float(DEFAULT_GATES[role]),'default'
        if previous and value<=gates[previous]['value']:
            if source=='project':raise ValueError(f'{key} ({value}) must exceed the {previous} gate ({gates[previous]["value"]}, {gates[previous]["source"]})')
            warnings.append(f'{role} gate {value} ({source}) did not exceed the {previous} gate; raised above it')
            value,source=gates[previous]['value']+max(1.0,2*hysteresis),source+', raised above '+previous
        gates[role]={'value':value,'source':source};previous=role
    return gates,warnings

def controller(script,interval,gates,turn,hysteresis,smoothing,hold,durations):
    """Papyrus timer controller: smoothed speed/yaw, hysteresis on every gate, minimum hold, one-shot return tracking.
    gates: {tier: {'value'}} in tier order; durations: {one-shot role: clip seconds}."""
    f=lambda v:'%.4f'%v;tiers=list(gates);oneshots=[r for r in RETURNS if r in durations]
    def chain(cases,default):
        body=''.join(f'    {"If" if i==0 else "ElseIf"} stateName == "{k}"\n        Return {v}\n' for i,(k,v) in enumerate(cases))
        return body+('    EndIf\n' if cases else '')+f'    Return {default}'
    levels=''.join(f'    If smoothSpeed >= {f(g["value"])} || (currentLevel >= {i} && smoothSpeed >= {f(g["value"]-hysteresis)})\n        level = {i}\n    EndIf\n'
                   for i,g in enumerate(gates.values(),1))
    names=''.join(f'    {"If" if i==1 else "ElseIf"} level == {i}\n        nextState = "{r}"\n' for i,r in enumerate(tiers,1))
    transitions=''
    if 'StartWalk' in durations:transitions+='    ElseIf nextState == "Walk" && currentLevel == 0\n        nextState = "StartWalk"\n'
    if 'StopWalk' in durations:transitions+='    ElseIf nextState == "Idle" && settled == "Walk"\n        nextState = "StopWalk"\n'
    alpha=f'1.0 - Math.Pow(2.718282, -dt / {f(smoothing)})' if smoothing>0 else '1.0'
    return f'''Scriptname {script} extends Actor
Float previousX
Float previousY
Float previousAngle
Float previousTime
Float smoothSpeed = 0.0
Float smoothYaw = 0.0
Float stateTime = 0.0
String currentState = ""
Int Function LevelOf(String stateName)
{chain([(r,i) for i,r in enumerate(tiers,1)],0)}
EndFunction
String Function ReturnOf(String stateName)
{chain([(r,'"'+RETURNS[r]+'"') for r in oneshots],'""')}
EndFunction
Float Function DurationOf(String stateName)
{chain([(r,f(durations[r])) for r in oneshots],'0.0')}
EndFunction
Event OnLoad()
    previousX = GetPositionX()
    previousY = GetPositionY()
    previousAngle = GetAngleZ()
    previousTime = Utility.GetCurrentRealTime()
    smoothSpeed = 0.0
    smoothYaw = 0.0
    stateTime = 0.0
    currentState = ""
    StartTimer({interval}, 1)
EndEvent
Event OnCellDetach()
    CancelTimer(1)
EndEvent
Event OnTimer(Int timerID)
    If timerID != 1 || !Is3DLoaded() || IsDead()
        Return
    EndIf
    Float now = Utility.GetCurrentRealTime()
    Float dt = now - previousTime
    If dt <= 0.0
        StartTimer({interval}, 1)
        Return
    EndIf
    Float dx = GetPositionX() - previousX
    Float dy = GetPositionY() - previousY
    Float speed = Math.Sqrt(dx * dx + dy * dy) / dt
    Float angle = GetAngleZ() - previousAngle
    If angle > 180.0
        angle -= 360.0
    ElseIf angle < -180.0
        angle += 360.0
    EndIf
    ; Exponential smoothing with time constant smoothing_s over the real elapsed time.
    Float alpha = {alpha}
    smoothSpeed += (speed - smoothSpeed) * alpha
    smoothYaw += (angle / dt - smoothYaw) * alpha
    stateTime += dt
    ; A finished one-shot has handed control back to its return state in the graph.
    String returnState = ReturnOf(currentState)
    If returnState != "" && stateTime >= DurationOf(currentState)
        currentState = returnState
        returnState = ""
        stateTime = 0.0
    EndIf
    String settled = currentState
    If returnState != ""
        settled = returnState
    EndIf
    Int currentLevel = LevelOf(settled)
    ; Hysteresis: entering a tier needs its gate; staying in it needs gate - hysteresis.
    Int level = 0
{levels}    String nextState = "Idle"
{names}    ElseIf smoothYaw > {f(turn)}
        nextState = "TurnRight"
    ElseIf smoothYaw < -{f(turn)}
        nextState = "TurnLeft"
    EndIf
    ; Keep a playing one-shot that returns where we want to be, and hold moving tiers min_state_s.
    If nextState == settled
        nextState = currentState
    ElseIf returnState == "" && currentLevel > 0 && stateTime < {f(hold)}
        nextState = currentState
{transitions}    EndIf
    If nextState != currentState
        PlaySubGraphAnimation("FAP_" + nextState)
        Debug.Trace("FAP_LOCOMOTION|" + nextState)
        currentState = nextState
        stateTime = 0.0
    EndIf
    previousX = GetPositionX()
    previousY = GetPositionY()
    previousAngle = GetAngleZ()
    previousTime = now
    StartTimer({interval}, 1)
EndEvent
'''

def vanilla_clips(config,output):
    """Extract, rebake and convert the vanilla neutral clips; each converted clip keeps its source clip's track-0 events."""
    from ba2_assets import extract
    from root_motion import read_root_motion
    from pipeline import load_config,convert
    import hkx_annotations as notes
    extra=config.get('extra_roles',[])
    if not isinstance(extra,list) or any(r not in EXTRA_ROLES for r in extra) or len(set(extra))!=len(extra):raise ValueError('extra_roles may list only '+', '.join(EXTRA_ROLES))
    archive=game_directory()/'Data/Fallout4 - Animations.ba2';clips={};events={}
    for role,filename in {**ROLES,**{r:EXTRA_ROLES[r] for r in extra}}.items():
        p=output/'clips'/filename;extract(archive,'meshes/actors/character/animations/mt/neutral/'+filename,p)
        motion=read_root_motion(p);moving=motion['present'] and (motion.get('path_length',motion['distance'])>.01 or abs(motion.get('yaw_degrees',0))>.01)
        # Native compressed clips can omit annotation-track bone names. Keep
        # them intact and rebake through the existing FBX/HCT validation path.
        fbx=output/'rebaked'/(role+'.fbx');fbx.parent.mkdir(parents=True,exist_ok=True)
        worker=subprocess.run([load_config()['blender'],'--background','--factory-startup','--python-exit-code','1',
            '--python',str(ROOT/'blender_native_clip.py'),'--',str(p),str(fbx)],capture_output=True,text=True,timeout=180)
        write(output/(role+'-rebake.log'),(worker.stdout+'\n'+worker.stderr).encode())
        if worker.returncode:raise RuntimeError('Native locomotion rebake failed for '+role)
        # Exact timing keeps the source duration; re-time again only if conversion changed it.
        source=notes.read_annotations(p);length=notes.duration(p);copied=clip_events(source,length,length)
        target=fbx.with_suffix('.hkx');convert(fbx,target,retarget=True,motion='planar' if moving else 'in_place',overwrite=True,annotations=copied)
        converted=notes.duration(target)
        if copied and abs(converted-length)>notes.TIME_TOLERANCE:copied=clip_events(source,length,converted);notes.write_annotations(target,copied)
        clips[role]={'animation':str(target),'root_motion':'planar' if moving else 'in_place'}
        events[role]={'source':sum(e['track']==0 for e in source),'copied':len(copied),'written':sum(e['track']==0 for e in notes.read_annotations(target))}
    return clips,events

def locomotion(config,base,output):
    clips=config.get('clips',{});events={}
    if config.get('extra_roles') and not config.get('vanilla_clips'):raise ValueError('extra_roles applies to vanilla_clips; list extra roles under clips instead')
    if not config.get('vanilla_clips'):check_roles(clips)
    interval=scalar(config.get('interval',.15),.05);turn=scalar(config.get('turn_threshold_degrees_s',25),1);hysteresis=scalar(config.get('hysteresis_units_s',5))
    smoothing=scalar(config.get('smoothing_s',.3));hold=scalar(config.get('min_state_s',.3));script=name(config['id']+'Motion')
    if config.get('vanilla_clips'):clips,events=vanilla_clips(config,output)
    check_roles(clips);states=[];measured={}
    for role,value in clips.items():
        spec={'animation':value} if isinstance(value,str) else value
        p=(base/spec['animation']).resolve()
        if not p.is_file():raise ValueError('Missing locomotion clip: '+str(p))
        moving=spec.get('root_motion','in_place')
        states.append({'name':role,'animation':str(p),'event':'FAP_'+role,'loop':role not in RETURNS,'root_motion':moving,
                       'motion':'in_place' if moving=='in_place' else 'animation_driven','allow_rotation':moving!='in_place'})
        if role in RETURNS:states[-1]['return_to']=RETURNS[role]
        measured[role]=measure(p)
        if role in events:measured[role]['events_copied']=events[role]
    states.sort(key=lambda s:(s['name']!='Idle',s['name']))
    graph={'id':config['id'],'profile':config.get('profile','human_third'),'output':str(output/'behavior'),
           'entry_mode':'linked','retarget':True,'blend_seconds':config.get('blend_seconds',.2),'states':states}
    graph_path=output/'behavior-project.json';write(graph_path,json.dumps(graph,indent=2).encode())
    from behavior_pipeline import read_project
    read_project(graph_path)
    gates,gate_warnings=derive_thresholds(config,measured,hysteresis);warnings=clip_warnings(measured)+gate_warnings
    durations={r:measured[r]['duration_s'] or 1.0 for r in RETURNS if r in measured}
    text=controller(script,interval,gates,turn,hysteresis,smoothing,hold,durations)
    path=output/(script+'.psc');write(path,text.encode());compiled=compile_script(path,output)
    report={'clips':measured,'thresholds':{r:{**g,'key':r.lower()+'_threshold'} for r,g in gates.items()},
            'controller':{'interval_s':interval,'turn_threshold_degrees_s':turn,'hysteresis_units_s':hysteresis,'smoothing_s':smoothing,'min_state_s':hold,
                          'one_shot_returns':{r:RETURNS[r] for r in durations}},
            'conventions':'speed = planar root displacement / clip duration (units/s); yaw degrees positive = left (vanilla turninplaceleft45 +45, turninplaceright45 -45)',
            'warnings':warnings}
    report_path=output/'locomotion-report.json';write(report_path,json.dumps(report,indent=2).encode())
    return {'behavior_project':str(graph_path),'script':str(path),'compiled':str(compiled),'report':str(report_path),
            'thresholds':{r:g['value'] for r,g in gates.items()},'warnings':warnings,
            'scope':'Discrete event-driven locomotion prototype for a dedicated graph/actor; no blend-space, AI package or production graph integration'}

def interaction(config,base,output):
    roles=config['roles'];duration=scalar(config['duration'],.1)
    if not 1<=len(roles)<=16:raise ValueError('Supply 1–16 interaction roles')
    names=[name(r['name']) for r in roles]
    if len(set(n.lower() for n in names))!=len(names):raise ValueError('Role names must be unique')
    script=name(config['id']+'Scene');decl=[];checks=[];align=[];play=[];stop=[];monitor=[]
    for role in roles:
        n=name(role['name']);kind=role.get('kind','actor')
        if kind not in ('actor','object'):raise ValueError('Role kind must be actor or object')
        decl.append(('Actor' if kind=='actor' else 'ObjectReference')+' Property Role_'+n+' Auto')
        decl.append('ObjectReference Property Anchor_'+n+' Auto')
        checks.append(f'    If Role_{n} == None || !Role_{n}.Is3DLoaded() || Anchor_{n} == None\n        Return\n    EndIf')
        monitor.append(f'    If Role_{n} == None || !Role_{n}.Is3DLoaded()\n        StopInteraction()\n        Return\n    EndIf')
        if kind=='actor':
            decl.append('Idle Property Idle_'+n+' Auto')
            decl.append('Idle Property StopIdle_'+n+' Auto')
            checks.append(f'    If Idle_{n} == None || StopIdle_{n} == None || Role_{n}.IsDead() || Role_{n}.IsInCombat()\n        Return\n    EndIf')
            play.append(f'    accepted = Role_{n}.PlayIdle(Idle_{n})\n    If !accepted\n        StopInteraction()\n        Return\n    EndIf')
            stop.append(f'    If Role_{n} != None\n        Role_{n}.PlayIdle(StopIdle_{n})\n    EndIf')
            monitor.append(f'    If Role_{n}.IsDead() || Role_{n}.IsInCombat()\n        StopInteraction()\n        Return\n    EndIf')
        else:
            sequence=name(role['sequence'])
            play.append(f'    accepted = Role_{n}.PlayGamebryoAnimation("{sequence}", true, 0.0)\n    If !accepted\n        StopInteraction()\n        Return\n    EndIf')
            if role.get('stop_sequence'):
                sequence=name(role['stop_sequence']);stop.append(f'    If Role_{n} != None\n        Role_{n}.PlayGamebryoAnimation("{sequence}", true, 0.0)\n    EndIf')
            else:raise ValueError('An object interaction needs stop_sequence for cancellation/recovery')
        align.append(f'    Role_{n}.MoveTo(Anchor_{n})')
    # All participants are aligned before any clip begins. Papyrus calls are
    # sequential: this is coordinated playback, not frame-accurate synchronization.
    text=f'''Scriptname {script} extends ObjectReference
{chr(10).join(decl)}
Bool running = false
Event OnActivate(ObjectReference actionRef)
    If running
        StopInteraction()
    Else
        StartInteraction()
    EndIf
EndEvent
Function StartInteraction()
    If running
        Return
    EndIf
{chr(10).join(checks)}
    running = true
{chr(10).join(align)}
    Bool accepted = false
{chr(10).join(play)}
    Debug.Trace("FAP_INTERACTION_START|{config['id']}")
    StartTimer({duration}, 1)
    StartTimer(0.2, 2)
EndFunction
Function StopInteraction()
    CancelTimer(1)
    CancelTimer(2)
    If !running
        Return
    EndIf
    running = false
{chr(10).join(stop)}
    Debug.Trace("FAP_INTERACTION_STOP|{config['id']}")
EndFunction
Event OnTimer(Int timerID)
    If timerID == 1
        StopInteraction()
    ElseIf timerID == 2 && running
{chr(10).join(monitor)}
        StartTimer(0.2, 2)
    EndIf
EndEvent
Event OnCellDetach()
    StopInteraction()
EndEvent
'''
    path=output/(script+'.psc');write(path,text.encode());compiled=compile_script(path,output)
    bindings={'script':script,'properties':decl,'roles':roles,'duration':duration,
              'setup':'Attach script to an activator, assign each Actor/ObjectReference, Anchor and Idle property in CK',
              'scope':'Coordinated Papyrus playback; no frame-accurate engine synchronization, AI reservation or save/load recovery yet'}
    write(output/'bindings.json',json.dumps(bindings,indent=2).encode())
    return {'script':str(path),'compiled':str(compiled),'bindings':str(output/'bindings.json'),'scope':bindings['scope']}

def mechanism(config,base,output):
    states=config['states'];initial=config['initial']
    for state in states:name(state);name(states[state]['sequence'])
    if initial not in states:raise ValueError('Initial mechanism state missing')
    for state,spec in states.items():
        if spec.get('next') not in states:raise ValueError('Mechanism next state missing: '+state)
        scalar(spec.get('duration',0))
    script=name(config['id']+'Mechanism');branches=[]
    for i,(state,spec) in enumerate(states.items()):
        branches.append(f'    {"If" if i==0 else "ElseIf"} stateName == "{state}"\n        sequence = "{spec["sequence"]}"\n        nextState = "{spec["next"]}"\n        duration = {float(spec.get("duration",0))}')
    text=f'''Scriptname {script} extends ObjectReference
String currentState = "{initial}"
String nextState = "{initial}"
Bool busy = false
Event OnLoad()
    EnterState(currentState)
EndEvent
Event OnActivate(ObjectReference actionRef)
    If !busy
        EnterState(nextState)
    EndIf
EndEvent
Function EnterState(String stateName)
    String sequence = ""
    Float duration = 0.0
{chr(10).join(branches)}
    Else
        Return
    EndIf
    If !PlayGamebryoAnimation(sequence, true, 0.0)
        Debug.Trace("FAP_MECHANISM_REJECTED|" + stateName)
        Return
    EndIf
    currentState = stateName
    busy = duration > 0.0
    If busy
        StartTimer(duration, 1)
    EndIf
EndFunction
Event OnTimer(Int timerID)
    If timerID == 1
        busy = false
        EnterState(nextState)
    EndIf
EndEvent
Event OnCellDetach()
    CancelTimer(1)
    busy = false
EndEvent
'''
    path=output/(script+'.psc');write(path,text.encode());compiled=compile_script(path,output)
    result={'script':str(path),'compiled':str(compiled),'required_nif_sequences':sorted({v['sequence'] for v in states.values()}),
            'scope':'Persistent named state controller; save-game and physics behavior need runtime testing'}
    if config.get('parts'):
        from pipeline import load_config
        snapshot=output/'mechanism-project.json';resolved={**config,'output':str(output)}
        if config.get('source'):resolved['source']=str((base/config['source']).resolve())
        write(snapshot,json.dumps(resolved,indent=2).encode())
        run=subprocess.run([load_config()['blender'],'--background','--factory-startup','--python-exit-code','1',
            '--python',str(ROOT/'blender_mechanism.py'),'--',str(snapshot)],capture_output=True,text=True,timeout=180)
        write(output/'mechanism-blender.log',(run.stdout+'\n'+run.stderr).encode())
        if run.returncode:raise RuntimeError('Mechanism model failed; read '+str(output/'mechanism-blender.log'))
        result['model']=json.loads((output/'mechanism-model.json').read_text())
        from mechanism_palette import stage
        result['palette']=stage(config,result['model'],compiled,output)
    return result

def creature(config,base,output):
    from creature import build as export
    manifest=export(config['donor'],(base/config['animations']).resolve(),output/'Data',
                    clone_as=config['id'].lower(),fill_missing=True,allow_override=False)
    if any(r['status']=='failed' for r in manifest['results']):raise ValueError('Creature conversion failed; review creature manifest')
    result={'manifest':manifest,'scope':'Donor behavior/skeleton clone and clips; custom ragdoll and CK metadata require integration'}
    if config.get('donor_race') and config.get('donor_npc'):
        from creature_registration import stage
        result['registration']=stage(manifest,config['id'],output,int(config['donor_race'],16),int(config['donor_npc'],16))
    return result

BUILDERS={'locomotion':locomotion,'interaction':interaction,'mechanism':mechanism,'creature':creature}

def build(path):
    path=Path(path).resolve();config=json.loads(path.read_text(encoding='utf-8-sig'));name(config['id'])
    if config['kind'] not in BUILDERS:raise ValueError('Unknown authoring kind')
    output=(path.parent/config.get('output','build/'+config['id'])).resolve()
    if output.is_relative_to((game_directory()/'Data').resolve()):raise ValueError('Author into a staging directory outside game Data')
    output.mkdir(parents=True,exist_ok=True);before=digest(path)
    result=BUILDERS[config['kind']](config,path.parent,output)
    if digest(path)!=before:raise ValueError('Authoring project changed during build')
    report={'kind':config['kind'],'id':config['id'],'project':str(path),'source_sha256':before,
            'result':result,'gameplay_verified':False,'files':{str(p):digest(p) for p in output.rglob('*') if p.is_file() and p.name!='authoring.json'}}
    write(output/'authoring.json',json.dumps(report,indent=2).encode());return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('project');a=p.parse_args();print(json.dumps(build(a.project),indent=2))
