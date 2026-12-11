Scriptname UPTFXTimedCue extends ObjectReference

Explosion[] Property Bursts Auto Const
{Explosion records in playback order.}
Float[] Property Delays Auto Const
{Seconds before each corresponding burst. Missing entries play immediately.}

Event OnActivate(ObjectReference akActionRef)
    If akActionRef != Game.GetPlayer() || !Bursts
        Return
    EndIf
    GoToState("Playing")
    ObjectReference origin = GetLinkedRef()
    If !origin
        origin = Self
    EndIf
    PlayAnimation("stage2")
    Int i = 0
    While i < Bursts.Length
        If Delays && i < Delays.Length
            If Delays[i] > 0
                Utility.Wait(Delays[i])
            EndIf
        EndIf
        If Bursts[i]
            ObjectReference spawned = origin.PlaceAtMe(Bursts[i])
            Debug.OpenUserLog("UPTFXCueQA")
            Debug.TraceUser("UPTFXCueQA", "step=" + i + " time=" + Utility.GetCurrentRealTime() + " effect=" + Bursts[i] + " spawned=" + spawned + " origin=" + origin)
        EndIf
        i += 1
    EndWhile
    GoToState("")
EndEvent

State Playing
    Event OnActivate(ObjectReference akActionRef)
    EndEvent
EndState
