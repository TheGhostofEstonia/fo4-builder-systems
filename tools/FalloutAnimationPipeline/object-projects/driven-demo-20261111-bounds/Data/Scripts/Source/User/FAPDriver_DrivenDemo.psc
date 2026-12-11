Scriptname FAPDriver_DrivenDemo extends ObjectReference
Float Property OriginX Auto Const
Float Property OriginY Auto Const
Float Property OriginZ Auto Const
String Property ParkedSequence = "FAPObjectParked" Auto Const
Form Property ThrottleControlBase Auto Const
Form Property CoastControlBase Auto Const
Form Property BrakeControlBase Auto Const
Form Property StopControlBase Auto Const
ObjectReference[] Property RouteMarkers Auto Const
Float[] Arc
Float[] PX
Float[] PY
Float[] PZ
Float[] Yaw
Float[] Stops
Float[] RedAt
Float[] RedStart
Float[] RedEnd
Float distanceM = 0.0
Float speedM = 0.0
Float previousReal
Float scheduleEpoch
Float stopAt = -1.0
Int notch = 0
Int wheelTier = -1
Bool active = false
Bool dwelling = false
Bool scheduleSynchronized = false
Function Setup()
    Arc = new Float[16]
    Arc[0] = 0.000000
    Arc[1] = 2.000000
    Arc[2] = 4.000000
    Arc[3] = 6.000000
    Arc[4] = 8.000000
    Arc[5] = 10.000000
    Arc[6] = 12.000000
    Arc[7] = 14.000000
    Arc[8] = 16.000000
    Arc[9] = 18.000000
    Arc[10] = 20.000000
    Arc[11] = 22.000000
    Arc[12] = 24.000000
    Arc[13] = 26.000000
    Arc[14] = 28.000000
    Arc[15] = 30.000000
    PX = new Float[16]
    PX[0] = 0.000000
    PX[1] = 0.000000
    PX[2] = 0.000000
    PX[3] = 0.000000
    PX[4] = 0.000000
    PX[5] = 0.000000
    PX[6] = 0.000000
    PX[7] = 0.000000
    PX[8] = 0.000000
    PX[9] = 0.000000
    PX[10] = 0.000000
    PX[11] = 0.000000
    PX[12] = 0.000000
    PX[13] = 0.000000
    PX[14] = 0.000000
    PX[15] = 0.000000
    PY = new Float[16]
    PY[0] = 0.000000
    PY[1] = 140.000000
    PY[2] = 280.000000
    PY[3] = 420.000000
    PY[4] = 560.000000
    PY[5] = 700.000000
    PY[6] = 840.000000
    PY[7] = 980.000000
    PY[8] = 1120.000000
    PY[9] = 1260.000000
    PY[10] = 1400.000000
    PY[11] = 1540.000000
    PY[12] = 1680.000000
    PY[13] = 1820.000000
    PY[14] = 1960.000000
    PY[15] = 2100.000000
    PZ = new Float[16]
    PZ[0] = 0.000000
    PZ[1] = 0.000000
    PZ[2] = 0.000000
    PZ[3] = 0.000000
    PZ[4] = 0.000000
    PZ[5] = 0.000000
    PZ[6] = 0.000000
    PZ[7] = 0.000000
    PZ[8] = 0.000000
    PZ[9] = 0.000000
    PZ[10] = 0.000000
    PZ[11] = 0.000000
    PZ[12] = 0.000000
    PZ[13] = 0.000000
    PZ[14] = 0.000000
    PZ[15] = 0.000000
    Yaw = new Float[16]
    Yaw[0] = -0.000000
    Yaw[1] = 0.000000
    Yaw[2] = 0.000000
    Yaw[3] = 0.000000
    Yaw[4] = 0.000000
    Yaw[5] = 0.000000
    Yaw[6] = 0.000000
    Yaw[7] = 0.000000
    Yaw[8] = 0.000000
    Yaw[9] = 0.000000
    Yaw[10] = 0.000000
    Yaw[11] = 0.000000
    Yaw[12] = 0.000000
    Yaw[13] = 0.000000
    Yaw[14] = 0.000000
    Yaw[15] = 0.000000
    Stops = new Float[2]
    Stops[0] = 0.000000
    Stops[1] = 30.000000
    RedAt = new Float[0]
    RedStart = new Float[0]
    RedEnd = new Float[0]
EndFunction
Float Function Scale()
    GlobalVariable value = Game.GetFormFromFile(0x3A, "Fallout4.esm") as GlobalVariable
    If value && value.GetValue() > 0.0
        Return value.GetValue()
    EndIf
    Return 20.0
EndFunction
; The timetable controller must call this whenever its baked cycle starts/resynchronizes.
Function SetScheduleEpoch(Float days)
    scheduleEpoch = days
    scheduleSynchronized = true
EndFunction
Event OnLoad()
    Setup()
    notch = 0
    wheelTier = -1
    speedM = 0.0
    active = true
    dwelling = false
    scheduleSynchronized = false
    SetMotionType(Motion_Keyframed)
    If ParkedSequence != ""
        PlayGamebryoAnimation(ParkedSequence, true, 0.0)
    EndIf
    previousReal = Utility.GetCurrentRealTime()
    StartTimer(0.25, 1)
EndEvent
Event OnActivate(ObjectReference actionRef)
    If actionRef == None
        Return
    EndIf
    Form control = actionRef.GetBaseObject()
    If ThrottleControlBase && control == ThrottleControlBase
        If notch < 0
            notch = 0
        EndIf
        notch += 1
        If notch > 3
            notch = 3
        EndIf
    ElseIf CoastControlBase && control == CoastControlBase
        notch = 0
    ElseIf BrakeControlBase && control == BrakeControlBase
        notch = -1
    ElseIf StopControlBase && control == StopControlBase
        RequestStationStop()
        Return
    ElseIf actionRef == Game.GetPlayer()
        notch += 1
        If notch > 3
            notch = -1
        EndIf
    Else
        RequestStationStop()
        Return
    EndIf
    Debug.Notification("Train notch " + notch + " (-1 brake, 0 coast, 1-3 power)")
