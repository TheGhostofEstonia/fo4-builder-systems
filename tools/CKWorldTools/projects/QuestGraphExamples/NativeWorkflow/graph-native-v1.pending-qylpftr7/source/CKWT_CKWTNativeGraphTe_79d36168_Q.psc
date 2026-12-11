;BEGIN FRAGMENT CODE - Do not edit anything between this and the end comment
Scriptname CKWT_CKWTNativeGraphTe_79d36168_Q extends Quest Hidden Const

;BEGIN FRAGMENT Fragment_Stage_0010_Item_00
Function Fragment_Stage_0010_Item_00()
;BEGIN CODE
; Quest-context fragment for CKWTNativeGraphTest. Review and compile in CK.
SetObjectiveDisplayed(10, true)

;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0020_Item_00
Function Fragment_Stage_0020_Item_00()
;BEGIN CODE
; Quest-context fragment for CKWTNativeGraphTest. Review and compile in CK.
SetObjectiveCompleted(10, true)
SetObjectiveDisplayed(20, true)

;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0030_Item_00
Function Fragment_Stage_0030_Item_00()
;BEGIN CODE
; Quest-context fragment for CKWTNativeGraphTest. Review and compile in CK.
SetObjectiveCompleted(20, true)
SetObjectiveDisplayed(30, true)

;END CODE
EndFunction
;END FRAGMENT

;BEGIN FRAGMENT Fragment_Stage_0040_Item_00
Function Fragment_Stage_0040_Item_00()
;BEGIN CODE
; Quest-context fragment for CKWTNativeGraphTest. Review and compile in CK.
SetObjectiveCompleted(30, true)
CompleteQuest()

;END CODE
EndFunction
;END FRAGMENT

;END FRAGMENT CODE - Do not edit anything between this and the begin comment

ReferenceAlias Property Alias_Player Auto Const
