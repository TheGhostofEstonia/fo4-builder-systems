Scriptname CKWT_CKWTNativeGraphTe_79d36168_A0 extends ReferenceAlias

Bool Property Busy = False Auto Hidden

Event OnActivate(ObjectReference akActionRef)
    Quest q = GetOwningQuest()
    If !Busy && q && q.IsRunning() && q.GetStage() == 10 && !q.GetStageDone(20) && akActionRef == Game.GetPlayer()
        Busy = True
        q.SetStage(20)
        Busy = False
    EndIf
EndEvent

Event OnTriggerEnter(ObjectReference akActionRef)
    Quest q = GetOwningQuest()
    If !Busy && q && q.IsRunning() && q.GetStage() == 10 && !q.GetStageDone(20) && akActionRef == Game.GetPlayer()
        Busy = True
        q.SetStage(20)
        Busy = False
    EndIf
EndEvent

Event OnDeath(Actor akKiller)
    Quest q = GetOwningQuest()
    If !Busy && q && q.IsRunning() && q.GetStage() == 10 && !q.GetStageDone(20) && akKiller == Game.GetPlayer()
        Busy = True
        q.SetStage(20)
        Busy = False
    EndIf
EndEvent

Event OnContainerChanged(ObjectReference akNewContainer, ObjectReference akOldContainer)
    Quest q = GetOwningQuest()
    If !Busy && q && q.IsRunning() && q.GetStage() == 10 && !q.GetStageDone(20) && akNewContainer == Game.GetPlayer()
        Busy = True
        q.SetStage(20)
        Busy = False
    EndIf
EndEvent

Event OnLocationChange(Location akOldLoc, Location akNewLoc)
    Quest q = GetOwningQuest()
    If !Busy && q && q.IsRunning() && q.GetStage() == 10 && !q.GetStageDone(20)
        Busy = True
        q.SetStage(20)
        Busy = False
    EndIf
EndEvent
