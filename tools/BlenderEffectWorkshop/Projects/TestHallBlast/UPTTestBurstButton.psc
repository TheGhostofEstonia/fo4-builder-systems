Scriptname UPTTestBurstButton extends ObjectReference

Explosion Property Burst Auto Const Mandatory
ObjectReference Property TargetMarker Auto Const Mandatory

Event OnActivate(ObjectReference akActionRef)
    If akActionRef == Game.GetPlayer()
        GoToState("Cycling")
        PlayAnimation("stage2")
        TargetMarker.PlaceAtMe(Burst)
        Utility.Wait(0.75)
        GoToState("")
    EndIf
EndEvent

State Cycling
    Event OnActivate(ObjectReference akActionRef)
    EndEvent
EndState
