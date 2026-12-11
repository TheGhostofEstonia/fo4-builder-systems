Scriptname Start_UPTLDGateBoard extends ObjectReference
Quest Property Story Auto Const
Event OnActivate(ObjectReference who)
    If who == Game.GetPlayer() && Story.GetStage() < 5 && !Story.IsCompleted()
        Story.SetStage(5)
    EndIf
EndEvent
