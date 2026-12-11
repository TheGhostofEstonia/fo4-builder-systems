Scriptname M7OreChunk extends ObjectReference

MiscObject Property Material Auto Const Mandatory
Bool claimed = false

Event OnActivate(ObjectReference akActionRef)
    Actor player = Game.GetPlayer()
    If akActionRef == player && !claimed
        claimed = true
        MiscObject ore = PickupOre()
        If !ore
            claimed = false
            Return
        EndIf
        player.AddItem(ore, 1)
        DisableNoWait()
        Delete()
    EndIf
EndEvent

MiscObject Function PickupOre()
    ; Loose chunks in older saves can retain the original scrap property.
    Int id = Material.GetFormID()
    If id == 0x6907C
        Return Game.GetFormFromFile(0x840, "UPTW_M7SeamCutter.esp") as MiscObject
    ElseIf id == 0xAEC63
        Return Game.GetFormFromFile(0x841, "UPTW_M7SeamCutter.esp") as MiscObject
    ElseIf id == 0x6907A
        Return Game.GetFormFromFile(0x842, "UPTW_M7SeamCutter.esp") as MiscObject
    EndIf
    Return Material
EndFunction
