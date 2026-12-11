Scriptname CKWT_CKWTNativeWorkflo_c7decd68_A3 extends ReferenceAlias

Bool Property Busy = False Auto Hidden

Event OnDeath(Actor akKiller)
    CKWT_CKWTNativeWorkflo_c7decd68_G.CKWTCheck_BridgeRaiders(GetOwningQuest())
EndEvent

Event OnLoad()
    CKWT_CKWTNativeWorkflo_c7decd68_G.CKWTCheck_BridgeRaiders(GetOwningQuest())
EndEvent
