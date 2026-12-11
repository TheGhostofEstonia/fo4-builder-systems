;BEGIN FRAGMENT CODE - Do not edit anything between this and the end comment
Scriptname CKWT_CKWTNativeWorkflo_c7decd68_Q extends Quest Hidden

;BEGIN FRAGMENT Fragment_Stage_0010_Item_00
Function Fragment_Stage_0010_Item_00()
;BEGIN CODE
SetObjectiveDisplayed(10)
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

;BEGIN FRAGMENT Fragment_Stage_0030_Item_00
Function Fragment_Stage_0030_Item_00()
;BEGIN CODE
SetObjectiveCompleted(20)
SetObjectiveDisplayed(30)
CKWTCheck_BridgeRaiders()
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

Function CKWTCheck_BridgeRaiders()
    If !IsRunning() || GetStage() != 30 || GetStageDone(40)
        Return
    EndIf
    ReferenceAlias member2 = GetAlias(2) as ReferenceAlias
    If !member2
        Return
    EndIf
    Actor actor2 = member2.GetActorRef()
    If !actor2 || !actor2.IsDead()
        Return
    EndIf
    ReferenceAlias member3 = GetAlias(3) as ReferenceAlias
    If !member3
        Return
    EndIf
    Actor actor3 = member3.GetActorRef()
    If !actor3 || !actor3.IsDead()
        Return
    EndIf
    ReferenceAlias member4 = GetAlias(4) as ReferenceAlias
    If !member4
        Return
    EndIf
    Actor actor4 = member4.GetActorRef()
    If !actor4 || !actor4.IsDead()
        Return
    EndIf
    If IsRunning() && GetStage() == 30 && !GetStageDone(40)
        SetStage(40)
    EndIf
EndFunction

Bool Property CKWTReward_100Paid = False Auto Hidden

Function CKWTReward_100()
    If !CKWTReward_100Paid && GetStageDone(40)
        CKWTReward_100Paid = True
        Game.GetPlayer().AddItem(Game.GetCaps(), 100)
        Game.RewardPlayerXP(100)
    EndIf
EndFunction

