Scriptname FAPLabNPC extends Actor

Idle Property DemoIdle Auto
Float Property ReplaySeconds = 6.0 Auto
Bool firstResultReported = false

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
    If timerID == 1 && Is3DLoaded() && DemoIdle
        Bool accepted = PlayIdle(DemoIdle)
        Debug.Trace("FAPLabNPC: PlayIdle returned " + accepted)
        If !firstResultReported
            If accepted
                Debug.Notification("FAP Animation Lab: animation requested. Observe the NPC.")
            Else
                Debug.Notification("FAP Animation Lab: PlayIdle rejected. See troubleshooting guide.")
            EndIf
            firstResultReported = true
        EndIf
        StartTimer(ReplaySeconds, 1)
    EndIf
EndEvent

Event OnActivate(ObjectReference actionRef)
    If actionRef == Game.GetPlayer()
        Bool accepted = PlayIdle(DemoIdle)
        Debug.Notification("FAP Animation Lab: PlayIdle returned " + accepted)
        StartTimer(ReplaySeconds, 1)
    EndIf
EndEvent
