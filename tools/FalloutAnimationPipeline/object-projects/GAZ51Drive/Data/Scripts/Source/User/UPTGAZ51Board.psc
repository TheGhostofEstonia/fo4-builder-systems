Scriptname UPTGAZ51Board extends ObjectReference
ObjectReference Property DriverSeat Auto Const
Event OnActivate(ObjectReference who)
    If who == Game.GetPlayer() && Game.GetPlayer().GetSitState() == 0
        UPTGAZ51Entry.RequestEntry()
    EndIf
EndEvent
