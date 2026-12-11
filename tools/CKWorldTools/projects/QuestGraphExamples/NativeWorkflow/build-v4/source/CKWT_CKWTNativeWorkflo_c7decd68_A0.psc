Scriptname CKWT_CKWTNativeWorkflo_c7decd68_A0 extends ReferenceAlias

Bool Property Busy = False Auto Hidden

Location Property CKWTDestination Auto Const

Event OnLocationChange(Location akOldLoc, Location akNewLoc)
    Quest q = GetOwningQuest()
    If !Busy && q && q.IsRunning() && q.GetStage() == 10 && !q.GetStageDone(20) && akNewLoc && CKWTDestination && (akNewLoc == CKWTDestination || CKWTDestination.IsChild(akNewLoc))
        Busy = True
        q.SetStage(20)
        Busy = False
    EndIf
EndEvent
