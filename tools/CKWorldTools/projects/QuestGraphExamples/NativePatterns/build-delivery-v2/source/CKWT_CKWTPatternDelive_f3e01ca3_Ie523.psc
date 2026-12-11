Scriptname CKWT_CKWTPatternDelive_f3e01ca3_Ie523 extends ReferenceAlias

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
    UnregisterForAllEvents()
EndEvent

Event OnPlayerLoadGame()
    RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")
    CKWTCheck()
EndEvent

Event OnItemAdded(Form akBaseItem, int aiItemCount, ObjectReference akItemReference, ObjectReference akSourceContainer)
    CKWTCheck()
EndEvent

Event OnTimer(int aiTimerID)
    If aiTimerID == 2
        CKWTCheck()
    EndIf
EndEvent

Function CKWTCheck()
    Quest q = GetOwningQuest()
    If q && q.IsStarting()
        StartTimer(0.1, 2)
        Return
    EndIf
    Form item = Game.GetFormFromFile(145206, "Fallout4.esm")
    If !item
        Return
    EndIf
    If !q || !q.IsRunning() || q.GetStage() != 10 || q.GetStageDone(20)
        RemoveInventoryEventFilter(item)
        Return
    EndIf
    AddInventoryEventFilter(item)
    If Game.GetPlayer().GetItemCount(item) >= 3
        If q.IsRunning() && q.GetStage() == 10
            q.SetStage(20)
        EndIf
    EndIf
EndFunction

