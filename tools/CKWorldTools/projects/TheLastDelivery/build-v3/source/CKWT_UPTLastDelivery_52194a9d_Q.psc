;BEGIN FRAGMENT CODE - Do not edit anything between this and the end comment
Scriptname CKWT_UPTLastDelivery_52194a9d_Q extends Quest Hidden Const

;BEGIN FRAGMENT Fragment_Stage_0005_Item_00
Function Fragment_Stage_0005_Item_00()
;BEGIN CODE
SetObjectiveDisplayed(5)
SetActive()
Debug.MessageBox("CLINIC RECEIVING: One case short. Find the blue truck. Bring me the driver's copy, even if the bed is empty. - Ward")
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0010_Item_00
Function Fragment_Stage_0010_Item_00()
;BEGIN CODE
If IsObjectiveDisplayed(5)
    SetObjectiveCompleted(5)
EndIf
Actor ivo = Driver.GetActorRef()
Actor ward = Keeper.GetActorRef()
ivo.SetEssential(true)
ward.SetEssential(true)
ivo.SetRestrained(true)
ward.SetRestrained(true)
ivo.MoveTo(GroundCase, -30.0, -6.0, 4.0)
ward.MoveTo(ReceivingGate, -45.0, -34.0, 4.0)
Driver.GetActorRef().AddItem(TruckKeys, 1, true)
Game.GetPlayer().AddItem(Carbon, 1, true)
SetObjectiveDisplayed(10)
SetActive()
Debug.MessageBox("Clinic run 17. Six bundles loaded. Six received. Ivo Reed signed BOTH lines. A glass seal has snapped beneath the carbon sheet; more pieces lead off the tailgate.")
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0030_Item_00
Function Fragment_Stage_0030_Item_00()
;BEGIN CODE
SetObjectiveCompleted(10)
GroundCase.Disable()
Game.GetPlayer().AddItem(CaseItem, 1, false)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0035_Item_00
Function Fragment_Stage_0035_Item_00()
;BEGIN CODE
SetObjectiveDisplayed(35)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0040_Item_00
Function Fragment_Stage_0040_Item_00()
;BEGIN CODE
SetObjectiveCompleted(10)
GroundCase.Disable()
Driver.GetActorRef().AddItem(CaseItem, 1, true)
SetObjectiveDisplayed(40)
Driver.GetActorRef().SetRestrained(false)
Driver.GetActorRef().EvaluatePackage(true)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0044_Item_00
Function Fragment_Stage_0044_Item_00()
;BEGIN CODE
Driver.GetActorRef().MoveTo(Keeper.GetReference(), -60.0, 0.0, 0.0)
SetStage(45)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0045_Item_00
Function Fragment_Stage_0045_Item_00()
;BEGIN CODE
Actor ivo = Driver.GetActorRef()
ivo.SetRestrained(true)
ivo.MoveTo(Keeper.GetReference(), -65.0, 22.0, 0.0)
SetObjectiveCompleted(40)
SetObjectiveDisplayed(45)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0060_Item_00
Function Fragment_Stage_0060_Item_00()
;BEGIN CODE
SetObjectiveCompleted(35)
Game.GetPlayer().RemoveItem(Carbon, 1, true, Keeper.GetReference())
Debug.Notification("Ward files the carbon. 'He signed for six. I'll tell the clinic myself.'")
SetObjectiveDisplayed(65)
float now = Utility.GetCurrentGameTime()
float sunrise = Math.Floor(now) + 0.25
If sunrise <= now
    sunrise += 1.0
EndIf
Utility.WaitGameTime((sunrise - now) * 24.0)
SetStage(80)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0065_Item_00
Function Fragment_Stage_0065_Item_00()
;BEGIN CODE
Driver.GetActorRef().RemoveItem(CaseItem, 1, true, Keeper.GetReference())
Game.GetPlayer().RemoveItem(Carbon, 1, true, Keeper.GetReference())
SetObjectiveCompleted(45)
SetObjectiveDisplayed(65)
float now = Utility.GetCurrentGameTime()
float sunrise = Math.Floor(now) + 0.25
If sunrise <= now
    sunrise += 1.0
EndIf
Utility.WaitGameTime((sunrise - now) * 24.0)
SetStage(85)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0080_Item_00
Function Fragment_Stage_0080_Item_00()
;BEGIN CODE
Driver.GetActorRef().RemoveItem(TruckKeys, 1, true, Keeper.GetReference())
SetObjectiveCompleted(65)
SetObjectiveDisplayed(80)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0085_Item_00
Function Fragment_Stage_0085_Item_00()
;BEGIN CODE
Driver.GetActorRef().MoveTo(Keeper.GetReference(), -65.0, 22.0, 0.0)
SetObjectiveCompleted(65)
SetObjectiveDisplayed(85)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0100_Item_00
Function Fragment_Stage_0100_Item_00()
;BEGIN CODE
Keeper.GetActorRef().SetRestrained(false)
Driver.GetActorRef().SetRestrained(false)
SetObjectiveCompleted(80)
CompleteQuest()
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0110_Item_00
Function Fragment_Stage_0110_Item_00()
;BEGIN CODE
Keeper.GetActorRef().SetRestrained(false)
Driver.GetActorRef().SetRestrained(false)
SetObjectiveCompleted(85)
CompleteQuest()
;END CODE
EndFunction
;END FRAGMENT

;END FRAGMENT CODE - Do not edit anything between this and the begin comment

ReferenceAlias Property Driver Auto Const
ReferenceAlias Property Keeper Auto Const
ObjectReference Property GroundCase Auto Const
Form Property CaseItem Auto Const
Form Property TruckKeys Auto Const
Form Property Carbon Auto Const
ObjectReference Property ReceivingGate Auto Const

