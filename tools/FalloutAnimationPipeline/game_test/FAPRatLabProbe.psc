Scriptname FAPRatLabProbe extends Actor

; Passive, bounded observations only. Native combat and movement control the rat.
Bool running = false
Int samples = 0

Function BeginProbe()
    If running
        Return
    EndIf
    running = true
    samples = 0
    Debug.Trace("FAP_RATLAB|loaded|" + Self)
    RegisterForAnimationEvent(Self, "HitFrame")
    RegisterForAnimationEvent(Self, "attackStop")
    RegisterForAnimationEvent(Self, "weaponSwing")
    RegisterForAnimationEvent(Self, "FootLeft")
    RegisterForAnimationEvent(Self, "FootRight")
    StartTimer(1.0, 1)
EndFunction

Event OnLoad()
    BeginProbe()
EndEvent

Event OnCellAttach()
    BeginProbe()
EndEvent

Event OnUnload()
    running = false
    CancelTimer(1)
EndEvent

Event OnCellDetach()
    running = false
    CancelTimer(1)
EndEvent

Event OnTimer(Int timerID)
    If timerID != 1 || !running || !Is3DLoaded()
        Return
    EndIf
    samples += 1
    Debug.Trace("FAP_RATLAB|sample|" + samples + "|" + GetPositionX() + "|" + GetPositionY() + "|" + GetPositionZ() + "|combat=" + IsInCombat() + "|dead=" + IsDead() + "|health=" + GetValue(Game.GetHealthAV()) + "|distance=" + GetDistance(Game.GetPlayer()))
    If samples < 120
        StartTimer(1.0, 1)
    Else
        running = false
        Debug.Trace("FAP_RATLAB|probe_complete")
    EndIf
EndEvent

Event OnAnimationEvent(ObjectReference source, String eventName)
    If running
        Debug.Trace("FAP_RATLAB|animation|" + eventName)
    EndIf
EndEvent

Event OnCombatStateChanged(Actor target, Int combatState)
    Debug.Trace("FAP_RATLAB|combat|" + combatState + "|target=" + target)
EndEvent

Event OnDeath(Actor killer)
    Debug.Trace("FAP_RATLAB|death|killer=" + killer)
EndEvent
