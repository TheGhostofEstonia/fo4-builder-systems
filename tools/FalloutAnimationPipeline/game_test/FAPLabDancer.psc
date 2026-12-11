Scriptname FAPLabDancer extends Actor

Idle Property DanceIdle Auto
Float Property ReplaySeconds = 8.0 Auto

Event OnLoad()
    StartTimer(2.0, 1)
EndEvent

Event OnCellAttach()
    StartTimer(2.0, 1)
EndEvent

Event OnCellDetach()
    CancelTimer(1)
EndEvent

Event OnTimer(Int timerID)
    If timerID == 1 && Is3DLoaded() && DanceIdle
        Bool accepted = PlayIdle(DanceIdle)
        Debug.Trace("FAPLabDancer: PlayIdle returned " + accepted)
        StartTimer(ReplaySeconds, 1)
    EndIf
EndEvent

Event OnActivate(ObjectReference actionRef)
    If actionRef == Game.GetPlayer() && DanceIdle
        Bool accepted = PlayIdle(DanceIdle)
        Debug.Notification("FAP Dance Test: PlayIdle returned " + accepted)
        StartTimer(ReplaySeconds, 1)
    EndIf
EndEvent
