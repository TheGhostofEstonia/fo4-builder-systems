Scriptname UPTGAZ51Entry Native Hidden

bool Function RequestEntry() global native

bool Function ClaimSeatTransfer(int ticket) global native

Function SeatDriver(ObjectReference seat, int ticket) global
    Actor driver = Game.GetPlayer()
    If seat && driver.GetSitState() == 0 && !seat.IsFurnitureInUse(true) && driver.GetDistance(seat) < 220 && ClaimSeatTransfer(ticket)
        driver.SnapIntoInteraction(seat)
    EndIf
EndFunction
