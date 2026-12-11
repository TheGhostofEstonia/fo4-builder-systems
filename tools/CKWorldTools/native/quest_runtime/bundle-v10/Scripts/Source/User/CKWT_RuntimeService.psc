Scriptname CKWT_RuntimeService extends ReferenceAlias
; Lives on the player alias of an independent start-game-enabled service quest.
; All engine operations are ordinary Papyrus native calls on its VM scheduler.
; No cast to any generated quest fragment script is used.

Event OnInit()
    StartTimer(0.25, 731)
EndEvent

Event OnPlayerLoadGame()
    CancelTimer(731)
    StartTimer(0.25, 731)
EndEvent

Event OnTimer(int timerID)
    if timerID != 731
        return
    endif
    int token = CKWT_RuntimeAPI.NextRequest()
    if token > 0
        ProcessRequest(token)
    endif
    StartTimer(0.25, 731)
EndEvent

Function ProcessRequest(int token)
    string pluginName = CKWT_RuntimeAPI.GetString(token, "/spec/plugin")
    int localID = CKWT_RuntimeAPI.GetInt(token, "/spec/local_id")
    Quest targetQuest = Game.GetFormFromFile(localID, pluginName) as Quest
    if targetQuest == None
        CKWT_RuntimeAPI.Finish(token, "Registered quest plugin is not loaded")
        return
    endif
    string operation = CKWT_RuntimeAPI.GetString(token, "/op")
    if operation == "inspect"
        InspectQuest(token, targetQuest)
        CKWT_RuntimeAPI.Finish(token)
        return
    endif
    Actor player = Game.GetPlayer()
    if player == None
        CKWT_RuntimeAPI.Finish(token, "Player is not available")
        return
    endif
    if operation == "reset_quest"
        ; Quest progression only: caps, experience, inventory and placed actors
        ; are not restored. A later inspect must prove the intended reset state.
        if !CKWT_RuntimeAPI.CanAct(token)
            CKWT_RuntimeAPI.Finish(token, "Test session expired before action")
            return
        endif
        targetQuest.Stop()
        int attempts = 0
        while !targetQuest.IsStopped() && attempts < 20
            Utility.Wait(0.1)
            attempts += 1
            if !CKWT_RuntimeAPI.CanAct(token)
                CKWT_RuntimeAPI.Finish(token, "Test session expired while waiting for quest stop")
                return
            endif
        endwhile
        if !targetQuest.IsStopped()
            CKWT_RuntimeAPI.Finish(token, "Quest did not stop before the reset deadline")
            return
        endif
        if !CKWT_RuntimeAPI.CanAct(token)
            CKWT_RuntimeAPI.Finish(token, "Test session expired before reset")
            return
        endif
        targetQuest.Reset()
        CKWT_RuntimeAPI.PutBool(token, "/accepted", true)
    elseif operation == "supply_delivery"
        string itemPlugin = CKWT_RuntimeAPI.GetString(token, "/delivery/plugin")
        int itemLocal = CKWT_RuntimeAPI.GetInt(token, "/delivery/local_id")
        int itemCount = CKWT_RuntimeAPI.GetInt(token, "/delivery/count")
        Form item = Game.GetFormFromFile(itemLocal, itemPlugin)
        if item == None
            CKWT_RuntimeAPI.Finish(token, "Declared delivery item is unavailable")
            return
        endif
        if !CKWT_RuntimeAPI.CanAct(token)
            CKWT_RuntimeAPI.Finish(token, "Test session expired before action")
            return
        endif
        player.AddItem(item, itemCount, true)
        CKWT_RuntimeAPI.PutBool(token, "/accepted", true)
    elseif operation == "set_stage"
        int stageID = CKWT_RuntimeAPI.GetInt(token, "/stage")
        if !CKWT_RuntimeAPI.CanAct(token)
            CKWT_RuntimeAPI.Finish(token, "Test session expired before action")
            return
        endif
        bool accepted = targetQuest.SetCurrentStageID(stageID)
        CKWT_RuntimeAPI.PutBool(token, "/accepted", accepted)
    else
        ; Resolve the registered plugin-owned placed reference. This also permits
        ; deliberate pre-kill and travel checks before the target quest starts.
        int aliasID = CKWT_RuntimeAPI.GetInt(token, "/alias")
        int targetID = CKWT_RuntimeAPI.GetInt(token, "/target_local")
        ObjectReference target = Game.GetFormFromFile(targetID, pluginName) as ObjectReference
        ReferenceAlias aliasRef = targetQuest.GetAlias(aliasID) as ReferenceAlias
        if target == None || target == player
            CKWT_RuntimeAPI.Finish(token, "Dedicated target reference is unavailable")
            return
        endif
        if aliasRef != None && aliasRef.GetReference() != None && aliasRef.GetReference() != target
            CKWT_RuntimeAPI.Finish(token, "Alias no longer matches its registered reference")
            return
        endif
        Actor enemy = target as Actor
        if operation == "kill_alias" && enemy == None
            CKWT_RuntimeAPI.Finish(token, "Kill target is not an actor")
            return
        endif
        if operation == "evaluate_alias" && enemy == None
            CKWT_RuntimeAPI.Finish(token, "Evaluation target is not an actor")
            return
        endif
        if operation == "kill_alias" && !enemy.Is3DLoaded()
            CKWT_RuntimeAPI.Finish(token, "Load the target area before killing this test actor")
            return
        endif
        if !CKWT_RuntimeAPI.CanAct(token)
            CKWT_RuntimeAPI.Finish(token, "Test session expired before action")
            return
        endif
        if operation == "kill_alias"
            enemy.Kill(player)
            CKWT_RuntimeAPI.PutBool(token, "/accepted", true)
        elseif operation == "travel_alias"
            player.MoveTo(target, 100.0, 0.0, 0.0)
            CKWT_RuntimeAPI.PutBool(token, "/accepted", true)
        elseif operation == "activate_alias"
            bool activated = target.Activate(player)
            CKWT_RuntimeAPI.PutBool(token, "/accepted", activated)
        elseif operation == "evaluate_alias"
            enemy.EvaluatePackage(false)
            CKWT_RuntimeAPI.PutBool(token, "/accepted", true)
        else
            CKWT_RuntimeAPI.Finish(token, "Unsupported operation")
            return
        endif
    endif
    CKWT_RuntimeAPI.PutString(token, "/action", operation)
    CKWT_RuntimeAPI.Finish(token)
