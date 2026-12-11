Scriptname CKWRoomAuthoringDemoLightCue extends ObjectReference
ObjectReference[] Property ControlledRefs Auto
Float[] Property StepTimes Auto
Bool[] Property StepEnabled Auto
Bool Property AutoStart = False Auto
Bool Property RestoreOnFinish = False Auto
Bool Property DebugLog = False Auto
Bool playing = False
Bool started = False
Bool[] baseline
Bool[] expected
Bool[] owned
Int cursor = 0
Float elapsed = 0.0
Float scheduled = 0.0

Event OnActivate(ObjectReference akActionRef)
    If playing
        CancelCue()
    Else
        StartCue()
    EndIf
EndEvent

Function StartCue()
    If playing || StepTimes.Length == 0 || StepTimes.Length != StepEnabled.Length
        Return
    EndIf
    baseline = new Bool[ControlledRefs.Length]
    expected = new Bool[ControlledRefs.Length]
    owned = new Bool[ControlledRefs.Length]
    Int i = 0
    While i < ControlledRefs.Length
        If ControlledRefs[i]
            baseline[i] = !ControlledRefs[i].IsDisabled()
            expected[i] = baseline[i]
            owned[i] = True
        EndIf
        i += 1
    EndWhile
    playing = True
    started = True
    cursor = 0
    elapsed = 0.0
    scheduled = 0.0
    AdvanceCue()
EndFunction

Function SetGroup(Bool enabled)
    Int i = 0
    While i < ControlledRefs.Length
        If ControlledRefs[i] && owned[i]
            If ControlledRefs[i].IsDisabled() == expected[i]
                ; Another owner changed this reference. Relinquish it.
                owned[i] = False
            Else
                If enabled
                    ControlledRefs[i].EnableNoWait(True)
                Else
                    ControlledRefs[i].DisableNoWait(True)
                EndIf
                expected[i] = enabled
            EndIf
        EndIf
        i += 1
    EndWhile
EndFunction

Function RestoreGroup()
    Int i = 0
    While i < ControlledRefs.Length
        If ControlledRefs[i] && owned[i] && ControlledRefs[i].IsDisabled() != expected[i]
            If baseline[i]
                ControlledRefs[i].EnableNoWait(True)
            Else
                ControlledRefs[i].DisableNoWait(True)
            EndIf
        EndIf
        i += 1
    EndWhile
EndFunction

Function AdvanceCue()
    If !playing
        Return
    EndIf
    While cursor < StepTimes.Length && StepTimes[cursor] <= elapsed
        If DebugLog
            Debug.Trace("CKWLightCue step=" + cursor + " enabled=" + StepEnabled[cursor] + " refs=" + ControlledRefs.Length)
        EndIf
        SetGroup(StepEnabled[cursor])
        cursor += 1
    EndWhile
    If cursor >= StepTimes.Length
        playing = False
        If RestoreOnFinish
            RestoreGroup()
        EndIf
    Else
        scheduled = StepTimes[cursor] - elapsed
        If scheduled < 0.01
            scheduled = 0.01
        EndIf
        StartTimer(scheduled, 1)
    EndIf
EndFunction

Event OnTimer(Int aiTimerID)
    If aiTimerID == 1 && playing
        elapsed += scheduled
        AdvanceCue()
    EndIf
EndEvent

Function CancelCue()
    CancelTimer(1)
    If playing
        playing = False
        RestoreGroup()
    EndIf
EndFunction

Event OnCellDetach()
    CancelCue()
EndEvent

Event OnLoad()
    ; An interrupted saved cue is cancelled, with compare-before-restore.
    ; Completed cues retain their final state; first load can auto-start once.
    CancelCue()
    If AutoStart && !started
        StartCue()
    EndIf
EndEvent
