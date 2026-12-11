Scriptname CKWT_UPTLastDelivery_52194a9d_C5328 extends ReferenceAlias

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
        If q.GetStage() == 10
            Message menu = Game.GetFormFromFile(2304, "UPTLastDelivery.esp") as Message
            If menu && run == CKWTRun
                int selected = menu.Show()
                If q.IsRunning() && q.GetStage() == 10 && run == CKWTRun
                    If selected == 0
                        q.SetStage(30)
                    EndIf
                    If selected == 1
                        q.SetStage(40)
                    EndIf
                EndIf
            EndIf
        EndIf
        If q.GetStage() == 85
            Message menu = Game.GetFormFromFile(2305, "UPTLastDelivery.esp") as Message
            If menu && run == CKWTRun
                int selected = menu.Show()
                If q.IsRunning() && q.GetStage() == 85 && run == CKWTRun
                    If selected == 0
                        q.SetStage(110)
                    EndIf
                EndIf
            EndIf
        EndIf
    EndIf
    If run == CKWTRun
        CKWTBusy = False
    EndIf
EndEvent

