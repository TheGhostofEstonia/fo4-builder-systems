Scriptname UPTGAZ51Seat extends ObjectReference
InputEnableLayer driverControls

Event OnInit()
    BlockActivation(true, false)
EndEvent

Event OnCellAttach()
    BlockActivation(true, false)
EndEvent

Function WatchDriver()
    Actor driver = Game.GetPlayer()
    RegisterForRemoteEvent(driver, "OnSit")
    RegisterForRemoteEvent(driver, "OnGetUp")
EndFunction

Event OnLoad()
    BlockActivation(true, false)
    WatchDriver()
    If driverControls
        StartTimer(0.1)
    EndIf
EndEvent

Event OnActivate(ObjectReference who)
    If !IsActivationBlocked()
        ; An existing save can first activate before its new OnLoad handler runs.
        BlockActivation(true, false)
        WatchDriver()
        Return
    EndIf
    If who == Game.GetPlayer() && Game.GetPlayer().GetSitState() == 0
        WatchDriver()
        If !IsFurnitureInUse() && !UPTGAZ51Entry.RequestEntry()
            Activate(who, true)
        EndIf
    Else
        Activate(who, true)
    EndIf
EndEvent

Event Actor.OnSit(Actor driver, ObjectReference seatRef)
    If seatRef == Self
        If !driverControls
            driverControls = InputEnableLayer.Create()
        EndIf
        If driverControls
            driverControls.EnableMovement(false)
            StartTimer(0.25)
        EndIf
    Else
        ReleaseControls()
    EndIf
EndEvent

Event Actor.OnGetUp(Actor driver, ObjectReference seatRef)
    If seatRef == Self
        ReleaseControls()
    EndIf
EndEvent

Event OnTimer(int timerId)
    If driverControls && Game.GetPlayer().GetSitState() == 3 && IsFurnitureInUse()
        StartTimer(0.25)
    Else
        ReleaseControls()
    EndIf
EndEvent

Function ReleaseControls()
    CancelTimer()
    If driverControls
        driverControls.EnableMovement(true)
        driverControls.Delete()
        driverControls = None
    EndIf
EndFunction

Event OnExitFurniture(ObjectReference who)
    If who == Game.GetPlayer()
        ReleaseControls()
    EndIf
EndEvent

Event OnUnload()
    UnregisterForRemoteEvent(Game.GetPlayer(), "OnSit")
    UnregisterForRemoteEvent(Game.GetPlayer(), "OnGetUp")
    ReleaseControls()
EndEvent
