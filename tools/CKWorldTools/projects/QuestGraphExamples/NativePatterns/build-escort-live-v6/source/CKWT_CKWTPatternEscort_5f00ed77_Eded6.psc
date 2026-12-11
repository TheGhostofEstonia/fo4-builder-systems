Scriptname CKWT_CKWTPatternEscort_5f00ed77_Eded6 extends ReferenceAlias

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
    CancelTimer(3)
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

Event OnPackageStart(Package akNewPackage)
    Package ownedPackage = Game.GetFormFromFile(12792583, "CKWTPatternEscort.esp") as Package
    If !ownedPackage || akNewPackage != ownedPackage
        Return
    EndIf
    Quest q = GetOwningQuest()
    Actor traveler = GetActorRef()
    ObjectReference destination = Game.GetFormFromFile(310906, "Fallout4.esm") as ObjectReference
    If q && traveler && destination
        Debug.Trace("CKWT_ESCORT ShortWalk OnPackageStart package=" + akNewPackage + " distance=" + traveler.GetDistance(destination) + " stage=" + q.GetStage())
    EndIf
EndEvent

Event OnPackageEnd(Package akOldPackage)
    Package ownedPackage = Game.GetFormFromFile(12792583, "CKWTPatternEscort.esp") as Package
    If !ownedPackage || akOldPackage != ownedPackage
        Return
    EndIf
    Quest q = GetOwningQuest()
    Actor traveler = GetActorRef()
    ObjectReference destination = Game.GetFormFromFile(310906, "Fallout4.esm") as ObjectReference
    If q && traveler && destination
        Debug.Trace("CKWT_ESCORT ShortWalk OnPackageEnd package=" + akOldPackage + " distance=" + traveler.GetDistance(destination) + " stage=" + q.GetStage())
    EndIf
    CKWTCheck()
EndEvent

Event OnTimer(int aiTimerID)
    If aiTimerID == 2 || aiTimerID == 3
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
    ObjectReference destination = Game.GetFormFromFile(310906, "Fallout4.esm") as ObjectReference
    If success
        If !traveler || traveler.IsDead() || !destination || !CKWTAtDestination(traveler, destination)
            success = False
        EndIf
    EndIf
    If CKWTResolved
        Return
    EndIf
    CKWTResolved = True
    CancelTimer(1)
    CancelTimer(3)
    If traveler && destination
        Debug.Trace("CKWT_ESCORT ShortWalk resolve success=" + success + " distance=" + traveler.GetDistance(destination) + " dead=" + traveler.IsDead() + " combat=" + traveler.IsInCombat() + " loaded=" + traveler.Is3DLoaded() + " package=" + traveler.GetCurrentPackage() + " stage=" + q.GetStage() + " actor=(" + traveler.GetPositionX() + "," + traveler.GetPositionY() + "," + traveler.GetPositionZ() + ") target=(" + destination.GetPositionX() + "," + destination.GetPositionY() + "," + destination.GetPositionZ() + ")")
    EndIf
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
        CancelTimer(3)
        If CKWTTraveler && !CKWTTraveler.IsDead()
            CKWTTraveler.EvaluatePackage(True)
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
    If CKWTResolved
        Return
    EndIf
    If !CKWTStarted
        CKWTStarted = True
        StartTimer(60.0, 1)
        Debug.Trace("CKWT_ESCORT ShortWalk package_evaluate distance=" + traveler.GetDistance(destination))
        traveler.EvaluatePackage(True)
    EndIf
    If q.IsRunning() && q.GetStage() == 10 && !CKWTResolved
        StartTimer(0.5, 3)
    EndIf
EndFunction

