Scriptname CKWT_UPTLastDelivery_52194a9d_Ce028 extends ReferenceAlias

Int CKWTRun = 0

Bool CKWTBusy = False

Event OnAliasReset()
    Int oldRun = CKWTRun
    CKWTRun += 3
    CKWTBusy = False
    CancelTimer(oldRun + 1)
    CancelTimer(oldRun + 2)
    CancelTimer(oldRun + 3)
    UnregisterForAllEvents()
EndEvent

Event OnActivate(ObjectReference akActionRef)
    Int run = CKWTRun
    If akActionRef != Game.GetPlayer()
        Return
    EndIf
    If CKWTBusy || run != CKWTRun
        Return
    EndIf
    CKWTBusy = True
    Quest q = GetOwningQuest()
    If q && q.IsRunning()
        If q.GetStage() == 45
            Message menu = Game.GetFormFromFile(2306, "UPTLastDelivery.esp") as Message
            If menu && run == CKWTRun
                int selected = menu.Show()
                If q.IsRunning() && q.GetStage() == 45 && run == CKWTRun
                    If selected == 0
                        q.SetStage(65)
                    EndIf
                EndIf
            EndIf
        EndIf
        If q.GetStage() == 80
            Message menu = Game.GetFormFromFile(2307, "UPTLastDelivery.esp") as Message
            If menu && run == CKWTRun
                int selected = menu.Show()
                If q.IsRunning() && q.GetStage() == 80 && run == CKWTRun
                    If selected == 0
                        q.SetStage(100)
                    EndIf
                EndIf
            EndIf
        EndIf
    EndIf
    If run == CKWTRun
        CKWTBusy = False
    EndIf
EndEvent

