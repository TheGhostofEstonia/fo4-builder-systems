;BEGIN FRAGMENT CODE - Do not edit anything between this and the end comment
Scriptname CKWT_CKWTPatternEscort_5f00ed77_Q extends Quest Hidden

;BEGIN FRAGMENT Fragment_Stage_0010_Item_00
Function Fragment_Stage_0010_Item_00()
;BEGIN CODE
SetObjectiveDisplayed(10)
SetActive()
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0100_Item_00
Function Fragment_Stage_0100_Item_00()
;BEGIN CODE
CKWTReward_100()
SetObjectiveCompleted(10)
CompleteQuest()
;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0200_Item_00
Function Fragment_Stage_0200_Item_00()
;BEGIN CODE
SetObjectiveFailed(10)
Stop()
;END CODE
EndFunction
;END FRAGMENT

;END FRAGMENT CODE - Do not edit anything between this and the begin comment


Int CKWTRewardGeneration = 0

Event OnReset()
    CKWTRewardGeneration += 1
    CKWTReward_100Paid = False
EndEvent

Bool Property CKWTReward_100Paid = False Auto Hidden

Function CKWTReward_100()
    Int generation = CKWTRewardGeneration
    Actor rewardPlayer = Game.GetPlayer()
    Form caps = Game.GetCaps()
    Bool eligible = GetStageDone(10)
    If generation == CKWTRewardGeneration && eligible && !CKWTReward_100Paid
        CKWTReward_100Paid = True
        rewardPlayer.AddItem(caps, 50)
        If generation == CKWTRewardGeneration
            Game.RewardPlayerXP(25)
        EndIf
    EndIf
EndFunction

