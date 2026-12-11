Scriptname UPTFXTimedCue extends ObjectReference

Explosion[] Property Bursts Auto Const
{Explosion records in playback order.}
Float[] Property Delays Auto Const
{Seconds before each corresponding burst. Missing entries play immediately.}

Form[] Property Effects Auto Const
{Ordered movable statics and explosions. When empty, the legacy Bursts array is used.}
ObjectReference[] Property Markers Auto Const
{Optional per-step origins. Empty slots use the button's linked reference or the button.}
Float[] Property Durations Auto Const
{Seconds to show a movable static before removing it. Default is three seconds.}

Event OnActivate(ObjectReference akActionRef)
    Debug.OpenUserLog("UPTFXCueQA")
    Debug.TraceUser("UPTFXCueQA", "activate=" + self + " effects=" + Effects.Length + " markers=" + Markers.Length)
    If akActionRef != Game.GetPlayer() || (!Bursts && !Effects)
        Return
    EndIf
    GoToState("Playing")
    ObjectReference fallback = GetLinkedRef()
    ObjectReference chain = fallback
    If !fallback
        fallback = Self
    EndIf
    PlayAnimation("stage2")
    Int i = 0
    Int count
    If Effects && Effects.Length > 0
        count = Effects.Length
    Else
        count = Bursts.Length
    EndIf
    While i < count
        ObjectReference origin = fallback
        If Markers && i < Markers.Length && Markers[i]
            origin = Markers[i]
        ElseIf Effects && Effects.Length > 0 && !Markers && chain
            origin = chain
            chain = chain.GetLinkedRef()
        EndIf
        If Delays && i < Delays.Length
            If Delays[i] > 0
                Utility.Wait(Delays[i])
            EndIf
        EndIf
        If Effects && Effects.Length > 0
            PlayStep(origin, Effects[i], i)
        ElseIf Bursts[i]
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

Function PlayStep(ObjectReference origin, Form effect, Int i)
    If effect as Explosion
        ObjectReference spawned = origin.PlaceAtMe(effect)
        Debug.OpenUserLog("UPTFXCueQA")
        Debug.TraceUser("UPTFXCueQA", "start step=" + i + " t=" + Utility.GetCurrentRealTime() + " effect=" + effect + " ref=" + spawned + " marker=" + origin + " xyz=" + spawned.GetPositionX() + "," + spawned.GetPositionY() + "," + spawned.GetPositionZ())
    ElseIf effect as MovableStatic
        Float hold = 3.0
        If Durations && i < Durations.Length && Durations[i] > 0
            hold = Durations[i]
        EndIf
        ObjectReference emitter = origin.PlaceAtMe(effect, 1, False, True)
        If emitter
            emitter.MoveTo(origin)
            emitter.Enable()
            Debug.OpenUserLog("UPTFXCueQA")
            Debug.TraceUser("UPTFXCueQA", "start step=" + i + " t=" + Utility.GetCurrentRealTime() + " effect=" + effect + " ref=" + emitter + " marker=" + origin + " xyz=" + emitter.GetPositionX() + "," + emitter.GetPositionY() + "," + emitter.GetPositionZ())
            Utility.Wait(hold)
            emitter.Disable()
            Debug.TraceUser("UPTFXCueQA", "end step=" + i + " t=" + Utility.GetCurrentRealTime() + " ref=" + emitter + " disabled=" + emitter.IsDisabled())
            emitter.Delete()
        EndIf
    EndIf
EndFunction