EndFunction

Function InspectQuest(int token, Quest targetQuest)
    CKWT_RuntimeAPI.PutInt(token, "/form_id", targetQuest.GetFormID())
    CKWT_RuntimeAPI.PutInt(token, "/stage", targetQuest.GetCurrentStageID())
    CKWT_RuntimeAPI.PutBool(token, "/running", targetQuest.IsRunning())
    CKWT_RuntimeAPI.PutBool(token, "/stopped", targetQuest.IsStopped())
    CKWT_RuntimeAPI.PutBool(token, "/completed", targetQuest.IsCompleted())
    CKWT_RuntimeAPI.PutBool(token, "/active", targetQuest.IsActive())
    int index = 0
    int count = CKWT_RuntimeAPI.GetCount(token, "/spec/stages")
    while index < count
        int stageID = CKWT_RuntimeAPI.GetInt(token, "/spec/stages/" + index)
        CKWT_RuntimeAPI.PutBool(token, "/stages/" + stageID, targetQuest.IsStageDone(stageID))
        index += 1
    endwhile
    index = 0
    count = CKWT_RuntimeAPI.GetCount(token, "/spec/objectives")
    while index < count
        int objectiveID = CKWT_RuntimeAPI.GetInt(token, "/spec/objectives/" + index)
        string path = "/objectives/" + objectiveID
        CKWT_RuntimeAPI.PutBool(token, path + "/displayed", targetQuest.IsObjectiveDisplayed(objectiveID))
        CKWT_RuntimeAPI.PutBool(token, path + "/completed", targetQuest.IsObjectiveCompleted(objectiveID))
        CKWT_RuntimeAPI.PutBool(token, path + "/failed", targetQuest.IsObjectiveFailed(objectiveID))
        index += 1
    endwhile
    index = 0
    count = CKWT_RuntimeAPI.GetCount(token, "/spec/aliases")
    while index < count
        int aliasID = CKWT_RuntimeAPI.GetInt(token, "/spec/aliases/" + index)
        string path = "/aliases/" + aliasID
        ReferenceAlias aliasRef = targetQuest.GetAlias(aliasID) as ReferenceAlias
        ObjectReference reference = None
        if aliasRef != None
            reference = aliasRef.GetReference()
        endif
        CKWT_RuntimeAPI.PutBool(token, path + "/filled", reference != None)
        if reference != None
            CKWT_RuntimeAPI.PutInt(token, path + "/form_id", reference.GetFormID())
            CKWT_RuntimeAPI.PutBool(token, path + "/loaded", reference.Is3DLoaded())
            InspectPosition(token, path, reference)
            Actor actorRef = reference as Actor
            CKWT_RuntimeAPI.PutBool(token, path + "/is_actor", actorRef != None)
            if actorRef != None
                CKWT_RuntimeAPI.PutBool(token, path + "/dead", actorRef.IsDead())
                Package currentPackage = actorRef.GetCurrentPackage()
                if currentPackage != None
                    CKWT_RuntimeAPI.PutInt(token, path + "/current_package", currentPackage.GetFormID())
                endif
            endif
            Scene currentScene = reference.GetCurrentScene()
            if currentScene != None
                CKWT_RuntimeAPI.PutInt(token, path + "/current_scene", currentScene.GetFormID())
            endif
        endif
        index += 1
    endwhile
    Actor player = Game.GetPlayer()
    if player != None
        index = 0
        count = CKWT_RuntimeAPI.GetCount(token, "/spec/deliveries")
        while index < count
            string entryPath = "/spec/deliveries/" + index
            string deliveryID = CKWT_RuntimeAPI.GetString(token, entryPath + "/id")
            int itemLocal = CKWT_RuntimeAPI.GetInt(token, entryPath + "/local_id")
            string itemPlugin = CKWT_RuntimeAPI.GetString(token, entryPath + "/plugin")
            int recipientID = CKWT_RuntimeAPI.GetInt(token, entryPath + "/recipient_alias")
            Form item = Game.GetFormFromFile(itemLocal, itemPlugin)
            ReferenceAlias recipientAlias = targetQuest.GetAlias(recipientID) as ReferenceAlias
            ObjectReference recipient = None
            if recipientAlias != None
                recipient = recipientAlias.GetReference()
            endif
            if recipient == None
                int recipientLocal = CKWT_RuntimeAPI.GetInt(token, entryPath + "/recipient_local")
                string questPlugin = CKWT_RuntimeAPI.GetString(token, "/spec/plugin")
                recipient = Game.GetFormFromFile(recipientLocal, questPlugin) as ObjectReference
            endif
            string path = "/deliveries/" + deliveryID
            CKWT_RuntimeAPI.PutInt(token, path + "/required", CKWT_RuntimeAPI.GetInt(token, entryPath + "/count"))
            if item != None
                CKWT_RuntimeAPI.PutInt(token, path + "/player_count", player.GetItemCount(item))
                if recipient != None
                    CKWT_RuntimeAPI.PutInt(token, path + "/recipient_count", recipient.GetItemCount(item))
                endif
            endif
            index += 1
        endwhile
        index = 0
        count = CKWT_RuntimeAPI.GetCount(token, "/spec/locations")
        while index < count
            string entryPath = "/spec/locations/" + index
            int fileID = CKWT_RuntimeAPI.GetInt(token, entryPath + "/file_id")
            int localID = CKWT_RuntimeAPI.GetInt(token, entryPath + "/local_id")
            string pluginName = CKWT_RuntimeAPI.GetString(token, entryPath + "/plugin")
            Location targetLocation = Game.GetFormFromFile(localID, pluginName) as Location
            string path = "/locations/" + fileID
            CKWT_RuntimeAPI.PutBool(token, path + "/available", targetLocation != None)
            if targetLocation != None
                CKWT_RuntimeAPI.PutBool(token, path + "/player_inside", player.IsInLocation(targetLocation))
            endif
            index += 1
        endwhile
        CKWT_RuntimeAPI.PutInt(token, "/player/caps", player.GetItemCount(Game.GetFormFromFile(15, "Fallout4.esm")))
        CKWT_RuntimeAPI.PutInt(token, "/player/level", Game.GetPlayerLevel())
        ; AVIF Experience, verified in the installed Fallout4.esm.
        ActorValue experienceValue = Game.GetFormFromFile(0x000002C9, "Fallout4.esm") as ActorValue
        if experienceValue != None
            CKWT_RuntimeAPI.PutFloat(token, "/player/experience", player.GetValue(experienceValue))
        endif
        Location place = player.GetCurrentLocation()
        InspectPosition(token, "/player", player)
        if place != None
            CKWT_RuntimeAPI.PutInt(token, "/player/location", place.GetFormID())
        endif
    endif
EndFunction

Function InspectPosition(int token, string path, ObjectReference reference)
    CKWT_RuntimeAPI.PutFloat(token, path + "/position/x", reference.GetPositionX())
    CKWT_RuntimeAPI.PutFloat(token, path + "/position/y", reference.GetPositionY())
    CKWT_RuntimeAPI.PutFloat(token, path + "/position/z", reference.GetPositionZ())
    Cell room = reference.GetParentCell()
    WorldSpace world = reference.GetWorldSpace()
    if room != None
        CKWT_RuntimeAPI.PutInt(token, path + "/cell", room.GetFormID())
    endif
    if world != None
        CKWT_RuntimeAPI.PutInt(token, path + "/worldspace", world.GetFormID())
    endif
EndFunction
