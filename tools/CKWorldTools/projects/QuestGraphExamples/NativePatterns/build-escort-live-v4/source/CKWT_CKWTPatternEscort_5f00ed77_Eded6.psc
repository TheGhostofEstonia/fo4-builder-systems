Scriptname CKWT_CKWTPatternEscort_5f00ed77_Eded6 extends ReferenceAlias

Bool CKWTMoving = False
Bool CKWTStarted = False
Bool CKWTResolved = False
Actor CKWTTraveler

Event OnAliasInit()
    RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")
    StartTimer(0.1, 2)
    CKWTCheck()
EndEvent

Event Quest.OnStageSet(Quest akSender, int auiStageID, int auiItemID)
    CKWTCheck()
EndEvent

Event OnAliasShutdown()
    CancelTimer(2)
    CancelTimer(1)
    If CKWTTraveler && !CKWTTraveler.IsDead()
        CKWTTraveler.EvaluatePackage(True)
    EndIf
    UnregisterForAllEvents()
EndEvent

Event OnLoad()
    CKWTCheck()
EndEvent

Event OnDeath(Actor akKiller)
    CKWTFail()
EndEvent

Event OnTimer(int aiTimerID)
    If aiTimerID == 2
        CKWTCheck()
    ElseIf aiTimerID == 1
        Debug.Trace("CKWT_ESCORT ShortWalk timeout stage=" + GetOwningQuest().GetStage())
        CKWTFail()
    EndIf
EndEvent

Function CKWTResolve(Bool success)
    Quest q = GetOwningQuest()
    If !q || !q.IsRunning() || q.GetStage() != 10
        Return
    EndIf
    Actor traveler = GetActorRef()
    If success
        ObjectReference destination = Game.GetFormFromFile(310906, "Fallout4.esm") as ObjectReference
        If !traveler || traveler.IsDead() || !destination || !CKWTAtDestination(traveler, destination)
            success = False
        EndIf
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
    If traveler && !traveler.IsDead()
        traveler.EvaluatePackage(True)
    EndIf
EndFunction

Function CKWTFail()
    CKWTResolve(False)
EndFunction

Bool Function CKWTAtDestination(Actor traveler, ObjectReference destination)
    If traveler.GetWorldSpace() != destination.GetWorldSpace()
        Return False
    EndIf
    If !traveler.GetWorldSpace() && traveler.GetParentCell() != destination.GetParentCell()
        Return False
    EndIf
    Float distance = traveler.GetDistance(destination)
    Return distance >= 0.0 && distance <= 128.0
EndFunction

Function CKWTCheck()
    Quest q = GetOwningQuest()
    If q && q.IsStarting()
        StartTimer(0.1, 2)
        Return
    EndIf
    If !q || !q.IsRunning() || q.GetStage() != 10 || q.GetStageDone(100)
        CancelTimer(1)
        If CKWTMoving
            Actor movingActor = GetActorRef()
            If movingActor && !movingActor.IsDead()
                movingActor.EvaluatePackage(True)
            EndIf
        EndIf
        Return
    EndIf
    Actor traveler = GetActorRef()
    ObjectReference destination = Game.GetFormFromFile(310906, "Fallout4.esm") as ObjectReference
    If !traveler || traveler.IsDead() || !destination
        CKWTFail()
        Return
    EndIf
    CKWTTraveler = traveler
    If CKWTAtDestination(traveler, destination)
        If q.IsRunning() && q.GetStage() == 10 && !traveler.IsDead()
            CKWTResolve(True)
        EndIf
        Return
    EndIf
    If CKWTMoving
        Return
    EndIf
    CKWTMoving = True
    If !CKWTStarted
        CKWTStarted = True
        StartTimer(60.0, 1)
    EndIf
    Bool arrived = traveler.PathToReference(destination, 0.5)
    Debug.Trace("CKWT_ESCORT ShortWalk path_return arrived=" + arrived + " distance=" + traveler.GetDistance(destination) + " dead=" + traveler.IsDead() + " combat=" + traveler.IsInCombat() + " loaded=" + traveler.Is3DLoaded() + " stage=" + q.GetStage() + " actor=(" + traveler.GetPositionX() + "," + traveler.GetPositionY() + "," + traveler.GetPositionZ() + ") target=(" + destination.GetPositionX() + "," + destination.GetPositionY() + "," + destination.GetPositionZ() + ")")
    CKWTMoving = False
    If q.IsRunning() && q.GetStage() == 10
        If arrived && !traveler.IsDead() && CKWTAtDestination(traveler, destination)
            CKWTResolve(True)
        Else
            CKWTFail()
        EndIf
    EndIf
EndFunction

