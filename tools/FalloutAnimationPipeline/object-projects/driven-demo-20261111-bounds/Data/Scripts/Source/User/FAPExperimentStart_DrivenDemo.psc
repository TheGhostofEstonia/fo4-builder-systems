Scriptname FAPExperimentStart_DrivenDemo extends Quest
ObjectReference Property Target Auto Const
Bool Property ActivateTarget = true Auto Const
Float Property OffsetX Auto Const
Float Property OffsetY Auto Const
Float Property OffsetZ = 25.0 Auto Const
Bool queued = false
Bool placed = false
Int attempts = 0
Function QueueStart()
    If !queued
        queued = true
        Debug.Trace("FAP_EXPERIMENT_START|FAPExperimentStart_DrivenDemo|queued")
        StartTimer(3.0, 1)
    EndIf
EndFunction
Event OnInit()
    QueueStart()
EndEvent
Event OnQuestInit()
    QueueStart()
EndEvent
Event OnTimer(Int timerID)
    If timerID != 1 || Target == None
        Return
    EndIf
    If !placed
        placed = true
        Game.GetPlayer().MoveTo(Target, OffsetX, OffsetY, OffsetZ, false)
        Debug.Trace("FAP_EXPERIMENT_START|FAPExperimentStart_DrivenDemo|player moved to target")
        StartTimer(1.0, 1)
        Return
    EndIf
    attempts += 1
    Debug.Trace("FAP_EXPERIMENT_START|FAPExperimentStart_DrivenDemo|3D=" + Target.Is3DLoaded())
    If Target.Is3DLoaded()
        If ActivateTarget
            Bool accepted = Target.Activate(Game.GetPlayer())
            Debug.Trace("FAP_EXPERIMENT_START|FAPExperimentStart_DrivenDemo|activation=" + accepted)
        EndIf
        Stop()
    ElseIf attempts < 30
        StartTimer(1.0, 1)
    Else
        Debug.Trace("FAP_EXPERIMENT_START|FAPExperimentStart_DrivenDemo|3D load timeout")
        Stop()
    EndIf
EndEvent
