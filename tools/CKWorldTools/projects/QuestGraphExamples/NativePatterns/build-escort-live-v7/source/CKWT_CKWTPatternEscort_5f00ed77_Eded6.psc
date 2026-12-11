Scriptname CKWT_CKWTPatternEscort_5f00ed77_Eded6 extends ReferenceAlias

Int CKWTRun = 0

Bool CKWTStarted = False
Bool CKWTResolved = False
Actor CKWTTraveler

Event OnAliasInit()
    Int run = CKWTRun
    RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")
    StartTimer(0.1, run + 2)
    CKWTCheck(run)
EndEvent

Event Quest.OnStageSet(Quest akSender, int auiStageID, int auiItemID)
    CKWTCheck(CKWTRun)
EndEvent

Event OnAliasShutdown()
    Actor traveler = CKWTTraveler
    CKWTTraveler = None
    CancelTimer(CKWTRun + 1)
    CancelTimer(CKWTRun + 2)
    CancelTimer(CKWTRun + 3)
    UnregisterForAllEvents()
    If traveler && !traveler.IsDead()
        traveler.EvaluatePackage(True)
    EndIf
EndEvent

Event OnAliasReset()
    Int oldRun = CKWTRun
    CKWTRun += 3
    CKWTStarted = False
    CKWTResolved = False
    Actor traveler = CKWTTraveler
    CKWTTraveler = None
    CancelTimer(oldRun + 1)
    CancelTimer(oldRun + 2)
    CancelTimer(oldRun + 3)
    UnregisterForAllEvents()
    If traveler && !traveler.IsDead()
        traveler.EvaluatePackage(True)
    EndIf
EndEvent

Event OnLoad()
    CKWTCheck(CKWTRun)
EndEvent

Event OnDeath(Actor akKiller)
    CKWTCheck(CKWTRun)
EndEvent

Event OnPackageStart(Package akNewPackage)
    Int run = CKWTRun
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
    Int run = CKWTRun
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
    CKWTCheck(run)
EndEvent

Event OnTimer(int aiTimerID)
    Int run = CKWTRun
    If aiTimerID == run + 2 || aiTimerID == run + 3
        CKWTCheck(run)
    ElseIf aiTimerID == run + 1
        Debug.Trace("CKWT_ESCORT ShortWalk timeout stage=" + GetOwningQuest().GetStage())
        CKWTFail(run)
    EndIf
EndEvent

Function CKWTResolve(Bool success, Int run)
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
    If CKWTResolved || run != CKWTRun
        Return
    EndIf
    CKWTResolved = True
    CancelTimer(run + 1)
    CancelTimer(run + 3)
    If traveler && destination
        Debug.Trace("CKWT_ESCORT ShortWalk resolve success=" + success + " distance=" + traveler.GetDistance(destination) + " dead=" + traveler.IsDead() + " combat=" + traveler.IsInCombat() + " loaded=" + traveler.Is3DLoaded() + " package=" + traveler.GetCurrentPackage() + " stage=" + q.GetStage() + " actor=(" + traveler.GetPositionX() + "," + traveler.GetPositionY() + "," + traveler.GetPositionZ() + ") target=(" + destination.GetPositionX() + "," + destination.GetPositionY() + "," + destination.GetPositionZ() + ")")
    EndIf
    If q.IsRunning() && q.GetStage() == 10 && run == CKWTRun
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

Function CKWTFail(Int run)
    CKWTResolve(False, run)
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

Function CKWTCheck(Int run)
    Quest q = GetOwningQuest()
    If run != CKWTRun
        Return
    EndIf
    If q && q.IsStarting()
        StartTimer(0.1, run + 2)
        Return
    EndIf
    If !q || !q.IsRunning() || q.GetStage() != 10 || q.GetStageDone(100)
        CancelTimer(run + 1)
        CancelTimer(run + 3)
        If CKWTTraveler && !CKWTTraveler.IsDead()
            CKWTTraveler.EvaluatePackage(True)
        EndIf
        Return
    EndIf
    Actor traveler = GetActorRef()
    ObjectReference destination = Game.GetFormFromFile(310906, "Fallout4.esm") as ObjectReference
    If !traveler || traveler.IsDead() || !destination
        CKWTFail(run)
        Return
    EndIf
    If run != CKWTRun
        Return
    EndIf
    CKWTTraveler = traveler
    If CKWTAtDestination(traveler, destination)
        If q.IsRunning() && q.GetStage() == 10 && !traveler.IsDead()
            CKWTResolve(True, run)
        EndIf
        Return
    EndIf
    If CKWTResolved || run != CKWTRun
        Return
    EndIf
    If !CKWTStarted
        CKWTStarted = True
        StartTimer(60.0, run + 1)
        Debug.Trace("CKWT_ESCORT ShortWalk package_evaluate distance=" + traveler.GetDistance(destination))
        traveler.EvaluatePackage(True)
    EndIf
    If q.IsRunning() && q.GetStage() == 10 && !CKWTResolved && run == CKWTRun
        StartTimer(0.5, run + 3)
    EndIf
EndFunction

