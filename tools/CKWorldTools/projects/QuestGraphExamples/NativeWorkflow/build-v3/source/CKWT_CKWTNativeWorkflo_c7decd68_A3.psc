Scriptname CKWT_CKWTNativeWorkflo_c7decd68_A3 extends ReferenceAlias

Bool Property Busy = False Auto Hidden

Event OnDeath(Actor akKiller)
    CKWT_CKWTNativeWorkflo_c7decd68_Q q = GetOwningQuest() as CKWT_CKWTNativeWorkflo_c7decd68_Q
    If q
        q.CKWTCheck_BridgeRaiders()
    EndIf
EndEvent

Event OnLoad()
    CKWT_CKWTNativeWorkflo_c7decd68_Q q = GetOwningQuest() as CKWT_CKWTNativeWorkflo_c7decd68_Q
    If q
        q.CKWTCheck_BridgeRaiders()
    EndIf
EndEvent
