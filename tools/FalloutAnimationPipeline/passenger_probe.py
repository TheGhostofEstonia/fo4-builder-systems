"""Compile a ride probe and compare logged passenger motion with an object route."""
from pathlib import Path
import argparse,json,math,re
from installation import write
from production_authoring import compile_script

def build(output):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=True)
    text='''Scriptname FAPPassengerProbe extends ObjectReference
Actor Property Rider Auto
ObjectReference Property Platform Auto
String Property SequenceName = "FAPObjectLoop" Auto
Float Property SampleInterval = 0.1 Auto
Float Property TestSeconds = 120.0 Auto
Float epoch
Bool recording = false
Event OnActivate(ObjectReference actionRef)
    If recording
        StopProbe()
        Return
    EndIf
    If Rider == None || Platform == None || !Rider.Is3DLoaded() || !Platform.Is3DLoaded()
        Return
    EndIf
    If !Platform.PlayGamebryoAnimation(SequenceName, true, 0.0)
        Return
    EndIf
    recording = true
    epoch = Utility.GetCurrentRealTime()
    StartTimer(0.1, 1)
EndEvent
Function StopProbe()
    recording = false
    CancelTimer(1)
EndFunction
Event OnTimer(Int timerID)
    If timerID != 1 || !recording
        Return
    EndIf
    If !Rider.Is3DLoaded() || Rider.IsDead()
        StopProbe()
        Return
    EndIf
    Float elapsed = Utility.GetCurrentRealTime() - epoch
    Debug.Trace("FAP_PASSENGER|" + elapsed + "|" + Rider.GetPositionX() + "|" + Rider.GetPositionY() + "|" + Rider.GetPositionZ())
    If elapsed >= TestSeconds
        StopProbe()
    Else
        StartTimer(SampleInterval, 1)
    EndIf
EndEvent
Event OnCellDetach()
    StopProbe()
EndEvent
'''
    path=output/'FAPPassengerProbe.psc';write(path,text.encode());compiled=compile_script(path,output)
    return {'script':str(path),'compiled':str(compiled),'scope':'Measures a ride; does not implement passenger carrying or collision'}

def analyze(log,project,center=(0,0,0)):
    from object_route import Route
    config=json.loads(Path(project).read_text());route=Route(config);units=float(config.get('units_per_meter',70));points=[]
    for line in Path(log).read_text(errors='replace').splitlines():
        if 'FAP_PASSENGER|' not in line:continue
        values=line.split('FAP_PASSENGER|',1)[1].split('|')
        if len(values)!=4:continue
        t,x,y,z=map(float,values)
        if not all(math.isfinite(v) for v in (t,x,y,z)) or t<0:raise ValueError('Invalid passenger sample')
        points.append((t,(x,y,z)))
    if len(points)<3 or any(a[0]>=b[0] for a,b in zip(points,points[1:])):raise ValueError('Need at least three increasing passenger samples from one run')
    def pose(time):
        return route.sample((time*route.fps)%route.frames)
    initial=pose(points[0][0]);p=initial['point'];yaw=initial['yaw'];delta=[points[0][1][i]-center[i]-p[i]*units for i in range(3)]
    offset=(math.cos(yaw)*delta[0]+math.sin(yaw)*delta[1],-math.sin(yaw)*delta[0]+math.cos(yaw)*delta[1],delta[2])
    errors=[];platform=[]
    for t,observed in points:
        state=pose(t);p=state['point'];a=state['yaw'];platform.append(tuple(center[i]+p[i]*units for i in range(3)))
        expected=(platform[-1][0]+math.cos(a)*offset[0]-math.sin(a)*offset[1],
                  platform[-1][1]+math.sin(a)*offset[0]+math.cos(a)*offset[1],platform[-1][2]+offset[2])
        errors.append(math.dist(observed,expected))
    travel=sum(math.dist(a,b) for a,b in zip(platform,platform[1:]));maximum=max(errors)
    return {'samples':len(points),'seconds':points[-1][0]-points[0][0],'expected_platform_travel_units':travel,
            'maximum_relative_drift_units':maximum,'rms_relative_drift_units':math.sqrt(sum(v*v for v in errors)/len(errors)),
            'candidate_consistent_motion':travel>100 and maximum<10,
            'scope':'Route-time comparison with first-sample seat offset; timing jitter, user movement and unknown boarding invalidate interpretation',
            'collision_verified':False,'reliable_passenger_transport_verified':False}


