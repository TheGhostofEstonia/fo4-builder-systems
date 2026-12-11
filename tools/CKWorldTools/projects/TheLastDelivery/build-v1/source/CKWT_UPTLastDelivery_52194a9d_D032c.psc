Scriptname CKWT_UPTLastDelivery_52194a9d_D032c extends ReferenceAlias

Int CKWTRun = 0

Bool CKWTBusy = False
Bool CKWTDelivered = False

Event OnAliasReset()
    Int oldRun = CKWTRun
    CKWTRun += 3
    CKWTBusy = False
    CKWTDelivered = False
    CancelTimer(oldRun + 1)
    CancelTimer(oldRun + 2)
    CancelTimer(oldRun + 3)
    UnregisterForAllEvents()
EndEvent

Event OnActivate(ObjectReference akActionRef)
    Int run = CKWTRun
    Quest q = GetOwningQuest()
    If akActionRef != Game.GetPlayer() || !q || !q.IsRunning() || q.GetStage() != 35 || q.GetStageDone(60)
        Return
    EndIf
    If CKWTBusy || CKWTDelivered || run != CKWTRun
        Return
    EndIf
    CKWTBusy = True
    Form item = Game.GetFormFromFile(2182, "UPTLastDelivery.esp")
    Actor recipient = GetActorRef()
    Actor player = Game.GetPlayer()
    If item && recipient && !recipient.IsDead() && player.GetItemCount(item) >= 1
        int before = recipient.GetItemCount(item)
        int playerBefore = player.GetItemCount(item)
        If q.IsRunning() && q.GetStage() == 35 && !q.GetStageDone(60) && run == CKWTRun
            player.RemoveItem(item, 1, True, recipient)
            If recipient.GetItemCount(item) >= before + 1 && player.GetItemCount(item) <= playerBefore - 1 && run == CKWTRun
                CKWTDelivered = True
                If q.IsRunning() && q.GetStage() == 35 && run == CKWTRun
                    q.SetStage(60)
                EndIf
            Else
                Debug.Notification("The delivery could not be confirmed. Check your inventory.")
            EndIf
        EndIf
    ElseIf item && player.GetItemCount(item) < 1
        Debug.Notification("You no longer have all the required delivery items.")
    EndIf
    If run == CKWTRun
        CKWTBusy = False
    EndIf
EndEvent

