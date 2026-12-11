Scriptname FAPExterior_FAPExteriorDemo20261111 extends ObjectReference
{Experimental static-reference exterior handoff. Does not establish baked-NIF streaming or passenger support.}
GlobalVariable Property EpochDays Auto Const
Int Property SegmentIndex Auto Const
Float Property CycleSeconds = 37.182857 AutoReadOnly
Float Property TravelSeconds = 32.182857 AutoReadOnly
Float Property SpeedUnits = 350.000000 AutoReadOnly
Bool visible = false
Bool active = false
Event OnLoad()
    visible = !IsDisabled()
    active = true
    StartTimer(0.1, 1)
EndEvent
Event OnCellAttach()
    visible = !IsDisabled()
    active = true
    StartTimer(0.1, 1)
EndEvent
Event OnCellDetach()
    active = false
    CancelTimer(1)
    StopTranslation()
    Debug.Trace("FAP_EXTERIOR_STATE|FAPExteriorDemo20261111|" + SegmentIndex + "|detached|" + Utility.GetCurrentRealTime())
EndEvent
Float Function Scale()
    GlobalVariable value = Game.GetFormFromFile(0x3A, "Fallout4.esm") as GlobalVariable
    If value && value.GetValue() > 0.0
        Return value.GetValue()
    EndIf
    Return 20.0
EndFunction
Event OnTimer(Int timerID)
    If timerID != 1 || !active || EpochDays == None
        Return
    EndIf
    Float now = Utility.GetCurrentGameTime()
    If EpochDays.GetValue() <= 0.0
        If SegmentIndex == 0
            EpochDays.SetValue(now)
        Else
            StartTimer(0.1, 1)
            Return
        EndIf
    EndIf
    Float elapsed = (now - EpochDays.GetValue()) * 86400.0 / Scale()
    Float phase = elapsed - Math.Floor(elapsed / CycleSeconds) * CycleSeconds
    Float plannedX = 512.000000 + Math.Min(phase, TravelSeconds) * SpeedUnits
    Bool shouldShow = phase < TravelSeconds && ((SegmentIndex == 0 && plannedX < 6144.000000) || (SegmentIndex == 1 && plannedX >= 6144.000000))
    If shouldShow
        If !visible
            StopTranslation()
            SetPosition(plannedX, 2048.0, -10.500000)
            EnableNoWait()
            visible = true
            Debug.Trace("FAP_EXTERIOR_STATE|FAPExteriorDemo20261111|" + SegmentIndex + "|enabled|" + Utility.GetCurrentRealTime())
        EndIf
        Float nextX = Math.Min(plannedX + SpeedUnits * 0.2, 6144.000000)
        If SegmentIndex == 1
            nextX = Math.Min(plannedX + SpeedUnits * 0.2, 11776.000000)
        EndIf
        TranslateTo(nextX, 2048.0, -10.500000, 0.0, 0.0, 270.0, SpeedUnits)
        Debug.Trace("FAP_EXTERIOR|FAPExteriorDemo20261111|" + SegmentIndex + "|" + Utility.GetCurrentRealTime() + "|" + phase + "|" + GetPositionX() + "|" + GetPositionY() + "|" + GetPositionZ() + "|" + plannedX + "|" + Is3DLoaded())
    ElseIf visible
        StopTranslation()
        DisableNoWait()
        visible = false
        Debug.Trace("FAP_EXTERIOR_STATE|FAPExteriorDemo20261111|" + SegmentIndex + "|disabled|" + Utility.GetCurrentRealTime())
    EndIf
    StartTimer(0.1, 1)
EndEvent
