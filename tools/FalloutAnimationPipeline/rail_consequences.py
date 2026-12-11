"""One-train leg/dwell sequences and station-boundary hold/release control.

The timing plan partitions the old loop without retiming or changing a pose.
Runtime holds occur only at station boundaries. Loading a saved mid-leg train
restarts at stop zero: the engine cannot seek a Gamebryo sequence safely.
"""
from pathlib import Path
import argparse,json,re
from object_route import Route
from installation import write

def segments(route):
    if len(route.starts)>128:raise ValueError('Per-leg runtime supports at most 128 stops')
    result=[]
    for i,(start,dwell,travel) in enumerate(zip(route.starts,route.dwell_list,route.travel)):
        result.extend(({'name':f'FAPDwell{i:02d}','kind':'dwell','stop':i,'station':route.stops[i],'start_frame':start,'end_frame':start+dwell,'seconds':dwell/route.fps},
                       {'name':f'FAPLeg{i:02d}','kind':'leg','stop':i,'station':route.stops[i],'start_frame':start+dwell,'end_frame':start+dwell+travel,'seconds':travel/route.fps}))
    if sum(s['end_frame']-s['start_frame'] for s in result)!=route.frames:raise ValueError('Segment partition differs from loop')
    return result

def source(identifier,route):
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,47}',identifier):raise ValueError('Invalid per-leg controller identifier')
    parts=segments(route);durations=[p['seconds'] for p in parts]
    names=[p['name'] for p in parts]
    if len(parts)>128:raise ValueError('Per-leg runtime supports at most 64 stop visits (128 sequences)')
    setup=[f'    Duration = new Float[{len(parts)}]',f'    Sequence = new String[{len(parts)}]']
    for i,(duration,name) in enumerate(zip(durations,names)):
        setup.extend((f'    Duration[{i}] = {duration:.8f}',f'    Sequence[{i}] = "{name}"'))
    return f'''Scriptname FAPRailLegs_{identifier} extends ObjectReference
{{Generated per-leg train. Activate to hold/release at the next station.
Set Blocker to an enabled obstacle to hold departures until it is removed.
Save/load mid-leg restarts at stop zero; no unsafe animation seeking.}}
ObjectReference Property Blocker Auto
Bool Property HoldRequested = false Auto
Float[] Duration
String[] Sequence
Int current = 0
Bool loaded = false
Bool waiting = false
Float startDays = 0.0
Int loadAttempts = 0

Float Function Scale()
    GlobalVariable value = Game.GetFormFromFile(0x3A, "Fallout4.esm") as GlobalVariable
    If value && value.GetValue() > 0.0
        Return value.GetValue()
    EndIf
    Return 20.0
EndFunction

Function Setup()
{chr(10).join(setup)}
EndFunction

Event OnLoad()
    Restart()
EndEvent
Event OnCellAttach()
    Restart()
EndEvent
Event OnCellDetach()
    loaded = false
    CancelTimer(1)
    CancelTimer(2)
EndEvent
Event OnUnload()
    loaded = false
    CancelTimer(1)
    CancelTimer(2)
EndEvent

Function Restart()
    loaded = true
    waiting = false
    current = 0
    loadAttempts = 0
    CancelTimer(1)
    CancelTimer(2)
    Setup()
    PlayCurrent()
EndFunction

Event OnActivate(ObjectReference actionRef)
    If actionRef != Game.GetPlayer()
        Return
    EndIf
    HoldRequested = !HoldRequested
    If HoldRequested
        Debug.Notification("Train will hold at the next station")
    Else
        Debug.Notification("Train released")
        If waiting
            TryDepart()
        EndIf
    EndIf
EndEvent

Bool Function ClearToDepart()
    If HoldRequested
        Return false
    EndIf
    If Blocker && !Blocker.IsDisabled() && !Blocker.IsDestroyed()
        Return false
    EndIf
    Return true
EndFunction

Function TryDepart()
    If !loaded
        Return
    EndIf
    If ClearToDepart()
        waiting = false
        CancelTimer(1)
        PlayCurrent()
    Else
        waiting = true
        StartTimer(0.5, 1)
    EndIf
EndFunction

Function PlayCurrent()
    If !loaded
        Return
    EndIf
    If !Is3DLoaded()
        RetryLoad()
        Return
    EndIf
    Bool accepted = PlayGamebryoAnimation(Sequence[current], true, 0.0)
    Debug.Trace("FAP_RAILLEG|{identifier}|" + current + "|" + accepted + "|" + Utility.GetCurrentRealTime())
    If accepted
        loadAttempts = 0
        startDays = Utility.GetCurrentGameTime()
        StartTimer(Duration[current], 1)
    Else
        RetryLoad()
    EndIf
EndFunction

Function RetryLoad()
    loadAttempts += 1
    If loadAttempts < 40
        StartTimer(0.5, 2)
    Else
        loaded = false
        Debug.Notification("Train sequence/3D unavailable: " + Sequence[current])
    EndIf
EndFunction

Event OnTimer(Int timerID)
    If timerID == 2 && loaded
        PlayCurrent()
        Return
    EndIf
    If timerID != 1 || !loaded
        Return
    EndIf
    If waiting
        TryDepart()
        Return
    EndIf
    ; Game time, like the NIF, pauses in menus. A real timer waking early must not skip a pose.
    Float remaining = Duration[current] - (Utility.GetCurrentGameTime() - startDays) * 86400.0 / Scale()
    If remaining > 0.02
        StartTimer(remaining, 1)
        Return
    EndIf
    current = (current + 1) % Sequence.Length
    If current % 2 == 1
        TryDepart()
    Else
        PlayCurrent()
    EndIf
EndEvent
'''

def build(config_path,identifier,output):
    from production_authoring import compile_script
    config=json.loads(Path(config_path).read_text(encoding='utf-8-sig'));route=Route(config)
    if config.get('network') or config.get('trains',1)!=1:raise ValueError('A leg controller needs one independent train reference; split network services first')
    output=Path(output);output.mkdir(parents=True,exist_ok=True);path=output/f'FAPRailLegs_{identifier}.psc'
    write(path,source(identifier,route).encode());pex=compile_script(path,output)
    report={'script':str(path),'compiled':str(pex),'segments':segments(route),'cycle_seconds':route.frames/route.fps,
            'activation':'Activate the train to hold/release its next departure','save_load_policy':'Restart at stop zero; cannot seek a mid-leg NIF',
            'requires':'Build with leg_sequences=true, and attach this script instead of the cyclic train controller','runtime_verified':False}
    write(output/'rail-leg-controller.json',json.dumps(report,indent=2).encode());return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('project');p.add_argument('identifier');p.add_argument('output');a=p.parse_args()
    print(json.dumps(build(a.project,a.identifier,a.output),indent=2))
