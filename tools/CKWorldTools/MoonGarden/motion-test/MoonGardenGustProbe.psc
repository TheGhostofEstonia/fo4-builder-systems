Scriptname MoonGardenGustProbe Hidden

; QA-only. All samples come from currently loaded rendered scene nodes.
Function Sample(String outputPath, Float duration) Global
    ObjectReference[] refs = new ObjectReference[10]
    String[] names = new String[10]
    String[] reaches = new String[4]
    reaches[0] = "GustEastReach"
    reaches[1] = "GustEastShrine"
    reaches[2] = "GustWestEntry"
    reaches[3] = "GustWestGrove"
    Int i = 0
    While i < 4
        refs[i * 2] = Game.GetFormFromFile(12672 + i, "MoonGarden.esp") as ObjectReference
        refs[i * 2 + 1] = refs[i * 2]
        names[i * 2] = reaches[i] + " petal 01"
        names[i * 2 + 1] = reaches[i] + " petal 05"
        i += 1
    EndWhile
    refs[8] = Game.GetFormFromFile(12545, "MoonGarden.esp") as ObjectReference
    refs[9] = refs[8]
    names[8] = "West02 petal 01"
    names[9] = "West02 petal 07"
    Float began = Utility.GetCurrentRealTime()
    Hydra:IO:File.WriteAllText(outputPath, "seconds,node,x,y,z,scale\n")
    While Utility.GetCurrentRealTime() - began <= duration
        Float elapsed = Utility.GetCurrentRealTime() - began
        String[] batch = new String[0]
        i = 0
        While i < names.Length
            If refs[i] && Hydra:NetImmerse.ContainsNode(refs[i], names[i])
                Hydra:NetImmerse:NiTransform xf = Hydra:NetImmerse.GetNodeWorldTransform(refs[i], names[i])
                If xf
                    batch.Add(elapsed + "," + names[i] + "," + xf.kPosition.fX + "," + xf.kPosition.fY + "," + xf.kPosition.fZ + "," + xf.fScale)
                EndIf
            EndIf
            i += 1
        EndWhile
        If batch.Length > 0
            Hydra:IO:File.AppendAllLines(outputPath, batch)
        EndIf
        Utility.Wait(0.13)
    EndWhile
EndFunction
