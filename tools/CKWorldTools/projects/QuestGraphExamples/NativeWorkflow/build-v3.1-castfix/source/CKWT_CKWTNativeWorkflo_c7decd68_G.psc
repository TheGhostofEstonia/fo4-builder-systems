Scriptname CKWT_CKWTNativeWorkflo_c7decd68_G Hidden

Function CKWTCheck_BridgeRaiders(Quest q) Global
    If !q || !q.IsRunning() || q.GetStage() != 30 || q.GetStageDone(40)
        Return
    EndIf
    ReferenceAlias member2 = q.GetAlias(2) as ReferenceAlias
    If !member2
        Return
    EndIf
    Actor actor2 = member2.GetActorRef()
    If !actor2 || !actor2.IsDead()
        Return
    EndIf
    ReferenceAlias member3 = q.GetAlias(3) as ReferenceAlias
    If !member3
        Return
    EndIf
    Actor actor3 = member3.GetActorRef()
    If !actor3 || !actor3.IsDead()
        Return
    EndIf
    ReferenceAlias member4 = q.GetAlias(4) as ReferenceAlias
    If !member4
        Return
    EndIf
    Actor actor4 = member4.GetActorRef()
    If !actor4 || !actor4.IsDead()
        Return
    EndIf
    If q.IsRunning() && q.GetStage() == 30 && !q.GetStageDone(40)
        q.SetStage(40)
    EndIf
EndFunction
