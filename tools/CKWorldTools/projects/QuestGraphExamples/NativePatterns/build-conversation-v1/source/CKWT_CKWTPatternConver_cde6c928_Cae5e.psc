Scriptname CKWT_CKWTPatternConver_cde6c928_Cae5e extends ReferenceAlias

Bool CKWTBusy = False

Event OnActivate(ObjectReference akActionRef)
    If CKWTBusy || akActionRef != Game.GetPlayer()
        Return
    EndIf
    CKWTBusy = True
    Quest q = GetOwningQuest()
    If q && q.IsRunning()
        If q.GetStage() == 10
            Message menu = Game.GetFormFromFile(2304, "CKWTPatternConversation.esp") as Message
            If menu
                int selected = menu.Show()
                If q.IsRunning() && q.GetStage() == 10
                    If selected == 0
                        q.SetStage(20)
                    EndIf
                    If selected == 1
                        q.SetStage(30)
                    EndIf
                EndIf
            EndIf
        EndIf
        If q.GetStage() == 20
            Message menu = Game.GetFormFromFile(2305, "CKWTPatternConversation.esp") as Message
            If menu
                int selected = menu.Show()
                If q.IsRunning() && q.GetStage() == 20
                    If selected == 0
                        q.SetStage(100)
                    EndIf
                    If selected == 1
                        q.SetStage(110)
                    EndIf
                EndIf
            EndIf
        EndIf
        If q.GetStage() == 30
            Message menu = Game.GetFormFromFile(2306, "CKWTPatternConversation.esp") as Message
            If menu
                int selected = menu.Show()
                If q.IsRunning() && q.GetStage() == 30
                    If selected == 0
                        q.SetStage(120)
                    EndIf
                    If selected == 1
                        q.SetStage(130)
                    EndIf
                EndIf
            EndIf
        EndIf
    EndIf
    CKWTBusy = False
EndEvent

