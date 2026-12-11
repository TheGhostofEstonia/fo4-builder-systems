Scriptname CKWT_CKWTPatternDefens_67963246_T943f extends ReferenceAlias

Bool CKWTStarted = False
Bool CKWTResolved = False

Event OnAliasInit()
    RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")
    StartTimer(0.1, 2)
    CKWTRegister()
    CKWTCheck()
EndEvent

Event OnPlayerLoadGame()
    RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")
    CKWTRegister()
    CKWTCheck()
EndEvent

Event Quest.OnStageSet(Quest akSender, int auiStageID, int auiItemID)
    CKWTCheck()
EndEvent

Event Actor.OnDeath(Actor akSender, Actor akKiller)
    CKWTCheck()
EndEvent

Event ObjectReference.OnLoad(ObjectReference akSender)
    CKWTCheck()
EndEvent

Event OnAliasShutdown()
    CancelTimer(2)
    CancelTimer(1)
    UnregisterForAllEvents()
EndEvent

Event OnTimer(int aiTimerID)
    If aiTimerID == 2
        CKWTCheck()
    ElseIf aiTimerID == 1 && CKWTStarted
        CKWTResolve(True)
    EndIf
EndEvent

Function CKWTResolve(Bool success)
    Quest q = GetOwningQuest()
    If !q || !q.IsRunning() || q.GetStage() != 10
        Return
    EndIf
    If success
        success = CKWT_CKWTPatternDefens_67963246_P.CKWTDefense_HoldPosition(q)
    EndIf
    If CKWTResolved
        Return
    EndIf
    CKWTResolved = True
    CancelTimer(1)
    If q.IsRunning() && q.GetStage() == 10
        If success
            q.SetStage(100)
        Else
            q.SetStage(200)
        EndIf
    EndIf
EndFunction

Function CKWTRegister()
    Quest q = GetOwningQuest()
    If !q
        Return
    EndIf
    ReferenceAlias a1 = q.GetAlias(1) as ReferenceAlias
    If a1
        Actor actor1 = a1.GetActorRef()
        If actor1
            RegisterForRemoteEvent(actor1, "OnDeath")
            RegisterForRemoteEvent(actor1, "OnLoad")
        EndIf
    EndIf
EndFunction

Function CKWTCheck()
    Quest q = GetOwningQuest()
    If q && q.IsStarting()
        StartTimer(0.1, 2)
        Return
    EndIf
    If !q || !q.IsRunning() || q.GetStage() != 10 || q.GetStageDone(100)
        CancelTimer(1)
        Return
    EndIf
    If !CKWT_CKWTPatternDefens_67963246_P.CKWTDefense_HoldPosition(q)
        CKWTResolve(False)
        Return
    EndIf
    If CKWTStarted || CKWTResolved
        Return
    EndIf
    CKWTStarted = True
    StartTimer(15.0, 1)
    ReferenceAlias defendedAlias = q.GetAlias(1) as ReferenceAlias
    Actor defended = defendedAlias.GetActorRef()
    ReferenceAlias enemyAlias2 = q.GetAlias(2) as ReferenceAlias
    If enemyAlias2
        Actor enemy2 = enemyAlias2.GetActorRef()
        If enemy2 && !enemy2.IsDead() && defended && !defended.IsDead() && q.GetStage() == 10
            enemy2.StartCombat(defended)
        EndIf
    EndIf
    ReferenceAlias enemyAlias3 = q.GetAlias(3) as ReferenceAlias
    If enemyAlias3
        Actor enemy3 = enemyAlias3.GetActorRef()
        If enemy3 && !enemy3.IsDead() && defended && !defended.IsDead() && q.GetStage() == 10
            enemy3.StartCombat(defended)
        EndIf
    EndIf
EndFunction

