Scriptname Start_UPTLDManifest extends ObjectReference
Quest Property Story Auto Const
Event OnActivate(ObjectReference who)
    If who == Game.GetPlayer() && Story.GetStage() < 10 && !Story.IsCompleted()
        Story.SetStage(10)
    EndIf
EndEvent
