Scriptname CKWT_UPTLastDelivery_52194a9d_I1621 extends ReferenceAlias

Int CKWTRun = 0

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
    CancelTimer(CKWTRun + 1)
    CancelTimer(CKWTRun + 2)
    CancelTimer(CKWTRun + 3)
    UnregisterForAllEvents()
    RemoveAllInventoryEventFilters()
EndEvent

Event OnAliasReset()
    Int oldRun = CKWTRun
    CKWTRun += 3
    CancelTimer(oldRun + 1)
    CancelTimer(oldRun + 2)
    CancelTimer(oldRun + 3)
    UnregisterForAllEvents()
    RemoveAllInventoryEventFilters()
EndEvent

Event OnPlayerLoadGame()
    Int run = CKWTRun
    RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")
    CKWTCheck(run)
EndEvent

Event OnItemAdded(Form akBaseItem, int aiItemCount, ObjectReference akItemReference, ObjectReference akSourceContainer)
    CKWTCheck(CKWTRun)
EndEvent

Event OnTimer(int aiTimerID)
    Int run = CKWTRun
    If aiTimerID == run + 2
        CKWTCheck(run)
    EndIf
EndEvent

Function CKWTCheck(Int run)
    Quest q = GetOwningQuest()
    If run != CKWTRun
        Return
    EndIf
    If q && q.IsStarting()
        StartTimer(0.1, run + 2)
        Return
    EndIf
    Form item = Game.GetFormFromFile(2182, "UPTLastDelivery.esp")
    If !item
        Return
    EndIf
    If !q || !q.IsRunning() || q.GetStage() != 30 || q.GetStageDone(35)
        If run == CKWTRun
            RemoveInventoryEventFilter(item)
        EndIf
        Return
    EndIf
    If run != CKWTRun
        Return
    EndIf
    AddInventoryEventFilter(item)
    If Game.GetPlayer().GetItemCount(item) >= 1
        If q.IsRunning() && q.GetStage() == 30 && run == CKWTRun
            q.SetStage(35)
        EndIf
    EndIf
EndFunction

