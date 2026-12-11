Scriptname FAPPublishedAnimation extends Actor

Idle Property PublishedIdle Auto
Float Property RepeatSeconds = 6.0 Auto
Float Property ClipSeconds = 4.0 Auto
Float Property StartDelay = 2.0 Auto
Bool Property RepeatPlayback = false Auto
String Property ReportTag = "Published" Auto
ObjectReference Property Destination Auto
Float startX
Float startY
Float startZ
Bool navigating = false

Event OnLoad()
    StartTimer(StartDelay, 1)
EndEvent
Event OnCellAttach()
    StartTimer(StartDelay, 1)
EndEvent
Event OnCellDetach()
    CancelTimer(1)
    CancelTimer(2)
EndEvent

Function PlayPublished()
    If navigating || !Is3DLoaded()
        Return
    EndIf
    CancelTimer(2)
    If Destination
        ; Normal navigation requires a reachable navmesh and uses the actor's locomotion.
        navigating = true
        Bool arrived = PathToReference(Destination, 0.0)
        navigating = false
        If !arrived
            Debug.Trace("FAP_NAV_FAILED|" + ReportTag)
            Return
        EndIf
    EndIf
    If !Is3DLoaded()
        Return
    EndIf
    startX = GetPositionX()
    startY = GetPositionY()
    startZ = GetPositionZ()
    Bool accepted = PlayIdle(PublishedIdle)
    Debug.Trace("FAP_PLAY|" + ReportTag + "|" + accepted)
    If accepted
        StartTimer(ClipSeconds, 2)
    EndIf
EndFunction

Event OnTimer(Int timerID)
    If !Is3DLoaded()
        Return
    EndIf
    If timerID == 1 && PublishedIdle
        PlayPublished()
        If RepeatPlayback
            StartTimer(RepeatSeconds, 1)
        EndIf
    ElseIf timerID == 2
        Debug.Trace("FAP_MOTION|" + ReportTag + "|" + startX + "|" + startY + "|" + startZ + "|" + GetPositionX() + "|" + GetPositionY() + "|" + GetPositionZ())
    EndIf
EndEvent
Event OnActivate(ObjectReference actionRef)
    If actionRef == Game.GetPlayer() && PublishedIdle
        CancelTimer(1)
        PlayPublished()
        If RepeatPlayback
            StartTimer(RepeatSeconds, 1)
        EndIf
    EndIf
EndEvent
