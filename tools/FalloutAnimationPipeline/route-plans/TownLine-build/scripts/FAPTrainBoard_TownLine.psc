Scriptname FAPTrainBoard_TownLine extends ObjectReference
{Generated departure board for TownLine: shows the station and its next three departures (game clock) or service interval.}

Float Property CycleSeconds = 220.3667 AutoReadOnly
Bool Property Scheduled = false AutoReadOnly
Float Property FirstDeparture = 0.0000 AutoReadOnly  ; game minutes after midnight
Float Property EveryMinutes = 1.0000 AutoReadOnly
Float Property LastDeparture = 0.0000 AutoReadOnly

Int[] StopStation
Float[] StopDepart
String[] StationNames

; Assigned on every load, so a restaged timetable replaces arrays kept in a save.
Function Setup()
    StopStation = new Int[3]
    StopStation[0] = 0
    StopStation[1] = 1
    StopStation[2] = 2
    StopDepart = new Float[3]
    StopDepart[0] = 20.0000
    StopDepart[1] = 74.6000
    StopDepart[2] = 158.6333
    StationNames = new String[3]
    StationNames[0] = "Depot Road"
    StationNames[1] = "Market"
    StationNames[2] = "Old Mill"
EndFunction

Float Function Scale()
    GlobalVariable value = Game.GetFormFromFile(0x3A, "Fallout4.esm") as GlobalVariable
    If value && value.GetValue() > 0.0
        Return value.GetValue()
    EndIf
    Return 20.0000
EndFunction

Float Function MinuteOfDay(Float days)
    Return (days - Math.Floor(days)) * 1440.0
EndFunction

Int Property StationIndex Auto Const

Event OnActivate(ObjectReference akActionRef)
    If akActionRef == Game.GetPlayer()
        Setup()
        Debug.MessageBox(BoardText())
    EndIf
EndEvent

String Function BoardText()
    String text = StationNames[StationIndex] + " departures"
    Int k = 0
    If !Scheduled
        While k < StopStation.Length
            If StopStation[k] == StationIndex
                text += "\nTo " + StationNames[StopStation[(k + 1) % StopStation.Length]] + ": every " + Math.Ceiling(CycleSeconds) + " s"
            EndIf
            k += 1
        EndWhile
        Return text
    EndIf
    Float scale = Scale()
    Float now = MinuteOfDay(Utility.GetCurrentGameTime())
    Int perDay = Math.Floor((LastDeparture - FirstDeparture) / EveryMinutes) + 1
    Float[] times = new Float[0]
    Int[] dest = new Int[0]
    While k < StopStation.Length
        If StopStation[k] == StationIndex
            Float offset = StopDepart[k] * scale / 60.0
            Int found = 0
            Int day = -1
            While day <= 1
                Int slot = Math.Floor((now - offset - day * 1440.0 - FirstDeparture) / EveryMinutes)
                If slot < 0
                    slot = 0
                EndIf
                While slot < perDay && found < 3
                    Float t = day * 1440.0 + FirstDeparture + slot * EveryMinutes + offset
                    If t > now
                        times.Add(t)
                        dest.Add(StopStation[(k + 1) % StopStation.Length])
                        found += 1
                    EndIf
                    slot += 1
                EndWhile
                day += 1
            EndWhile
        EndIf
        k += 1
    EndWhile
    Int shown = 0
    While shown < 3 && times.Length > 0
        Int best = 0
        Int i = 1
        While i < times.Length
            If times[i] < times[best]
                best = i
            EndIf
            i += 1
        EndWhile
        text += "\n" + Clock(times[best]) + " to " + StationNames[dest[best]]
        times.Remove(best)
        dest.Remove(best)
        shown += 1
    EndWhile
    Return text
EndFunction

String Function Clock(Float minutes)
    Int m = Math.Floor(minutes) % 1440
    Return Pad(m / 60) + ":" + Pad(m % 60)
EndFunction

String Function Pad(Int value)
    If value < 10
        Return "0" + value
    EndIf
    Return "" + value
EndFunction
