Scriptname CKWT_CKWTNativeWorkflo_c7decd68_A0 extends ReferenceAlias

Bool Property Busy = False Auto Hidden

Event OnLocationChange(Location akOldLoc, Location akNewLoc)
    Quest q = GetOwningQuest()
    If !Busy && q && q.IsRunning() && q.GetStage() == 10 && !q.GetStageDone(20)
        Busy = True
        q.SetStage(20)
        Busy = False
    EndIf
EndEvent