EndEvent
Function RequestStationStop()
    Int i = 0
    stopAt = -1.0
    While i < Stops.Length
        If Stops[i] > distanceM + 0.25 && (stopAt < 0.0 || Stops[i] < stopAt)
            stopAt = Stops[i]
        EndIf
        i += 1
    EndWhile
    Debug.Notification("Train: next platform stop requested")
EndFunction
Float Function RedBoundary()
    Float nearest = 30.000000
    Float phase = 0.0
    If scheduleSynchronized
        phase = (Utility.GetCurrentGameTime() - scheduleEpoch) * 86400.0 / Scale()
        phase = phase - Math.Floor(phase / 44.000000) * 44.000000
    EndIf
    Int i = 0
    While i < RedAt.Length
        Bool red = !scheduleSynchronized || (phase >= RedStart[i] && phase < RedEnd[i])
        Float boundary = RedAt[i] - 7.000000
        If red && boundary >= distanceM && boundary < nearest
            nearest = boundary
        EndIf
        i += 1
    EndWhile
    Return nearest
EndFunction
Function Wheels()
    Int tier = 0
    String sequence = "WheelsStop"
    If speedM > 8.000000 * 0.75
        tier = 3
        sequence = "WheelsFast"
    ElseIf speedM > 8.000000 * 0.35
        tier = 2
        sequence = "WheelsMedium"
    ElseIf speedM > 0.02
        tier = 1
        sequence = "WheelsSlow"
    EndIf
    If tier != wheelTier
        wheelTier = tier
        PlayGamebryoAnimation(sequence, true, 0.0)
    EndIf
EndFunction
Function PositionCar()
    Int i = 0
    While i < Arc.Length - 2 && distanceM > Arc[i + 1]
        i += 1
    EndWhile
    Float u = (distanceM - Arc[i]) / (Arc[i + 1] - Arc[i])
    Float targetX = OriginX + PX[i] + (PX[i + 1] - PX[i]) * u
    Float targetY = OriginY + PY[i] + (PY[i + 1] - PY[i]) * u
    Float targetZ = OriginZ + PZ[i] + (PZ[i + 1] - PZ[i]) * u
    If RouteMarkers.Length == Arc.Length && RouteMarkers[i] && RouteMarkers[i + 1]
        targetX = RouteMarkers[i].GetPositionX() + (RouteMarkers[i + 1].GetPositionX() - RouteMarkers[i].GetPositionX()) * u
        targetY = RouteMarkers[i].GetPositionY() + (RouteMarkers[i + 1].GetPositionY() - RouteMarkers[i].GetPositionY()) * u
        targetZ = RouteMarkers[i].GetPositionZ() + (RouteMarkers[i + 1].GetPositionZ() - RouteMarkers[i].GetPositionZ()) * u
    EndIf
    Float angle = Yaw[i] + (Yaw[i + 1] - Yaw[i]) * u
    Float dx = targetX - GetPositionX()
    Float dy = targetY - GetPositionY()
    Float dz = targetZ - GetPositionZ()
    Float travel = Math.Sqrt(dx * dx + dy * dy + dz * dz)
    If travel > 0.05
        TranslateTo(targetX, targetY, targetZ, 0, 0, angle, Math.Max(0.1, travel / 0.25), 180.0)
    ElseIf speedM <= 0.01
        StopTranslation()
    EndIf
EndFunction
Function Tick()
    Float now = Utility.GetCurrentRealTime()
    Float dt = Math.Max(0.001, Math.Min(0.5, now - previousReal))
    previousReal = now
    Float desired = speedM
    If notch < 0
        desired = 0.0
    ElseIf notch > 0
        desired = 8.000000 * notch / 3.0
    EndIf
    Float boundary = RedBoundary()
    If stopAt >= distanceM && stopAt < boundary
        boundary = stopAt
    EndIf
    Float remaining = Math.Max(0.0, boundary - distanceM)
    desired = Math.Min(desired, Math.Sqrt(2.0 * 1.000000 * remaining))
    Float oldSpeed = speedM
    If desired < speedM
        speedM = Math.Max(desired, speedM - 1.000000 * dt)
    Else
        speedM = Math.Min(desired, speedM + 0.500000 * dt)
    EndIf
    distanceM += (oldSpeed + speedM) * dt / 2.0
    If distanceM >= boundary
        distanceM = boundary
        speedM = 0.0
        If stopAt >= 0.0 && Math.Abs(stopAt - boundary) < 0.01
            stopAt = -1.0
            notch = 0
            dwelling = true
            PlayGamebryoAnimation("DoorOpen", true, 0.0)
            StartTimer(4.0, 2)
        EndIf
    EndIf
    PositionCar()
    Wheels()
    Debug.Trace("FAP_DRIVER|FAPDriver_DrivenDemo|" + distanceM + "|" + speedM + "|" + notch)
EndFunction
Event OnTimer(Int timerID)
    If timerID == 1 && active
        If !dwelling
            Tick()
        Else
            previousReal = Utility.GetCurrentRealTime()
        EndIf
        StartTimer(0.25, 1)
    ElseIf timerID == 2
        PlayGamebryoAnimation("DoorClose", true, 0.0)
        dwelling = false
    EndIf
EndEvent
Event OnCellDetach()
    active = false
    speedM = 0.0
    notch = 0
    CancelTimer(1)
    CancelTimer(2)
    StopTranslation()
EndEvent
