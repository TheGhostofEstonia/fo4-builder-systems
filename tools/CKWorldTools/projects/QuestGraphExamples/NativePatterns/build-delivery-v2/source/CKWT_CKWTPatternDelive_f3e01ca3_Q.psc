;BEGIN FRAGMENT CODE - Do not edit anything between this and the end comment
Scriptname CKWT_CKWTPatternDelive_f3e01ca3_Q extends Quest Hidden

;BEGIN FRAGMENT Fragment_Stage_0010_Item_00
Function Fragment_Stage_0010_Item_00()
;BEGIN CODE
SetObjectiveDisplayed(10)
SetActive()
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0020_Item_00
Function Fragment_Stage_0020_Item_00()
;BEGIN CODE
SetObjectiveCompleted(10)
SetObjectiveDisplayed(20)
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0100_Item_00
Function Fragment_Stage_0100_Item_00()
;BEGIN CODE
CKWTReward_100()
SetObjectiveCompleted(20)
CompleteQuest()
;END CODE
EndFunction
;END FRAGMENT

;END FRAGMENT CODE - Do not edit anything between this and the begin comment


Bool Property CKWTReward_100Paid = False Auto Hidden

Function CKWTReward_100()
    If !CKWTReward_100Paid && GetStageDone(20)
        CKWTReward_100Paid = True
        Game.GetPlayer().AddItem(Game.GetCaps(), 50)
        Game.RewardPlayerXP(25)
    EndIf
EndFunction

