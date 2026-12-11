"""Opt-in reference-driven train controller. Physics/route checks are offline; carrying needs a ride report."""
import argparse,json,math,re
from pathlib import Path
from dataclasses import dataclass
from installation import write
from object_route import Route,signal_layout,signal_states,timeline,runs
from production_authoring import compile_script

def number(v,minimum=0):
    if type(v) not in (float,int) or not math.isfinite(v) or v<minimum:raise ValueError('Expected a finite value >= '+str(minimum))
    return float(v)

@dataclass(frozen=True)
class Motion:
    distance_m:float=0
    speed_m_s:float=0

def step(state,seconds,notch,max_speed=8,accel=.5,brake=1,stop_at=None,red_at=None):
    """Exact trapezoidal integration with a fail-safe position clamp at a platform or red boundary."""
    if not isinstance(state,Motion):raise ValueError('Motion state required')
    for v in (state.distance_m,state.speed_m_s):number(v)
    dt=number(seconds,.001);top=number(max_speed,.001);a=number(accel,.001);b=number(brake,.001)
    if dt>.5 or type(notch)!=int or notch not in (-1,0,1,2,3):raise ValueError('Use <= .5 s and notch -1..3')
    targets=[number(v) for v in (stop_at,red_at) if v is not None]
    ahead=min(targets) if targets else math.inf
    if ahead<state.distance_m:raise ValueError('A stop boundary cannot be behind the train')
    desired=0 if notch<0 else state.speed_m_s if notch==0 else top*notch/3
    if math.isfinite(ahead):desired=min(desired,math.sqrt(2*b*max(0,ahead-state.distance_m)))
    rate=b if desired<state.speed_m_s else a
    speed=max(0,state.speed_m_s+max(-rate*dt,min(rate*dt,desired-state.speed_m_s)))
    distance=state.distance_m+(state.speed_m_s+speed)*dt/2
    if distance>=ahead:distance=ahead;speed=0
    return Motion(distance,speed)

def require_carrying(report):
    if not isinstance(report,dict) or not (report.get('source')=='reference_positions' and report.get('mode')=='reference'
        and report.get('minimum_duration_met') and report.get('continuous_sampling') and report.get('candidate_consistent_motion')
        and report.get('no_movement_input_attested') and report.get('changes_motion_type',True) is True and report.get('used_as_platform') is True):
        raise ValueError('A >=30 s paired reference-mode carrying pass with no-input attestation and Used as Platform is required; use experimental mode only for an unoccupied rig')

def markers(config,spacing_m=2):
    route=Route(config);spacing=number(spacing_m,.25)
    distances=sorted(set([0,route.length]+list(route.stations)+[min(route.length,i*spacing) for i in range(1,math.ceil(route.length/spacing))]))
    if len(distances)>128:raise ValueError('Driver needs at most 128 markers; increase marker spacing or split the line')
    if any(abs(p[2])>1e-5 for p in route.points or []) or route.bank_max:raise ValueError('The driven candidate currently supports planar, unbanked track only')
    p,y=route.point(0)
    if math.dist(p,(0,0,0))>1e-5 or abs(math.remainder(y,math.tau))>1e-5:
        raise ValueError('The driven car must be exported at local origin facing +Y; route point zero must match')
    result=[];last=None
    for d in distances:
        yaw=-math.degrees(route.point(d)[1])
        if last is not None:yaw=last+math.remainder(yaw-last,360)
        result.append({'at_m':d,'point_m':route.point(d)[0],'yaw_deg':yaw,'station':any(abs(d-v)<1e-5 for v in route.stations)});last=yaw
    return result

def red_windows(config,front_m=3.5,rear_m=3.5):
    if 'signals' not in config:return []
    route=Route(config);signals,clear=signal_layout(route,config['signals'],front_m,rear_m)
    rows=timeline(route,int(config.get('trains',1)),front_m,rear_m)
    red=signal_states(route,signals,rows,clear);windows=[]
    for signal,states in zip(signals,red):
        for start,end in runs(states[:-1]):windows.append((signal['at_m'],start/route.fps,end/route.fps))
    if len(windows)>128:raise ValueError('Driver signal timetable exceeds 128 windows; split the line')
    return windows

