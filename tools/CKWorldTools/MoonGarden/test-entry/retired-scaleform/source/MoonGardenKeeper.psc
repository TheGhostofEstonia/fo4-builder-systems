Scriptname MoonGardenKeeper extends ReferenceAlias
Cell Property Garden Auto Const Mandatory
ObjectReference Property MinuteHand Auto Const Mandatory
ObjectReference Property HourHand Auto Const Mandatory

bool loading = false
string clip = ""
bool shown = false
int waitTicks = 0

Event OnInit()
    StartTimer(1.0)
EndEvent

Event OnPlayerLoadGame()
    loading = false
    clip = ""
    shown = false
    StartTimer(0.5)
EndEvent

Function PetalsLoaded(bool success, string menu, string parentPath, string path, string movie)
    loading = false
    If success
        clip = path
        shown = Game.GetPlayer().GetParentCell() == Garden
        UI.Set("HUDMenu", clip + ".visible", shown)
    EndIf
EndFunction

Event OnTimer(int timerId)
    If !UI.IsMenuOpen("HUDMenu")
        StartTimer(0.8)
        Return
    EndIf
    If Game.GetPlayer().GetParentCell() != Garden
        If shown && clip != ""
            UI.Set("HUDMenu", clip + ".visible", false)
            shown = false
        EndIf
        StartTimer(1.2)
        Return
    EndIf
    If clip == ""
        If !loading || waitTicks >= 12
            waitTicks = 0
            loading = UI.Load("HUDMenu", "root1", "MoonGardenPetals.swf", self, "PetalsLoaded")
        EndIf
        waitTicks += 1
    Else
        If !shown
            UI.Set("HUDMenu", clip + ".visible", true)
            shown = true
        EndIf
        Var reading = UI.Get("HUDMenu", clip + ".clockSeconds")
        If reading as string != "None" && reading as string != ""
            float seconds = reading as float
            MinuteHand.SetAngle(0.0, 0.0, (seconds - Math.Floor(seconds / 3600.0) * 3600.0) / 10.0)
            HourHand.SetAngle(0.0, 0.0, (seconds - Math.Floor(seconds / 43200.0) * 43200.0) / 120.0)
        Else
            clip = ""
            loading = false
        EndIf
    EndIf
    StartTimer(0.65)
EndEvent

