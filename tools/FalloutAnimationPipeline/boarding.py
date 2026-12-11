"""Direct-seat boarding candidate with a bounded fade fallback. No claim that moving furniture carries actors."""
import argparse,json,re,math
from pathlib import Path
from installation import write
from production_authoring import compile_script

def choose_state(seconds,sit_state,snap_accepted,door_open=True,drift_units=0,timeout_s=3):
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in (seconds,drift_units,timeout_s)) or seconds<0 or timeout_s<=0 or drift_units<0:raise ValueError('Nonnegative timing/drift and a positive timeout required')
    if not snap_accepted or not door_open or drift_units>10:return 'fade'
    if sit_state==3:return 'seated'
    return 'pending' if seconds<timeout_s else 'fade'

def source(identifier):
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}',identifier):raise ValueError('Use a short identifier')
    name='FAPBoarding_'+identifier
    return name,SCRIPT.replace('{name}',name)

SCRIPT="""Scriptname {name} extends ObjectReference
Actor Property Passenger Auto Const
Furniture Property SeatBase Auto Const
ObjectReference Property Destination Auto Const
Bool Property CarryingEvidenceAccepted = false Auto Const
Float Property BoardingTimeout = 3.0 Auto Const
Float Property SeatX = 0.0 Auto Const
Float Property SeatY = 0.0 Auto Const
Float Property SeatZ = 0.0 Auto Const
ObjectReference seat
Int boardingState = 0 ; 0 platform, 1 pending, 2 seated/riding, 3 faded/riding
Float boardingEpoch
Float initialGap
Float homeX
Float homeY
Float homeZ
Bool doorOpen = false
Event OnActivate(ObjectReference actionRef)
    If actionRef != Game.GetPlayer()
        Return
    EndIf
    If boardingState == 0
        BeginBoarding()
    Else
        Alight()
    EndIf
EndEvent
; The route controller calls this only while the doors are fully open.
Function BeginBoarding()
    If Passenger == None || Passenger == Game.GetPlayer() || boardingState != 0 || Passenger.IsDead()
        Return
    EndIf
    homeX = Passenger.GetPositionX()
    homeY = Passenger.GetPositionY()
    homeZ = Passenger.GetPositionZ()
    doorOpen = true
    If !CarryingEvidenceAccepted || SeatBase == None || !Passenger.Is3DLoaded()
        FadeFallback()
        Return
    EndIf
    seat = PlaceAtMe(SeatBase, 1, false, true)
    If seat == None
        FadeFallback()
        Return
    EndIf
    seat.MoveTo(Self, SeatX, SeatY, SeatZ, true)
    ; AttachTo is valid only because this seat was created above, rather than placed in an ESP.
    seat.AttachTo(Self)
    seat.Enable(false)
    boardingEpoch = Utility.GetCurrentRealTime()
    boardingState = 1
    If !Passenger.SnapIntoInteraction(seat)
        FadeFallback()
    Else
        StartTimer(0.25, 1)
    EndIf
EndFunction
Bool Function PassengerReady()
    Return boardingState == 2 || boardingState == 3 || Passenger == None
EndFunction
; Call before starting a leg: an unfinished passenger never remains in the door.
Function PrepareDeparture()
    doorOpen = false
    If boardingState == 1
        FadeFallback()
    EndIf
EndFunction
Function FadeFallback()
    CancelTimer(1)
    If Passenger
        Passenger.Disable(false)
    EndIf
    boardingState = 3
    Debug.Trace("FAP_BOARDING|{name}|fade fallback")
    DeleteSeat()
EndFunction
Function DeleteSeat()
    If seat
        seat.Disable(false)
        seat.Delete()
        seat = None
    EndIf
EndFunction
Function Alight()
    CancelTimer(1)
    If boardingState == 0
        DeleteSeat()
        Return
    EndIf
    If Passenger && Destination
        ; MoveTo exits an interaction; destinations must be on verified platform navmesh.
        Passenger.MoveTo(Destination)
        Passenger.Enable(false)
        Passenger.EvaluatePackage()
    ElseIf Passenger
        ; Restore the original platform location instead of hiding an actor indefinitely.
        Passenger.SetPosition(homeX, homeY, homeZ)
        Passenger.Enable(false)
    EndIf
    DeleteSeat()
    boardingState = 0
    doorOpen = false
    Debug.Trace("FAP_BOARDING|{name}|alight")
EndFunction
Event OnTimer(Int timerID)
    If timerID != 1 || Passenger == None
        Return
    EndIf
    If boardingState == 1
        If !doorOpen
            FadeFallback()
            Return
        EndIf
        If Passenger.GetSitState() == 3
            boardingState = 2
            initialGap = Passenger.GetDistance(seat)
            Debug.Trace("FAP_BOARDING|{name}|seated")
        ElseIf Utility.GetCurrentRealTime() - boardingEpoch >= BoardingTimeout
            FadeFallback()
            Return
        EndIf
    ElseIf boardingState == 2
        If seat == None || Passenger.GetSitState() != 3 || Math.Abs(Passenger.GetDistance(seat) - initialGap) > 10.0
            FadeFallback()
            Return
        EndIf
        Debug.Trace("FAP_BOARDING|{name}|seat gap|" + Passenger.GetDistance(seat))
    Else
        Return
    EndIf
    StartTimer(0.25, 1)
EndEvent
Event OnCellDetach()
    Alight()
EndEvent
"""

def build(output,identifier='Boarding',carrying_report=None,experimental=False):
    from train_driving import require_carrying
    if not experimental:
        report=json.loads(Path(carrying_report).read_text()) if carrying_report else None
        require_carrying(report)
    from pipeline import game_directory
    output=Path(output).resolve()
    if output.is_relative_to((game_directory()/'Data').resolve()):raise ValueError('Build boarding candidates outside Data')
    output.mkdir(parents=True,exist_ok=True);name,text=source(identifier);psc=output/(name+'.psc')
    if psc.exists():raise ValueError('Choose a new boarding output folder')
    write(psc,text.encode());pex=compile_script(psc,output)
    result={'script':name,'psc':str(psc),'pex':str(pex),'experimental':bool(experimental),'runtime_verified':False,'walking_implemented':False,
        'integration':['Attach to the moving train reference; supply one custom Passenger, a real vanilla Furniture SeatBase, and a platform Destination.',
            'BeginBoarding() is called when doors are fully open; PrepareDeparture() before movement; Alight() on arrival.',
            'Without accepted carrying evidence the actor uses the legacy fade path.',
            'The created seat uses AttachTo; it has not been shown to transport an actor. A seat-state/gap failure falls back to fade.',
            'This is the direct-seat slice only. Walking inside a moving train requires a verified walking floor/navmesh solution.']}
    p=output/'boarding.json';write(p,json.dumps(result,indent=2).encode());return {**result,'report':str(p)}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('output');p.add_argument('--identifier',default='Boarding');p.add_argument('--carrying-report');p.add_argument('--experimental',action='store_true');a=p.parse_args()
    print(json.dumps(build(a.output,a.identifier,a.carrying_report,a.experimental),indent=2))