def source(identifier,config):
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}',identifier):raise ValueError('Use a short identifier')
    raw=config.get('driving') or {}
    if not isinstance(raw,dict) or set(raw)-{'marker_spacing_m','max_speed_m_s','accel_m_s2','brake_m_s2','clearance_m'}:raise ValueError('Unknown driving setting')
    settings={key:number(raw.get(key,default),minimum) for key,default,minimum in [('marker_spacing_m',2,.25),('max_speed_m_s',8,.01),('accel_m_s2',.5,.01),('brake_m_s2',1,.01),('clearance_m',7,0)]}
    route=Route(config);marks=markers(config,settings['marker_spacing_m']);red=red_windows(config);u=number(config.get('units_per_meter',70),.001)
    arrays={'Arc':[m['at_m'] for m in marks],'PX':[m['point_m'][0]*u for m in marks],'PY':[m['point_m'][1]*u for m in marks],'PZ':[m['point_m'][2]*u for m in marks],
            'Yaw':[m['yaw_deg'] for m in marks],'Stops':list(route.stations),'RedAt':[p[0] for p in red],'RedStart':[p[1] for p in red],'RedEnd':[p[2] for p in red]}
    setup=[]
    for name,values in arrays.items():
        setup.append(f'    {name} = new Float[{len(values)}]')
        setup += [f'    {name}[{i}] = {v:.6f}' for i,v in enumerate(values)]
    name='FAPDriver_'+identifier;body=DRIVER.replace('{name}',name).replace('{setup}','\n'.join(setup))
    for key,value in {'top':settings['max_speed_m_s'],'accel':settings['accel_m_s2'],'brake':settings['brake_m_s2'],'clearance':settings['clearance_m'],'units':u,'length':route.length,'cycle':route.frames/route.fps}.items():
        body=body.replace('{'+key+'}',f'{value:.6f}')
    return name,body,{'markers':marks,'signal_windows':red,'settings':settings}

