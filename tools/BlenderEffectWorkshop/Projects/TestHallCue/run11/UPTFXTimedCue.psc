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

Float[] Property Starts Auto Const
{Optional timeline: seconds from activation, in ascending order. Equal start times are allowed.}

ObjectReference shutoff
Bool stopRequested

Event ObjectReference.OnActivate(ObjectReference akSender, ObjectReference akActionRef)
    If akActionRef == Game.GetPlayer() && akSender == shutoff
        stopRequested = True
        Debug.TraceUser("UPTFXCueQA", "shutoff t=" + Utility.GetCurrentRealTime() + " switch=" + akSender + " actor=" + akActionRef)
    EndIf
EndEvent

Event OnActivate(ObjectReference akActionRef)
    If akActionRef != Game.GetPlayer() || (!Bursts && !Effects)
        Return
    EndIf
    GoToState("Playing")
    Debug.OpenUserLog("UPTFXCueQA")
    Debug.TraceUser("UPTFXCueQA", "accepted t=" + Utility.GetCurrentRealTime() + " cue=" + Self)
    ObjectReference fallback = GetLinkedRef()
    ObjectReference chain = fallback
    If !fallback
        fallback = Self
    EndIf
    PlayAnimation("stage2")
    If Starts && Effects && Starts.Length == Effects.Length && Starts.Length > 0
        PlayBranches(fallback, chain)
        Debug.TraceUser("UPTFXCueQA", "rearmed t=" + Utility.GetCurrentRealTime())
        GoToState("")
        Return
    EndIf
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
        ObjectReference emitter = StartEmitter(origin, effect)
        If emitter
            Utility.Wait(hold)
            RemoveEmitter(emitter)
        EndIf
    EndIf
EndFunction

ObjectReference Function StartEmitter(ObjectReference origin, Form effect)
    ObjectReference emitter = origin.PlaceAtMe(effect, 1, False, True)
    If emitter
        emitter.MoveTo(origin)
        emitter.Enable()
        Debug.TraceUser("UPTFXCueQA", "on t=" + Utility.GetCurrentRealTime() + " ref=" + emitter + " effect=" + effect + " origin=" + origin)
    EndIf
    Return emitter
EndFunction

Function RemoveEmitter(ObjectReference emitter)
    emitter.Disable()
    Debug.TraceUser("UPTFXCueQA", "off t=" + Utility.GetCurrentRealTime() + " ref=" + emitter + " disabled=" + emitter.IsDisabled())
    emitter.Delete()
EndFunction

Function PlayBranches(ObjectReference fallback, ObjectReference chain)
    ; LinkCustom01 is a per-placement input. The unkeyworded link still targets the FX.
    Keyword switchLink = Game.GetFormFromFile(0x0005D5E6, "Fallout4.esm") as Keyword
    stopRequested = False
    If switchLink
        shutoff = GetLinkedRef(switchLink)
        If shutoff
            RegisterForRemoteEvent(shutoff, "OnActivate")
        EndIf
    EndIf
    PlayTimeline(Self, fallback, chain)
    If shutoff
        ObjectReference control = shutoff
        shutoff = None
        UnregisterForRemoteEvent(control, "OnActivate")
    EndIf
    ; The ending is committed once. Its clock starts at zero and the start
    ; console stays busy until that track has cleaned up its own emitters.
    Int outcomeLink = 0x0005D5E8 ; LinkCustom03: completed
    If stopRequested
        outcomeLink = 0x0005D5E7 ; LinkCustom02: shut off
    EndIf
    stopRequested = False
    Keyword link = Game.GetFormFromFile(outcomeLink, "Fallout4.esm") as Keyword
    If link
        UPTFXTimedCue ending = GetLinkedRef(link) as UPTFXTimedCue
        If ending && ending.Effects && ending.Starts && ending.Effects.Length == ending.Starts.Length
            PlayTimeline(ending, fallback, chain)
        EndIf
    EndIf
EndFunction

Function PlayTimeline(UPTFXTimedCue track, ObjectReference fallback, ObjectReference chain)
    Form[] trackEffects = track.Effects
    Float[] trackStarts = track.Starts
    Float[] trackDurations = track.Durations
    ObjectReference[] trackMarkers = track.Markers
    ; One playback stack owns the spawned references. No old timer can
    ; remove a newer playback's emitter. Waits pause with gameplay menus.
    Int count = trackEffects.Length
    ObjectReference[] live = new ObjectReference[count]
    Float[] ends = new Float[count]
    Int cursor = 0
    Int active = 0
    Float at = 0
    Float finish = 0
    While (cursor < count || active > 0) && !stopRequested
        ; Start all events on this beat before retiring emitters ending on it.
        While cursor < count && trackStarts[cursor] <= at && !stopRequested
            ObjectReference origin = fallback
            If trackMarkers && cursor < trackMarkers.Length && trackMarkers[cursor]
                origin = trackMarkers[cursor]
            ElseIf !trackMarkers && chain
                origin = chain
                chain = chain.GetLinkedRef()
            EndIf
            Form effect = trackEffects[cursor]
            Float hold = 0
            If trackDurations && cursor < trackDurations.Length
                hold = trackDurations[cursor]
            EndIf
            If (effect as Explosion) && !stopRequested
                ObjectReference burst = origin.PlaceAtMe(effect)
                Debug.TraceUser("UPTFXCueQA", "burst at=" + at + " t=" + Utility.GetCurrentRealTime() + " active=" + active + " ref=" + burst + " effect=" + effect)
            ElseIf (effect as MovableStatic) && !stopRequested
                live[cursor] = StartEmitter(origin, effect)
                If live[cursor]
                    If hold <= 0
                        hold = 3
                    EndIf
                    ends[cursor] = at + hold
                    active += 1
                EndIf
            EndIf
            If at + hold > finish
                finish = at + hold
            EndIf
            cursor += 1
        EndWhile
        Float nextTime = finish
        If cursor < count
            nextTime = trackStarts[cursor]
        EndIf
        Int j = 0
        While j < cursor
            If live[j]
                If ends[j] <= at
                    RemoveEmitter(live[j])
                    live[j] = None
                    active -= 1
                ElseIf ends[j] < nextTime
                    nextTime = ends[j]
                EndIf
            EndIf
            j += 1
        EndWhile
        If nextTime > at
            Float remaining = nextTime - at
            ; Only interruptible beats need short waits. A committed final burst
            ; keeps its full tail before the controller accepts another run.
            If shutoff && (cursor < count || active > 0)
                While remaining > 0.2 && !stopRequested
                    Utility.Wait(0.2)
                    remaining -= 0.2
                EndWhile
                If !stopRequested
                    Utility.Wait(remaining)
                EndIf
            Else
                Utility.Wait(remaining)
            EndIf
            at = nextTime
        EndIf
    EndWhile
    If stopRequested
        Int k = 0
        While k < cursor
            If live[k]
                RemoveEmitter(live[k])
            EndIf
            k += 1
        EndWhile
    EndIf
EndFunction