def analyze_ride(log,project,case,center=(0,0,0),no_movement_input=False):
    """Paired game samples. A reference-mode numeric pass is a carrying candidate, not collision proof."""
    from object_route import Route
    config=json.loads(Path(project).read_text(encoding='utf-8'));route=Route(config);units=float(config.get('units_per_meter',70));samples=[];mode=None;failures=[];unsupported=False
    for line in Path(log).read_text(errors='replace').splitlines():
        if 'FAP_CARRY_UNSUPPORTED|'+case+'|' in line:
            unsupported=True;failures.append(line.split('FAP_CARRY_UNSUPPORTED|',1)[1])
        elif 'FAP_CARRY_ERROR|'+case+'|' in line:failures.append(line.split('FAP_CARRY_ERROR|',1)[1])
        if 'FAP_CARRY|' not in line:continue
        fields=line.split('FAP_CARRY|',1)[1].strip().split('|')
        if len(fields)!=11 or fields[0]!=case:continue
        fields[1]=fields[1].lower()  # Papyrus may intern a literal with a differently cased property name.
        if fields[1] not in ('baked','reference'):raise ValueError('Unknown carrying mechanism')
        if mode is not None and mode!=fields[1]:raise ValueError('Mixed mechanisms in one carrying run')
        mode=fields[1]
        try:values=list(map(float,fields[2:]))
        except ValueError:raise ValueError('Invalid carrying sample') from None
        if not all(math.isfinite(v) for v in values) or min(values[:2])<0:raise ValueError('Invalid carrying sample')
        t,real,*positions=values;samples.append((t,real,tuple(positions[:3]),tuple(positions[3:6]),positions[6]))
    if failures:
        return {'version':1,'case':case,'mode':mode or 'unknown','status':'unsupported_at_start' if unsupported else 'probe_error',
                'failure_phase':'initial_support' if unsupported else 'probe','diagnostics':failures[-10:],
                'source':'preflight','samples':len(samples),'minimum_duration_met':False,'continuous_sampling':False,
                'no_movement_input_attested':bool(no_movement_input),'candidate_consistent_motion':False,
                'collision_verified':False,'reliable_passenger_transport_verified':False,
                'scope':'The probe explicitly failed; any earlier samples in this log cannot certify a ride.'}
    if len(samples)<3 or any(a[0]>b[0] or a[1]>=b[1] for a,b in zip(samples,samples[1:])):raise ValueError('Need three increasing paired samples from one run')
    def floor(sample):
        t,_,_,position,yaw=sample
        if mode=='reference':return position,math.radians(yaw)
        state=route.sample((t*route.fps)%route.frames)
        return tuple(center[i]+state['point'][i]*units for i in range(3)),state['yaw']
    initial,a=floor(samples[0]);delta=[samples[0][2][i]-initial[i] for i in range(3)]
    local=(math.cos(a)*delta[0]+math.sin(a)*delta[1],-math.sin(a)*delta[0]+math.cos(a)*delta[1],delta[2]);errors=[];vertical=[];origins=[];velocities=[]
    for row in samples:
        origin,a=floor(row);origins.append(origin)
        expected=(origin[0]+math.cos(a)*local[0]-math.sin(a)*local[1],origin[1]+math.sin(a)*local[0]+math.cos(a)*local[1],origin[2]+local[2])
        errors.append(math.dist(row[2],expected));vertical.append(row[2][2]-expected[2]);velocities.append(route.sample((row[0]*route.fps)%route.frames)['velocity'])
    seconds=samples[-1][0]-samples[0][0]
    if seconds<=0:raise ValueError('Need a positive game-time sampling span')
    travel=sum(math.dist(a,b) for a,b in zip(origins,origins[1:]));maximum=max(errors)
    phases={'accelerating':[],'braking':[],'steady':[],'reversing':[]}
    for i in range(1,len(samples)):
        v,previous=velocities[i],velocities[i-1]
        name='reversing' if v*previous<0 else 'accelerating' if abs(v)>abs(previous)+.01 else 'braking' if abs(v)<abs(previous)-.01 else 'steady'
        phases[name].append(errors[i])
    direction=0;turns=[]
    for row,velocity in zip(samples,velocities):
        sign=1 if velocity>.05 else -1 if velocity<-.05 else 0
        if sign and direction and sign!=direction:turns.append(row[0])
        if sign:direction=sign
    phases['reversing']=[error for row,error in zip(samples,errors) if any(abs(row[0]-turn)<=1.0 for turn in turns)]
    duration=seconds>=30;continuous=max(b[0]-a[0] for a,b in zip(samples,samples[1:]))<=1.0
    return {'version':1,'case':case,'mode':mode,'samples':len(samples),'seconds':seconds,'minimum_duration_met':duration,'continuous_sampling':continuous,
        'source':'reference_positions' if mode=='reference' else 'predicted_nif_route','observed_platform_travel_units':travel,
        'maximum_relative_drift_units':maximum,'rms_relative_drift_units':math.sqrt(sum(v*v for v in errors)/len(errors)),
        'mean_drift_change_units_s':sum(abs(b-a) for a,b in zip(errors,errors[1:]))/seconds,
        'initial_rider_height_from_platform_origin_units':local[2],'initial_below_platform_origin':local[2]<-10,
        'maximum_downward_drift_units':max(0,-min(vertical),-local[2]),'fell_below_floor_candidate':min(vertical)<-35 or local[2]<-10,
        'phase_maximum_drift_units':{key:max(values) if values else None for key,values in phases.items()},
        'no_movement_input_attested':bool(no_movement_input),'candidate_consistent_motion':duration and continuous and travel>100 and maximum<=10 and min(vertical)>=-35 and local[2]>=-10,
        'collision_verified':False,'reliable_passenger_transport_verified':False,
        'scope':'Paired reference/rider positions, or predicted NIF pose for baked mode. User movement, menu pauses, and timing jitter still require review.'}

if __name__=='__main__':
    p=argparse.ArgumentParser();s=p.add_subparsers(dest='command',required=True)
    b=s.add_parser('build');b.add_argument('output');a=s.add_parser('analyze');a.add_argument('log');a.add_argument('project');a.add_argument('--center',type=float,nargs=3,default=[0,0,0]);a=p.parse_args()
    print(json.dumps(build(a.output) if a.command=='build' else analyze(a.log,a.project,a.center),indent=2))
