;BEGIN FRAGMENT CODE - Do not edit anything between this and the end comment
Scriptname CKWT_CKWTNativeWorkflo_c7decd68_Q extends Quest Hidden

;BEGIN FRAGMENT Fragment_Stage_0010_Item_00
Function Fragment_Stage_0010_Item_00()
;BEGIN CODE
SetObjectiveDisplayed(10)
SetActive()
If Game.GetPlayer().IsInLocation(SanctuaryLocation)
    SetStage(20)
EndIf
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0020_Item_00
Function Fragment_Stage_0020_Item_00()
;BEGIN CODE
SetObjectiveCompleted(10)
SetObjectiveDisplayed(20)
SetActive()
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0030_Item_00
Function Fragment_Stage_0030_Item_00()
;BEGIN CODE
SetObjectiveCompleted(20)
SetObjectiveDisplayed(30)
CKWT_CKWTNativeWorkflo_c7decd68_G.CKWTCheck_BridgeRaiders(Self)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0040_Item_00
Function Fragment_Stage_0040_Item_00()
;BEGIN CODE
SetObjectiveCompleted(30)
SetObjectiveDisplayed(40)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0100_Item_00
Function Fragment_Stage_0100_Item_00()
;BEGIN CODE
CKWTReward_100()
SetObjectiveCompleted(40)
CompleteQuest()
;END CODE
EndFunction
;END FRAGMENT

;END FRAGMENT CODE - Do not edit anything between this and the begin comment

ReferenceAlias Property Alias_Player Auto Const
Location Property SanctuaryLocation Auto Const

Bool Property CKWTReward_100Paid = False Auto Hidden

Function CKWTReward_100()
    If !CKWTReward_100Paid && GetStageDone(40)
        CKWTReward_100Paid = True
        Game.GetPlayer().AddItem(Game.GetCaps(), 100)
        Game.RewardPlayerXP(100)
    EndIf
EndFunction

