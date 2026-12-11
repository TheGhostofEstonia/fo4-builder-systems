Scriptname M7Optics Native Hidden
Function BindRenderer(ObjectReference akRenderer) Global Native
Function FollowOperator(ObjectReference visual, Actor wearer) Global
    If visual && wearer
        visual.MoveTo(wearer)
    EndIf
EndFunction
