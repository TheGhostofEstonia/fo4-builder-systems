Scriptname CKWT_CKWTNativeWorkflow_02dd6e14_Alias_0 extends ReferenceAlias

Bool Property Busy = False Auto Hidden

Event OnLocationChange(Location akOldLoc, Location akNewLoc)
    Quest q = GetOwningQuest()
    If !Busy && q && q.IsRunning() && q.GetStage() == 10 && !q.GetStageDone(20)
        Busy = True
        q.SetStage(20)
        Busy = False
    EndIf
EndEvent
