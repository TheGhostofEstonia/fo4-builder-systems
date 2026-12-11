Scriptname FAPObjectMotion extends ObjectReference
Event OnLoad()
    StartTimer(1.0, 1)
EndEvent
Event OnCellAttach()
    StartTimer(1.0, 1)
EndEvent
Event OnCellDetach()
    CancelTimer(1)
EndEvent
Event OnTimer(Int timerID)
    If timerID == 1 && Is3DLoaded()
        Bool accepted = PlayGamebryoAnimation("FAPObjectLoop", false, 0.0)
        Debug.Trace("FAP_OBJECT_PLAY|" + accepted)
    EndIf
EndEvent
Event OnActivate(ObjectReference actionRef)
    If actionRef == Game.GetPlayer()
        PlayGamebryoAnimation("FAPObjectLoop", true, 0.0)
    EndIf
EndEvent
