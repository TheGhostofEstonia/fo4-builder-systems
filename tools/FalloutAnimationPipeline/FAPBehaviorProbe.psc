Scriptname FAPBehaviorProbe extends Actor

String Property ReportTag Auto
String[] Property Commands Auto
Idle[] Property EventIdles Auto
Action[] Property EventActions Auto
String[] Property EnteredEvents Auto
String[] Property ResetAfterEvents Auto
Bool Property TrackPathMotion = False Auto
Float Property StepSeconds = 10.0 Auto
Bool Property UseSubgraphs = True Auto
Int nextCommand = 0
Bool graphInitialized = False
Bool homeCaptured = False
Float homeX
Float homeY
Float homeZ
Float homeYaw

Event OnLoad()
    BlockActivation(True, False)
    StartTimer(3.0, 1)
EndEvent

Event OnCellAttach()
    BlockActivation(True, False)
    StartTimer(3.0, 1)
EndEvent

Event OnCellDetach()
    CancelTimer(1)
    CancelTimer(2)
    CancelTimer(3)
    Int index = 0
    While index < EnteredEvents.Length
        UnregisterForAnimationEvent(Self, EnteredEvents[index])
        index += 1
    EndWhile
EndEvent

Event OnTimer(Int timerID)
    If timerID == 2 && homeCaptured && Is3DLoaded()
        Debug.Trace("FAP_PATH_END|" + ReportTag + "|" + GetPositionX() + "|" + GetPositionY() + "|" + GetPositionZ() + "|" + GetAngleZ())
        SetPosition(homeX, homeY, homeZ)
        SetAngle(0.0, 0.0, homeYaw)
        Debug.Trace("FAP_PATH_RESET|" + ReportTag + "|" + GetPositionX() + "|" + GetPositionY() + "|" + GetPositionZ() + "|" + GetAngleZ())
    ElseIf timerID == 3 && Is3DLoaded() && TrackPathMotion
        Debug.Trace("FAP_PATH_SAMPLE|" + ReportTag + "|" + GetPositionX() + "|" + GetPositionY() + "|" + GetPositionZ() + "|" + GetAngleZ())
        StartTimer(0.5, 3)
    EndIf
    If timerID == 1 && !Is3DLoaded()
        StartTimer(1.0, 1)
        Return
    EndIf
    If timerID == 1 && Is3DLoaded() && Commands.Length > 0
        If !homeCaptured
            homeX = GetPositionX()
            homeY = GetPositionY()
            homeZ = GetPositionZ()
            homeYaw = GetAngleZ()
            homeCaptured = True
            Debug.Trace("FAP_PATH_HOME|" + ReportTag + "|" + homeX + "|" + homeY + "|" + homeZ + "|" + homeYaw)
        EndIf
        If TrackPathMotion
            StartTimer(0.5, 3)
        EndIf
        Int index = 0
        While index < EnteredEvents.Length
            Bool registered = RegisterForAnimationEvent(Self, EnteredEvents[index])
            Debug.Trace("FAPBehaviorProbe[" + ReportTag + "]: register " + EnteredEvents[index] + " = " + registered)
            index += 1
        EndWhile
        If UseSubgraphs && !graphInitialized
            AttemptAnimationSetSwitch()
            Bool refreshed = ChangeAnimArchetype(None)
            Bool initialized = PlayIdle(EventIdles[0])
            Debug.Trace("FAPBehaviorProbe[" + ReportTag + "]: INITIALIZE archetype=" + refreshed + " rootIdle=" + initialized)
            graphInitialized = True
            Utility.Wait(0.5)
        EndIf
        Debug.Trace("FAPBehaviorProbe[" + ReportTag + "]: REQUEST " + Commands[nextCommand])
        If UseSubgraphs
            PlaySubGraphAnimation(Commands[nextCommand])
            Debug.Trace("FAPBehaviorProbe[" + ReportTag + "]: ROUTE subgraph")
        Else
            Bool accepted = PlayIdle(EventIdles[nextCommand])
            Debug.Trace("FAPBehaviorProbe[" + ReportTag + "]: accepted = " + accepted)
        EndIf
        nextCommand = (nextCommand + 1) % Commands.Length
        StartTimer(StepSeconds, 1)
    EndIf
EndEvent

Event OnAnimationEvent(ObjectReference source, String eventName)
    If source == Self
        Debug.Trace("FAPBehaviorProbe[" + ReportTag + "]: ENTERED " + eventName)
        Int index = 0
        While index < ResetAfterEvents.Length
            If eventName == ResetAfterEvents[index]
                ; Let the return-to-idle blend finish before restoring the actor.
                StartTimer(0.35, 2)
            EndIf
            index += 1
        EndWhile
    EndIf
EndEvent

Event OnActivate(ObjectReference actionRef)
    If actionRef == Game.GetPlayer()
        Debug.Trace("FAPBehaviorProbe[" + ReportTag + "]: Automatic probe running; activation did not restart the clip sequence")
    EndIf
EndEvent
