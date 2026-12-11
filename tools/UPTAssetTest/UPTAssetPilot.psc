Scriptname UPTAssetPilot Hidden

; In a disposable session, test one point on a placed static against nearby bare floor.
; Offsets are world-axis game units from the reference origin. Call with the console closed during settling.
Function Drop(int refID, float testX, float testY, float floorX, float floorY, float releaseZ, bool showResult = true) Global
    Actor player = Game.GetPlayer()
    ObjectReference target = Game.GetFormFromFile(refID, "000UPT_AssetTest.esp") as ObjectReference
    Cell hall = Game.GetFormFromFile(0x800, "000UPT_AssetTest.esp") as Cell
    if !target || !hall || player.GetParentCell() != hall || target.GetParentCell() != hall || !target.Is3DLoaded()
        Debug.MessageBox("Asset pilot: enter UPTAssetTest and supply a loaded reference ID.")
        return
    endif
    float oldX = player.GetPositionX()
    float oldY = player.GetPositionY()
    float oldZ = player.GetPositionZ()
    float x = target.GetPositionX()
    float y = target.GetPositionY()
    float z = target.GetPositionZ() + releaseZ
    player.SetPosition(x + floorX, y + floorY, z)
    Utility.Wait(2.5)
    float floor1 = player.GetPositionZ()
    Utility.Wait(1.0)
    float floor2 = player.GetPositionZ()
    float floorDrift = Math.Abs(player.GetPositionX() - x - floorX) + Math.Abs(player.GetPositionY() - y - floorY)
    player.SetPosition(x + testX, y + testY, z)
    Utility.Wait(2.5)
    float on1 = player.GetPositionZ()
    Utility.Wait(1.0)
    float on2 = player.GetPositionZ()
    float onDrift = Math.Abs(player.GetPositionX() - x - testX) + Math.Abs(player.GetPositionY() - y - testY)
    player.SetPosition(oldX, oldY, oldZ)
    string result = "UPT collision probe " + refID + "\nFloor Z " + floor1 + ", " + floor2 + "\nAsset Z " + on1 + ", " + on2
    result += "\nHeight over floor " + (on2 - floor2) + "\nXY drift floor / asset " + floorDrift + " / " + onDrift
    if Debug.OpenUserLog("UPTAssetPilot")
        Debug.TraceUser("UPTAssetPilot", "ref=" + refID + " test=" + testX + "," + testY + " floor=" + floorX + "," + floorY + " release=" + z + " floorZ=" + floor1 + "," + floor2 + " assetZ=" + on1 + "," + on2 + " drift=" + floorDrift + "," + onDrift)
        Debug.CloseUserLog("UPTAssetPilot")
    endif
    if showResult
        Debug.MessageBox(result)
    endif
EndFunction
