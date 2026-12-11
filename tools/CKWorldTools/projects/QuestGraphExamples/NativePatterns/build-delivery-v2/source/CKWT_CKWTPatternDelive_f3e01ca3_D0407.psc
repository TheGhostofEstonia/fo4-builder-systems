Scriptname CKWT_CKWTPatternDelive_f3e01ca3_D0407 extends ReferenceAlias

Bool CKWTBusy = False
Bool CKWTDelivered = False

Event OnActivate(ObjectReference akActionRef)
    Quest q = GetOwningQuest()
    If CKWTBusy || CKWTDelivered || akActionRef != Game.GetPlayer() || !q || !q.IsRunning() || q.GetStage() != 20 || q.GetStageDone(100)
        Return
    EndIf
    CKWTBusy = True
    Form item = Game.GetFormFromFile(145206, "Fallout4.esm")
    Actor recipient = GetActorRef()
    Actor player = Game.GetPlayer()
    If item && recipient && !recipient.IsDead() && player.GetItemCount(item) >= 3
        int before = recipient.GetItemCount(item)
        int playerBefore = player.GetItemCount(item)
        If q.IsRunning() && q.GetStage() == 20 && !q.GetStageDone(100)
            player.RemoveItem(item, 3, True, recipient)
            If recipient.GetItemCount(item) >= before + 3 && player.GetItemCount(item) <= playerBefore - 3
                CKWTDelivered = True
                If q.IsRunning() && q.GetStage() == 20
                    q.SetStage(100)
                EndIf
            Else
                Debug.Notification("The delivery could not be confirmed. Check your inventory.")
            EndIf
        EndIf
    ElseIf item && player.GetItemCount(item) < 3
        Debug.Notification("You no longer have all the required delivery items.")
    EndIf
    CKWTBusy = False
EndEvent

