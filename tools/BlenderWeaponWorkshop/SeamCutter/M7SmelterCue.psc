Scriptname M7SmelterCue extends UPTFXTimedCue

FormList orders
FormList chargesList
FormList productList

Int[] castingQueue
Bool crafting
Bool playingBatches
ObjectReference meltingCharge
ObjectReference lastIngot
ObjectReference collectionTable
Int tableSlot
Float moldX
Float moldY
Float moldZ
Int shrinkStep

Event OnActivate(ObjectReference akActionRef)
    If akActionRef == Game.GetPlayer()
        RegisterForMenuOpenCloseEvent("CookingMenu")
    EndIf
EndEvent

Event OnMenuOpenCloseEvent(String menuName, Bool opening)
    Actor player = Game.GetPlayer()
    If opening
        If !IsFurnitureInUse()
            UnregisterForMenuOpenCloseEvent(menuName)
            Return
        EndIf
        crafting = True
    Else
        UnregisterForMenuOpenCloseEvent(menuName)
        If crafting
            crafting = False
            If !PrepareCatalog()
                Return
            EndIf
            Int i = 0
            While i < orders.GetSize()
                Form order = orders.GetAt(i)
                Int made = player.GetItemCount(order)
                If made > 0
                    player.RemoveItem(order, made, True)
                    castingQueue[i] += made
                EndIf
                i += 1
            EndWhile
            PlayBatches()
        EndIf
    EndIf
EndEvent

Bool Function PrepareCatalog()
    If !orders
        orders = Game.GetFormFromFile(0x895, "UPTW_M7SeamCutter.esp") as FormList
        chargesList = Game.GetFormFromFile(0x896, "UPTW_M7SeamCutter.esp") as FormList
        productList = Game.GetFormFromFile(0x897, "UPTW_M7SeamCutter.esp") as FormList
    EndIf
    If !orders || !chargesList || !productList
        Return False
    EndIf
    Int count = orders.GetSize()
    If count != chargesList.GetSize() || count != productList.GetSize()
        Return False
    EndIf
    If !castingQueue
        castingQueue = new Int[0]
    EndIf
    While castingQueue.Length < count
        castingQueue.Add(0)
    EndWhile
    Return castingQueue.Length == count
EndFunction

Function PlayBatches()
    If playingBatches || !castingQueue || !Is3DLoaded() || !PrepareCatalog()
        Return
    EndIf
    playingBatches = True
    PrepareTable()
    ; Let the exit animation and workbench depth of field clear.
    Utility.Wait(1.2)
    Int i = 0
    While i < castingQueue.Length && Is3DLoaded()
        If castingQueue[i] > 0
            ClearCup()
            ObjectReference charge = PlaceAtMe(chargesList.GetAt(i), 1, False, True)
            If charge
                charge.MoveToNode(Self, "M7ChargeSocket")
                charge.Enable()
                meltingCharge = charge
                shrinkStep = 0
                StartTimer(0.65)
            EndIf
            PlayTimeline(Self, Self, None)
            If charge
                CancelTimer()
                meltingCharge = None
                RemoveEmitter(charge)
            EndIf
            If !CastIngot(i)
                playingBatches = False
                StartTimer(2, 2)
                Return
            EndIf
            castingQueue[i] -= 1
            Utility.Wait(0.65)
            i = 0
        Else
            i += 1
        EndIf
    EndWhile
    playingBatches = False
EndFunction

Function PrepareTable()
    If !collectionTable && Is3DLoaded()
        Form table = Game.GetFormFromFile(0x1793E9, "Fallout4.esm")
        collectionTable = PlaceAtMe(table, 1, True, True, False)
        If collectionTable
            collectionTable.MoveToNode(Self, "M7CollectionTableSocket")
            collectionTable.Enable()
        EndIf
    EndIf
EndFunction

Function ClearCup()
    ; Only move the previous billet while it is still seated in this mold.
    ObjectReference bar = lastIngot
    lastIngot = None
    If bar && !bar.IsDeleted() && !bar.IsDisabled() && !bar.GetContainer() && bar.Is3DLoaded()
        If Math.Abs(bar.X-moldX) < 6 && Math.Abs(bar.Y-moldY) < 6 && Math.Abs(bar.Z-moldZ) < 6
            bar.Disable()
            If tableSlot == 0
                bar.MoveToNode(Self, "M7CollectionSocket0")
                tableSlot = 1
            Else
                bar.MoveToNode(Self, "M7CollectionSocket1")
                tableSlot = 0
            EndIf
            bar.Enable()
            If bar.WaitFor3DLoad()
                bar.SetMotionType(Motion_Dynamic, True)
            EndIf
        EndIf
    EndIf
EndFunction

Bool Function CastIngot(Int index)
    If !Is3DLoaded()
        Return False
    EndIf
    ObjectReference bar = PlaceAtMe(productList.GetAt(index), 1, True, True, False)
    If !bar
        Return False
    EndIf
    bar.MoveToNode(Self, "M7CastSocket")
    bar.BlockActivation(True, True)
    bar.Enable()
    If bar.WaitFor3DLoad()
        bar.SetMotionType(Motion_Keyframed, True)
        bar.MoveToNode(Self, "M7CastSocket")
        EffectShader cooling = Game.GetFormFromFile(0x883, "UPTW_M7SeamCutter.esp") as EffectShader
        cooling.Play(bar, 2.4)
        Utility.Wait(2.5)
        cooling.Stop(bar)
    EndIf
    bar.BlockActivation(False)
    moldX = bar.X
    moldY = bar.Y
    moldZ = bar.Z
    lastIngot = bar
    Return True
EndFunction

Event OnLoad()
    If castingQueue
        StartTimer(1, 2)
    EndIf
EndEvent

Event OnTimer(Int timer)
    If timer == 2
        PlayBatches()
        Return
    EndIf
    If meltingCharge
        shrinkStep += 1
        meltingCharge.SetScale(1.0 - shrinkStep * 0.075)
        If shrinkStep < 13
            StartTimer(0.13)
        EndIf
    EndIf
EndEvent

ObjectReference Function StartEmitter(ObjectReference origin, Form effect)
    If effect == Effects[1]
        ; The native spark mesh owns its controller manager on its root.
        ObjectReference sparks = origin.PlaceAtMe(effect, 1, False, True)
        If sparks
            sparks.MoveToNode(origin, "M7ChargeSocket")
            sparks.Enable()
            If sparks.WaitFor3DLoad()
                sparks.PlayAnimation("autoLoop")
            EndIf
        EndIf
        Return sparks
    EndIf
    Return Parent.StartEmitter(origin, effect)
EndFunction
