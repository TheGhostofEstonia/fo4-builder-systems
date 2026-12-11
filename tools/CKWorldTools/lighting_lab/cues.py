"""Compile native light-group cue timelines; no runtime colour API is invented."""
import math


def validate_cue(cue, fixture_names):
    if cue is None:
        return None
    if not isinstance(cue, dict):
        raise ValueError('Cue must be an object')
    names, steps = cue.get('fixtures'), cue.get('steps')
    if not isinstance(names, list) or not 1 <= len(names) <= 64 or len(set(names)) != len(names) or any(n not in fixture_names for n in names):
        raise ValueError('Cue fixtures must name existing, unique fixture assemblies')
    if not isinstance(steps, list) or not 1 <= len(steps) <= 64:
        raise ValueError('A cue needs 1..64 steps')
    previous = -1
    for step in steps:
        if not isinstance(step, dict) or set(step) != {'at', 'enabled'}:
            raise ValueError('Each cue step needs only at (seconds) and enabled (boolean)')
        at = step['at']
        if isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at) or not 0 <= at <= 3600 or at < previous:
            raise ValueError('Cue times must be finite, ordered, and from 0 to 3600 seconds')
        if not isinstance(step['enabled'], bool):
            raise ValueError('Cue enabled must be true or false')
        previous = at
    for key in ('auto_start', 'restore_on_finish', 'debug_log'):
        if not isinstance(cue.get(key, False), bool):
            raise ValueError('Cue '+key+' must be true or false')
    return cue


def script_source(name):
    return '''Scriptname NAME extends ObjectReference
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
'''.replace('NAME', name, 1)
