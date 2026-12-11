Scriptname FAPTrainSwitch extends ObjectReference
{Restart control at the first station: sends the train car back to station 1.}

ObjectReference Property TrainRef Auto

Event OnActivate(ObjectReference akActionRef)
    FAPTrainController train = TrainRef as FAPTrainController
    If akActionRef == Game.GetPlayer() && train
        train.RestartRoute()
        Debug.Notification("FAP Train Demo: restarting at station 1")
    EndIf
EndEvent