DRIVER="""Scriptname {name} extends ObjectReference
Float Property OriginX Auto Const
Float Property OriginY Auto Const
Float Property OriginZ Auto Const
String Property ParkedSequence = "FAPObjectParked" Auto Const
Form Property ThrottleControlBase Auto Const
Form Property CoastControlBase Auto Const
Form Property BrakeControlBase Auto Const
Form Property StopControlBase Auto Const
ObjectReference[] Property RouteMarkers Auto Const
Float[] Arc
Float[] PX
Float[] PY
Float[] PZ
Float[] Yaw
Float[] Stops
Float[] RedAt
Float[] RedStart
Float[] RedEnd
Float distanceM = 0.0
Float speedM = 0.0
Float previousReal
Float scheduleEpoch
Float stopAt = -1.0
Int notch = 0
Int wheelTier = -1
Bool active = false
Bool dwelling = false
Bool scheduleSynchronized = false
Function Setup()
{setup}
EndFunction
Float Function Scale()
    GlobalVariable value = Game.GetFormFromFile(0x3A, "Fallout4.esm") as GlobalVariable
    If value && value.GetValue() > 0.0
        Return value.GetValue()
    EndIf
    Return 20.0
EndFunction
; The timetable controller must call this whenever its baked cycle starts/resynchronizes.
Function SetScheduleEpoch(Float days)
    scheduleEpoch = days
    scheduleSynchronized = true
EndFunction
Event OnLoad()
    Setup()
    notch = 0
    wheelTier = -1
    speedM = 0.0
    active = true
    dwelling = false
    scheduleSynchronized = false
    SetMotionType(Motion_Keyframed)
    If ParkedSequence != ""
        PlayGamebryoAnimation(ParkedSequence, true, 0.0)
    EndIf
    previousReal = Utility.GetCurrentRealTime()
    StartTimer(0.25, 1)
EndEvent
Event OnActivate(ObjectReference actionRef)
    If actionRef == None
        Return
    EndIf
    Form control = actionRef.GetBaseObject()
    If ThrottleControlBase && control == ThrottleControlBase
        If notch < 0
            notch = 0
        EndIf
        notch += 1
        If notch > 3
            notch = 3
        EndIf
    ElseIf CoastControlBase && control == CoastControlBase
        notch = 0
    ElseIf BrakeControlBase && control == BrakeControlBase
        notch = -1
    ElseIf StopControlBase && control == StopControlBase
        RequestStationStop()
        Return
    ElseIf actionRef == Game.GetPlayer()
        notch += 1
        If notch > 3
            notch = -1
        EndIf
    Else
        RequestStationStop()
        Return
    EndIf
    Debug.Notification("Train notch " + notch + " (-1 brake, 0 coast, 1-3 power)")
EndEvent
Function RequestStationStop()
    Int i = 0
    stopAt = -1.0
    While i < Stops.Length
        If Stops[i] > distanceM + 0.25 && (stopAt < 0.0 || Stops[i] < stopAt)
            stopAt = Stops[i]
        EndIf
        i += 1
    EndWhile
    Debug.Notification("Train: next platform stop requested")
EndFunction
Float Function RedBoundary()
    Float nearest = {length}
    Float phase = 0.0
    If scheduleSynchronized
        phase = (Utility.GetCurrentGameTime() - scheduleEpoch) * 86400.0 / Scale()
        phase = phase - Math.Floor(phase / {cycle}) * {cycle}
    EndIf
    Int i = 0
    While i < RedAt.Length
        Bool red = !scheduleSynchronized || (phase >= RedStart[i] && phase < RedEnd[i])
        Float boundary = RedAt[i] - {clearance}
        If red && boundary >= distanceM && boundary < nearest
            nearest = boundary
        EndIf
        i += 1
    EndWhile
    Return nearest
EndFunction
Function Wheels()
    Int tier = 0
    String sequence = "WheelsStop"
    If speedM > {top} * 0.75
        tier = 3
        sequence = "WheelsFast"
    ElseIf speedM > {top} * 0.35
        tier = 2
        sequence = "WheelsMedium"
    ElseIf speedM > 0.02
        tier = 1
        sequence = "WheelsSlow"
    EndIf
    If tier != wheelTier
        wheelTier = tier
        PlayGamebryoAnimation(sequence, true, 0.0)
    EndIf
EndFunction
Function PositionCar()
    Int i = 0
    While i < Arc.Length - 2 && distanceM > Arc[i + 1]
        i += 1
    EndWhile
    Float u = (distanceM - Arc[i]) / (Arc[i + 1] - Arc[i])
    Float targetX = OriginX + PX[i] + (PX[i + 1] - PX[i]) * u
    Float targetY = OriginY + PY[i] + (PY[i + 1] - PY[i]) * u
    Float targetZ = OriginZ + PZ[i] + (PZ[i + 1] - PZ[i]) * u
    If RouteMarkers.Length == Arc.Length && RouteMarkers[i] && RouteMarkers[i + 1]
        targetX = RouteMarkers[i].GetPositionX() + (RouteMarkers[i + 1].GetPositionX() - RouteMarkers[i].GetPositionX()) * u
        targetY = RouteMarkers[i].GetPositionY() + (RouteMarkers[i + 1].GetPositionY() - RouteMarkers[i].GetPositionY()) * u
        targetZ = RouteMarkers[i].GetPositionZ() + (RouteMarkers[i + 1].GetPositionZ() - RouteMarkers[i].GetPositionZ()) * u
    EndIf
    Float angle = Yaw[i] + (Yaw[i + 1] - Yaw[i]) * u
    Float dx = targetX - GetPositionX()
    Float dy = targetY - GetPositionY()
    Float dz = targetZ - GetPositionZ()
    Float travel = Math.Sqrt(dx * dx + dy * dy + dz * dz)
    If travel > 0.05
        TranslateTo(targetX, targetY, targetZ, 0, 0, angle, Math.Max(0.1, travel / 0.25), 180.0)
    ElseIf speedM <= 0.01
        StopTranslation()
    EndIf
EndFunction
Function Tick()
    Float now = Utility.GetCurrentRealTime()
    Float dt = Math.Max(0.001, Math.Min(0.5, now - previousReal))
    previousReal = now
    Float desired = speedM
    If notch < 0
        desired = 0.0
    ElseIf notch > 0
        desired = {top} * notch / 3.0
    EndIf
    Float boundary = RedBoundary()
    If stopAt >= distanceM && stopAt < boundary
        boundary = stopAt
    EndIf
    Float remaining = Math.Max(0.0, boundary - distanceM)
    desired = Math.Min(desired, Math.Sqrt(2.0 * {brake} * remaining))
    Float oldSpeed = speedM
    If desired < speedM
        speedM = Math.Max(desired, speedM - {brake} * dt)
    Else
        speedM = Math.Min(desired, speedM + {accel} * dt)
    EndIf
    distanceM += (oldSpeed + speedM) * dt / 2.0
    If distanceM >= boundary
        distanceM = boundary
        speedM = 0.0
        If stopAt >= 0.0 && Math.Abs(stopAt - boundary) < 0.01
            stopAt = -1.0
            notch = 0
            dwelling = true
            PlayGamebryoAnimation("DoorOpen", true, 0.0)
            StartTimer(4.0, 2)
        EndIf
    EndIf
    PositionCar()
    Wheels()
    Debug.Trace("FAP_DRIVER|{name}|" + distanceM + "|" + speedM + "|" + notch)
EndFunction
Event OnTimer(Int timerID)
    If timerID == 1 && active
        If !dwelling
            Tick()
        Else
            previousReal = Utility.GetCurrentRealTime()
        EndIf
        StartTimer(0.25, 1)
    ElseIf timerID == 2
        PlayGamebryoAnimation("DoorClose", true, 0.0)
        dwelling = false
    EndIf
EndEvent
Event OnCellDetach()
    active = false
    speedM = 0.0
    notch = 0
    CancelTimer(1)
    CancelTimer(2)
    StopTranslation()
EndEvent
"""

