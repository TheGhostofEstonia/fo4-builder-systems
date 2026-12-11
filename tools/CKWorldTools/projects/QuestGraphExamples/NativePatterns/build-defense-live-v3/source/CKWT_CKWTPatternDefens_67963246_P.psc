Scriptname CKWT_CKWTPatternDefens_67963246_P Hidden

Bool Function CKWTDefense_HoldPosition(Quest q) Global
    If !q || !q.IsRunning() || q.GetStage() != 10 || q.GetStageDone(100)
        Return False
    EndIf
    ReferenceAlias a1 = q.GetAlias(1) as ReferenceAlias
    If !a1
        Return False
    EndIf
    Actor actor1 = a1.GetActorRef()
    If !actor1 || actor1.IsDead()
        Return False
    EndIf
    Return q.IsRunning() && q.GetStage() == 10
EndFunction
