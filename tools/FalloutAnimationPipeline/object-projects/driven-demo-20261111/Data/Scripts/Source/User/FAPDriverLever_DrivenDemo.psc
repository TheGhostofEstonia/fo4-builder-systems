Scriptname FAPDriverLever_DrivenDemo extends ObjectReference
ObjectReference Property Vehicle Auto Const
Bool Property RequestStop = false Auto Const
Int Property Command = 0 Auto Const
Event OnActivate(ObjectReference actionRef)
    If actionRef == Game.GetPlayer() && Vehicle
        If RequestStop || Command > 0
            Vehicle.Activate(Self)
        Else
            Vehicle.Activate(actionRef)
        EndIf
    EndIf
EndEvent
