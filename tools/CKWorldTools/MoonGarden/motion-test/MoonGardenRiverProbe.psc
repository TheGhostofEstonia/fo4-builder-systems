Scriptname MoonGardenRiverProbe Hidden

; QA only. The caller supplies node names from the authored reach it wants to measure.
Function Sample(Int localId, String nameFile, String outputFile, Float duration) Global
    ObjectReference reach = Game.GetFormFromFile(localId, "MoonGarden.esp") as ObjectReference
    String[] names = Hydra:IO:File.ReadAllLines(nameFile)
    If !reach || names.Length == 0
        Return
    EndIf
    Float began = Utility.GetCurrentRealTime()
    Hydra:IO:File.WriteAllText(outputFile, "seconds,node,x,y,z,scale\n")
    While Utility.GetCurrentRealTime() - began < duration
        Float elapsed = Utility.GetCurrentRealTime() - began
        String[] batch = new String[0]
        Int i = 0
        While i < names.Length
            If names[i] != "" && Hydra:NetImmerse.ContainsNode(reach, names[i])
                Hydra:NetImmerse:NiTransform xf = Hydra:NetImmerse.GetNodeWorldTransform(reach, names[i])
                If xf
                    batch.Add(elapsed + "," + names[i] + "," + xf.kPosition.fX + "," + xf.kPosition.fY + "," + xf.kPosition.fZ + "," + xf.fScale)
                EndIf
            EndIf
            i += 1
        EndWhile
        If batch.Length > 0
            Hydra:IO:File.AppendAllLines(outputFile, batch)
        EndIf
        Utility.Wait(0.055)
    EndWhile
EndFunction
