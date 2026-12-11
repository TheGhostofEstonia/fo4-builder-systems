Scriptname FAPActorProbe_ActorTrain extends ObjectReference
Actor Property Vehicle Auto Const
Idle Property TravelIdle Auto Const
Bool mounted = false
Float epoch
Event OnActivate(ObjectReference actionRef)
    If actionRef != Game.GetPlayer() || Vehicle == None || Vehicle == Game.GetPlayer()
        Return
    EndIf
    If mounted
        StopProbe()
        Return
    EndIf
    Game.GetPlayer().SetVehicle(Vehicle)
    mounted = true
    epoch = Utility.GetCurrentRealTime()
    If TravelIdle
        Bool accepted = Vehicle.PlayIdle(TravelIdle)
        Debug.Trace("FAP_ACTORTRAIN|idle accepted|" + accepted)
    EndIf
    StartTimer(0.1, 1)
EndEvent
Event OnTimer(Int timerID)
    If timerID != 1 || !mounted || Vehicle == None
        Return
    EndIf
    Actor rider = Game.GetPlayer()
    Float elapsed = Utility.GetCurrentRealTime() - epoch
    Debug.Trace("FAP_ACTORTRAIN|" + elapsed + "|" + Vehicle.GetPositionX() + "|" + Vehicle.GetPositionY() + "|" + Vehicle.GetPositionZ() + "|" + rider.GetPositionX() + "|" + rider.GetPositionY() + "|" + rider.GetPositionZ())
    If elapsed >= 60.0
        StopProbe()
    Else
        StartTimer(0.1, 1)
    EndIf
EndEvent
Function StopProbe()
    CancelTimer(1)
    If mounted
        mounted = false
        Game.GetPlayer().SetVehicle(None)
    EndIf
EndFunction
Event OnCellDetach()
    StopProbe()
EndEvent
