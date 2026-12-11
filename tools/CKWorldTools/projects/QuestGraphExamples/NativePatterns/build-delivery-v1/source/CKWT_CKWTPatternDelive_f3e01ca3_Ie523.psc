Scriptname CKWT_CKWTPatternDelive_f3e01ca3_Ie523 extends ReferenceAlias

Event OnAliasInit()
    RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")
    CKWTCheck()
EndEvent

Event Quest.OnStageSet(Quest akSender, int auiStageID, int auiItemID)
    CKWTCheck()
EndEvent

Event OnAliasShutdown()
    UnregisterForAllEvents()
EndEvent

Event OnPlayerLoadGame()
    RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")
    CKWTCheck()
EndEvent

Event OnItemAdded(Form akBaseItem, int aiItemCount, ObjectReference akItemReference, ObjectReference akSourceContainer)
    CKWTCheck()
EndEvent

Function CKWTCheck()
    Quest q = GetOwningQuest()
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

