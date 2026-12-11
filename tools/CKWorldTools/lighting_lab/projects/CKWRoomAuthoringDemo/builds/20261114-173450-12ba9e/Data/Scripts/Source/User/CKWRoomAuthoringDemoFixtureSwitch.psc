Scriptname CKWRoomAuthoringDemoFixtureSwitch extends ObjectReference
ObjectReference[] Property ControlledRefs Auto
Bool switchedOff = False
Bool changing = False
Event OnActivate(ObjectReference akActionRef)
    If changing
        Return
    EndIf
    changing = True
    switchedOff = !switchedOff
    Int i = 0
    While i < ControlledRefs.Length
        If ControlledRefs[i]
            If switchedOff
                ControlledRefs[i].DisableNoWait(True)
            Else
                ControlledRefs[i].EnableNoWait(True)
            EndIf
        EndIf
        i += 1
    EndWhile
    changing = False
EndEvent
Event OnLoad()
    changing = False
EndEvent