def build(project,output,identifier='DrivenTrain',carrying_report=None,experimental=False):
    from object_project import project_config
    config=project_config(project)
    if not experimental:
        report=json.loads(Path(carrying_report).read_text()) if carrying_report else None
        require_carrying(report)
    output=Path(output).resolve()
    from pipeline import game_directory
    if output.is_relative_to((game_directory()/'Data').resolve()):raise ValueError('Build controllers outside game Data')
    output.mkdir(parents=True,exist_ok=True);name,text,details=source(identifier,config)
    psc=output/(name+'.psc')
    if psc.exists():raise ValueError('Choose a new driver output folder')
    write(psc,text.encode());pex=compile_script(psc,output)
    lever_name='FAPDriverLever_'+identifier
    lever=f"""Scriptname {lever_name} extends ObjectReference
ObjectReference Property Vehicle Auto Const
Bool Property RequestStop = false Auto Const
Int Property Command = 0 Auto Const
Event OnActivate(ObjectReference actionRef)
    If actionRef == Game.GetPlayer() && Vehicle
        If RequestStop || Command > 0
            Vehicle.Activate(Self)
        Else
            Vehicle.Activate(actionRef)
        EndIf
    EndIf
EndEvent
"""
    lever_psc=output/(lever_name+'.psc');write(lever_psc,lever.encode());lever_pex=compile_script(lever_psc,output)
    result={'version':1,'scripts':[str(psc),str(pex),str(lever_psc),str(lever_pex)],'driver_script':name,'lever_script':lever_name,**details,
        'runtime_verified':False,'experimental':bool(experimental),'carrying_report':str(carrying_report) if carrying_report else None,
        'integration':['Attach driver to a single car NIF whose stationary pose is at local origin facing +Y.',
            'Supply OriginX/Y/Z properties; attach lever script to cab activators with Vehicle pointing at the car.',
            'RequestStop false cycles brake/coast/three power notches. RequestStop true requests the next station.',
            'Use the old train DoorOpen/DoorClose and WheelsStop/Slow/Medium/Fast sequences, or export matching mechanisms.',
            'Baked timetable controller must call SetScheduleEpoch(days) on loop start/resync; unsynchronized signals fail closed.',
            'This candidate stops at the route end. Reversing, looping, player carrying and shared junction traffic require game validation.']}
    path=output/'driver.json';write(path,json.dumps(result,indent=2).encode());return {**result,'report':str(path)}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('project');p.add_argument('output');p.add_argument('--identifier',default='DrivenTrain');p.add_argument('--carrying-report');p.add_argument('--experimental',action='store_true');a=p.parse_args()
    print(json.dumps(build(a.project,a.output,a.identifier,a.carrying_report,a.experimental),indent=2))
