Scriptname M7ThermalController extends ReferenceAlias
Weapon Property Cutter Auto Const Mandatory
Ammo Property CellAmmo Auto Const Mandatory
InputEnableLayer gate
ObjectReference renderer
Bool creating = false



Function PrepareRenderer()
    If creating
        Return
    EndIf
    creating = true
    Actor operator = Game.GetPlayer()
    If !renderer
        Form effect = Game.GetFormFromFile(0x812, "UPTW_M7SeamCutter.esp")
        renderer = operator.PlaceAtMe(effect, 1, true, false, false)
        If renderer
            renderer.BlockActivation(true, true)
        EndIf
    Else
        renderer.MoveTo(operator)
    EndIf
    If renderer
        M7Optics.BindRenderer(renderer)
    EndIf
    creating = false
EndFunction

Event OnItemEquipped(Form akBaseObject, ObjectReference akReference)
    If akBaseObject == Cutter
        PrepareRenderer()
    EndIf
EndEvent

Event OnPlayerLoadGame()
    ; Older prototype saves can contain a temporary fighting-input layer.
    CancelTimer()
    If gate
        gate.Delete()
        gate = None
    EndIf
    If UI.IsMenuOpen("M7ThermalMenu")
        UI.CloseMenu("M7ThermalMenu")
    EndIf
    creating = false
    If Game.GetPlayer().GetEquippedWeapon() == Cutter
        PrepareRenderer()
    EndIf
EndEvent

Event OnCellLoad()
    If Game.GetPlayer().GetEquippedWeapon() == Cutter
        PrepareRenderer()
    EndIf
EndEvent
