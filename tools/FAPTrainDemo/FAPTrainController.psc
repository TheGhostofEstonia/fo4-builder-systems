Scriptname FAPTrainController extends ObjectReference
{Drives the train car along its chain of linked route markers.
The car's linked ref is the first station marker; each marker links to the next and the last links back to the first.
Station markers use the XMarkerHeading base object; travel markers use XMarker.
Segments next to a station run slower, which approximates acceleration and braking.}

Float Property PeakSpeed = 560.0 Auto              ; game units per second (8 m/s at 70 units per meter)
Float Property RouteRadius = 7000.0 Auto           ; used to match the turning rate to the speed
Float Property DoorSeconds = 1.2 Auto              ; length of the DoorOpen and DoorClose sequences
Float Property HoldSeconds = 3.0 Auto              ; door held open at a station
Float Property DepartPauseSeconds = 0.6 Auto       ; pause after the door closes

Int StationBaseID = 0x34                           ; XMarkerHeading in Fallout4.esm
Int TimerStart = 1
Int TimerDoorClose = 2
Int TimerDepart = 3

ObjectReference current     ; marker the car is at, or is leaving
ObjectReference target      ; marker the car is travelling to
Int segment = 0             ; segments travelled since the last station
Int arrivals = 0
String wheels = ""
Bool started = false
Bool dwelling = false


; ---------------------------------------------------------------------------
; Loading: make the collision keyframed so it moves with the reference, then
; start at the first station or resume the interrupted segment.
; ---------------------------------------------------------------------------

Event OnLoad()
    SetMotionType(Motion_Keyframed)
    Debug.Trace("FAP_TRAIN|load|motion keyframed requested")
    If !started
        started = true
        current = GetLinkedRef()
        If !current
            Debug.Trace("FAP_TRAIN|error|train has no linked route marker")
            Return
        EndIf
        StartTimer(1.0, TimerStart)
    ElseIf dwelling
        StartTimer(DoorSeconds + HoldSeconds, TimerDoorClose)
    ElseIf target
        TravelTo(target, SegmentSpeed())
    EndIf
EndEvent

Event OnUnload()
    CancelTimer(TimerStart)
    CancelTimer(TimerDoorClose)
    CancelTimer(TimerDepart)
EndEvent


; ---------------------------------------------------------------------------
; Station dwell: open, hold, close, pause, depart.
; ---------------------------------------------------------------------------

Event OnTimer(Int aiTimerID)
    If aiTimerID == TimerStart
        ArriveAtStation()
    ElseIf aiTimerID == TimerDoorClose
        PlayGamebryoAnimation("DoorClose", true)
        StartTimer(DoorSeconds + DepartPauseSeconds, TimerDepart)
    ElseIf aiTimerID == TimerDepart
        dwelling = false
        segment = 0
        Advance()
    EndIf
EndEvent

Function ArriveAtStation()
    dwelling = true
    SetWheels("WheelsStop")
    Debug.Trace("FAP_TRAIN|arrive|" + arrivals + "|" + GetPositionX() + "|" + GetPositionY() + "|" + GetPositionZ() + "|" + GetAngleZ() + "|" + Utility.GetCurrentRealTime())
    If arrivals == 0
        Debug.Notification("FAP Train Demo: route started")
    EndIf
    arrivals += 1
    PlayGamebryoAnimation("DoorOpen", true)
    StartTimer(DoorSeconds + HoldSeconds, TimerDoorClose)
EndFunction


; ---------------------------------------------------------------------------
; Travel between markers.
; ---------------------------------------------------------------------------

Bool Function IsStation(ObjectReference akMarker)
    Return akMarker && akMarker.GetBaseObject().GetFormID() == StationBaseID
EndFunction

; Speed fraction for the segment toward `target`: slow next to a station, medium one segment further out.
Float Function SegmentSpeed()
    If segment <= 1 || IsStation(target)
        Return PeakSpeed * 0.3
    ElseIf segment == 2 || IsStation(target.GetLinkedRef())
        Return PeakSpeed * 0.6
    EndIf
    Return PeakSpeed
EndFunction

Function Advance()
    target = current.GetLinkedRef()
    segment += 1
    TravelTo(target, SegmentSpeed())
EndFunction

Function TravelTo(ObjectReference akTarget, Float afSpeed)
    If afSpeed < PeakSpeed * 0.45
        SetWheels("WheelsSlow")
    ElseIf afSpeed < PeakSpeed * 0.9
        SetWheels("WheelsMedium")
    Else
        SetWheels("WheelsFast")
    EndIf
    ; Turning rate of the circle at this speed (degrees per second), with a margin.
    Float turnRate = afSpeed / RouteRadius * 57.29578 * 1.25
    TranslateToRef(akTarget, afSpeed, turnRate)
EndFunction

Function SetWheels(String asSequence)
    If wheels != asSequence
        wheels = asSequence
        PlayGamebryoAnimation(asSequence, true)
    EndIf
EndFunction

; Chain travel markers early so the car does not stop between them.
Event OnTranslationAlmostComplete()
    If target && !IsStation(target) && !dwelling
        current = target
        Advance()
    EndIf
EndEvent

; Arrival only counts at a station and only when the car is actually there.
Event OnTranslationComplete()
    If target && IsStation(target) && !dwelling && GetDistance(target) < 8.0
        current = target
        target = None
        ArriveAtStation()
    EndIf
EndEvent

Event OnTranslationFailed()
    Debug.Trace("FAP_TRAIN|error|translation failed; retrying segment")
    If target && !dwelling
        TravelTo(target, SegmentSpeed())
    EndIf
EndEvent


; ---------------------------------------------------------------------------
; Restart from the first station (activation or the restart control).
; ---------------------------------------------------------------------------

Function RestartRoute()
    CancelTimer(TimerDoorClose)
    CancelTimer(TimerDepart)
    StopTranslation()
    current = GetLinkedRef()
    target = None
    dwelling = false
    MoveTo(current)
    SetMotionType(Motion_Keyframed)
    Debug.Trace("FAP_TRAIN|restart")
    StartTimer(1.0, TimerStart)
EndFunction

Event OnActivate(ObjectReference akActionRef)
    If akActionRef == Game.GetPlayer()
        RestartRoute()
    EndIf
EndEvent
