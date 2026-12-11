Scriptname MoonGardenMotionProbe Hidden

; This diagnostic PEX is installed only inside an isolated --motion playtest.
Function Sample(Int localId, String subject, String outputPath, Float duration) Global
    ObjectReference target = Game.GetFormFromFile(localId, "MoonGarden.esp") as ObjectReference
    String[] names = new String[0]
    If subject == "Cherry"
        names.Add("Trunk_Wood")
        names.Add("Bough02")
        names.Add("Spray02")
        names.Add("Spray02_Blossoms")
    ElseIf subject == "Spruce"
        names.Add("Trunk_Wood")
        names.Add("WindSpruceLower_Needles")
        names.Add("WindSpruceMiddle_Needles")
        names.Add("WindSpruceUpper_Needles")
    ElseIf subject == "Flower"
        names.Add("GroveRoot")
        names.Add("WindFlower01")
    ElseIf subject == "Grass"
        names.Add("GroveRoot")
        names.Add("WindGrass01")
    ElseIf subject == "River"
        Int petal = 1
        While petal <= 12
            String suffix = petal as String
            If petal < 10
                suffix = "0" + suffix
            EndIf
            names.Add("West02 petal " + suffix)
            petal += 1
        EndWhile
    Else
        Return
    EndIf
    Float began = Utility.GetCurrentRealTime()
    Hydra:IO:File.WriteAllText(outputPath, "seconds,node,x,y,z,r00,r01,r02,r10,r11,r12,r20,r21,r22,scale\n")
    While Utility.GetCurrentRealTime() - began <= duration
        Float elapsed = Utility.GetCurrentRealTime() - began
        String[] batch = new String[0]
        Int i = 0
        While i < names.Length
            If Hydra:NetImmerse.ContainsNode(target, names[i])
                Hydra:NetImmerse:NiTransform xf = Hydra:NetImmerse.GetNodeWorldTransform(target, names[i])
                If xf
                    Hydra:NetImmerse:NiMatrix4x3 rot = xf.kRotation
                    batch.Add(elapsed + "," + names[i] + "," + xf.kPosition.fX + "," + xf.kPosition.fY + "," + xf.kPosition.fZ + "," + rot.kRow00.fX + "," + rot.kRow00.fY + "," + rot.kRow00.fZ + "," + rot.kRow01.fX + "," + rot.kRow01.fY + "," + rot.kRow01.fZ + "," + rot.kRow02.fX + "," + rot.kRow02.fY + "," + rot.kRow02.fZ + "," + xf.fScale)
                EndIf
            EndIf
            i += 1
        EndWhile
        If batch.Length > 0
            Hydra:IO:File.AppendAllLines(outputPath, batch)
        EndIf
        Utility.Wait(0.12)
    EndWhile
EndFunction
