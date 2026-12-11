Scriptname SafeHavenSkyClock extends ReferenceAlias
WorldSpace Property Haven Auto Const Mandatory
Weather Property Dawn Auto Const Mandatory
Weather Property Day Auto Const Mandatory
Weather Property Dusk Auto Const Mandatory
Weather Property Night Auto Const Mandatory
Weather Property Cycle Auto Const Mandatory

Weather Property Squall Auto
Weather Property Afterglow Auto
GlobalVariable Property Front Auto
Form Property BoltIce Auto
Form Property BoltViolet Auto
Form Property BoltAmber Auto
Sound Property Thunder Auto

Form Property FlashIce Auto
Form Property FlashViolet Auto
Form Property FlashAmber Auto
GlobalVariable Property StrikeX Auto
GlobalVariable Property StrikeY Auto
GlobalVariable Property CloudFlash Auto
Form Property Groundfall Auto
Form Property DepthMist Auto
Form Property SurfaceFall Auto
Sound Property NearThunder Auto
Sound Property FarThunder Auto

ObjectReference liveLight
ObjectReference mistRef
ObjectReference surfaceRef
ObjectReference[] flakeTiles
int gridX = -99999
int gridY = -99999
float radius
bool armed = false
int site = 0
int colorIndex = 0
ObjectReference liveBolt
Weather requested = None
bool inHaven = false

Function BindFrontProperties()
    If !SurfaceFall
        SurfaceFall = Game.GetFormFromFile(0x81A,"SafeHavenSky.esp")
    EndIf
    If !StrikeX
        StrikeX = Game.GetFormFromFile(0x818,"SafeHavenSky.esp") as GlobalVariable
    EndIf
    If !StrikeY
        StrikeY = Game.GetFormFromFile(0x819,"SafeHavenSky.esp") as GlobalVariable
    EndIf
    If !FlashIce
        FlashIce = Game.GetFormFromFile(2064,"SafeHavenSky.esp")
    EndIf
    If !FlashViolet
        FlashViolet = Game.GetFormFromFile(2065,"SafeHavenSky.esp")
    EndIf
    If !FlashAmber
        FlashAmber = Game.GetFormFromFile(2066,"SafeHavenSky.esp")
    EndIf
    If !CloudFlash
        CloudFlash = Game.GetFormFromFile(2067,"SafeHavenSky.esp") as GlobalVariable
    EndIf
    If !Groundfall
        Groundfall = Game.GetFormFromFile(2068,"SafeHavenSky.esp")
    EndIf
    If !DepthMist
        DepthMist = Game.GetFormFromFile(2069,"SafeHavenSky.esp")
    EndIf
    If !NearThunder
        NearThunder = Game.GetFormFromFile(2070,"SafeHavenSky.esp") as Sound
    EndIf
    If !FarThunder
        FarThunder = Game.GetFormFromFile(2071,"SafeHavenSky.esp") as Sound
    EndIf
    If !Squall
        Squall = Game.GetFormFromFile(2056,"SafeHavenSky.esp") as Weather
    EndIf
    If !Afterglow
        Afterglow = Game.GetFormFromFile(2057,"SafeHavenSky.esp") as Weather
    EndIf
    If !Front
        Front = Game.GetFormFromFile(2058,"SafeHavenSky.esp") as GlobalVariable
    EndIf
    If !BoltIce
        BoltIce = Game.GetFormFromFile(2060,"SafeHavenSky.esp")
    EndIf
    If !BoltViolet
        BoltViolet = Game.GetFormFromFile(2061,"SafeHavenSky.esp")
    EndIf
    If !BoltAmber
        BoltAmber = Game.GetFormFromFile(2062,"SafeHavenSky.esp")
    EndIf
    If !Thunder
        Thunder = Game.GetFormFromFile(0x0003FBF7,"Fallout4.esm") as Sound
    EndIf
EndFunction

Event OnInit()
    BindFrontProperties()
    StartTimer(0.5)
EndEvent

Event OnPlayerLoadGame()
    BindFrontProperties()
    CancelTimer(39)
    armed = false
    ClearBolt()
    ClearAir()
    requested = None
    StartTimer(0.5)
EndEvent

Event OnLocationChange(Location oldLocation, Location newLocation)
    StartTimer(0.25)
EndEvent

Event OnCellLoad()
    StartTimer(0.25)
EndEvent

Event OnTimer(int timerId)
    Actor player = Game.GetPlayer()
    If timerId == 40
        EndFlash()
        Return
    EndIf
    If timerId == 39
        If armed && player.GetWorldSpace() == Haven && !player.IsInInterior() && Math.Abs(Front.GetValue()) > 0.48
            Strike(player)
        EndIf
        armed = false
        Return
    EndIf
    If player && player.GetWorldSpace() == Haven && !player.IsInInterior()
        float days = Utility.GetCurrentGameTime()
        float hour = (days - Math.Floor(days)) * 24.0
        Weather target = Night
        If hour >= 5.0 && hour < 7.5
            target = Dawn
        ElseIf hour >= 7.5 && hour < 17.5
            target = Day
        ElseIf hour >= 17.5 && hour < 20.5
            target = Dusk
        EndIf
        If F4SE.GetPluginVersion("SafeHavenSky") > 0
            float pressure = Front.GetValue()
            target = Cycle
            If pressure > 0.40 || (requested == Squall && pressure > 0.20)
                target = Squall
            ElseIf pressure < -0.40 || (requested == Afterglow && pressure < -0.20)
                target = Afterglow
            EndIf
            If Math.Abs(pressure) > 0.48 && !armed
                If site % 3 == 0
                    radius = Utility.RandomFloat(1600,2850)
                ElseIf site % 3 == 1
                    radius = Utility.RandomFloat(8300,9800)
                Else
                    radius = Utility.RandomFloat(4100,6200)
                EndIf
                armed = true
                Debug.Trace("SafeHavenSky front approaching bearing=" + (site * (360.0 / 7)) + " color=" + colorIndex + " radius=" + radius)
                StartTimer(Utility.RandomFloat(5.0,12.0),39)
            EndIf
        EndIf
        If !inHaven || requested != target || (Weather.GetCurrentWeather() != target && Weather.GetCurrentWeatherTransition() >= 0.999)
            target.SetActive(true, false)
            requested = target
        EndIf
        UpdateAir(player, (hour >= 19.35 || hour < 5.65) || (Front && Math.Abs(Front.GetValue()) > 0.30))
        inHaven = true
        StartTimer(2.0)
    Else
        If inHaven
            CancelTimer(39)
            armed = false
            ClearBolt()
            ClearAir()
            ; Restore the destination climate immediately on an exterior-to-exterior teleport.
            If Weather.GetCurrentWeather() == requested || Weather.GetOutgoingWeather() == requested || Weather.GetSkyMode() <= 1
                Weather.ReleaseOverride()
                If player && !player.IsInInterior()
                    Weather destination = Weather.FindWeather(0)
                    If destination && destination != Dawn && destination != Day && destination != Dusk && destination != Night && destination != Cycle && destination != Squall && destination != Afterglow
                        destination.SetActive(false, false)
                    EndIf
                EndIf
            EndIf
            inHaven = false
            requested = None
        EndIf
        StartTimer(8.0)
    EndIf
EndEvent


Function RemoveRef(ObjectReference ref)
    If ref
        ref.DisableNoWait()
        ref.Delete()
    EndIf
EndFunction

Function EndFlash()
    If CloudFlash
        CloudFlash.SetValue(0)
    EndIf
    If liveBolt
        liveBolt.DisableNoWait()
    EndIf
    ObjectReference lightRef = liveLight
    liveLight = None
    RemoveRef(lightRef)
EndFunction

Function ClearBolt()
    CancelTimer(40)
    EndFlash()
    ObjectReference bolt = liveBolt
    liveBolt = None
    RemoveRef(bolt)
EndFunction

Function ClearTiles()
    If flakeTiles
        int i = 0
        While i < flakeTiles.Length
            RemoveRef(flakeTiles[i])
            i += 1
        EndWhile
        flakeTiles = None
    EndIf
    gridX = -99999
    gridY = -99999
EndFunction

Function ClearAir()
    ObjectReference oldSurface = surfaceRef
    surfaceRef = None
    RemoveRef(oldSurface)
    ObjectReference oldMist = mistRef
    mistRef = None
    ClearTiles()
    RemoveRef(oldMist)
EndFunction

ObjectReference Function AtGround(Actor player,Form base,float x,float y,float z)
    ObjectReference placed = player.PlaceAtMe(base,1,false,true)
    If placed
        placed.MoveTo(player,x-player.GetPositionX(),y-player.GetPositionY(),z-player.GetPositionZ(),false)
    EndIf
    Return placed
EndFunction

Function UpdateAir(Actor player,bool fallout)
    ; A teleport can unload the original grid while MoveTo or Enable is pending.
    ; Rebuild a stale anchor when the player is back in its attached cells.
    If mistRef
        bool nearMist = Math.Abs(player.GetPositionX()-2048.0) < 5500.0 && Math.Abs(player.GetPositionY()-2048.0) < 5500.0
        If mistRef.GetWorldSpace() != Haven || mistRef.IsDisabled() || (nearMist && !mistRef.Is3DLoaded())
            ObjectReference stale = mistRef
            mistRef = None
            RemoveRef(stale)
        EndIf
    EndIf
    If !mistRef && DepthMist
        mistRef = AtGround(player,DepthMist,2048,2048,0)
        If mistRef
            mistRef.EnableNoWait()
        EndIf
    EndIf
    If SurfaceFall && F4SE.GetPluginVersion("SafeHavenSky") > 0
        If flakeTiles
            ClearTiles()
        EndIf
        If !fallout
            ObjectReference retiring = surfaceRef
            surfaceRef = None
            RemoveRef(retiring)
        ElseIf !surfaceRef
            surfaceRef = player.PlaceAtMe(SurfaceFall,1,false,true)
            If surfaceRef
                surfaceRef.EnableNoWait()
            EndIf
        ElseIf surfaceRef.GetWorldSpace() != Haven || player.GetDistance(surfaceRef) > 720
            surfaceRef.MoveTo(player,0,0,0,false)
        EndIf
        Return
    EndIf
    If !fallout || !Groundfall
        If flakeTiles
            ClearTiles()
        EndIf
        Return
    EndIf
    int gx = Math.Floor(player.GetPositionX()/2048.0)
    int gy = Math.Floor(player.GetPositionY()/2048.0)
    If gx == gridX && gy == gridY
        Return
    EndIf
    If !flakeTiles
        flakeTiles = new ObjectReference[4]
    EndIf
    int i = 0
    bool complete = true
    While i < 4
        int x = gx + i % 2
        int y = gy + i / 2
        int slot = ((x % 2 + 2) % 2) + 2*((y % 2 + 2) % 2)
        float px = x*2048.0
        float py = y*2048.0
        ObjectReference tile = flakeTiles[slot]
        If !tile
            tile = AtGround(player,Groundfall,px,py,0)
            flakeTiles[slot] = tile
            If tile
                tile.SetAngle(0,0,slot*90)
                tile.EnableNoWait()
            Else
                complete = false
            EndIf
        ElseIf Math.Abs(tile.GetPositionX()-px)>8 || Math.Abs(tile.GetPositionY()-py)>8
            tile.MoveTo(player,px-player.GetPositionX(),py-player.GetPositionY(),-player.GetPositionZ(),false)
        EndIf
        i += 1
    EndWhile
    If complete
        gridX = gx
        gridY = gy
    EndIf
EndFunction

Function Strike(Actor player)
    ClearBolt()
    float bearing = site * (360.0 / 7)
    If radius <= 0
        radius = 4800.0
    EndIf
    float dx = 2048.0 + radius * Math.Sin(bearing) - player.GetPositionX()
    float dy = 2048.0 + radius * Math.Cos(bearing) - player.GetPositionY()
    Form lamp = FlashIce
    Form asset = BoltIce
    If colorIndex == 1
        lamp = FlashViolet
        asset = BoltViolet
    ElseIf colorIndex == 2
        lamp = FlashAmber
        asset = BoltAmber
    EndIf
    site = (site + 3) % 7
    colorIndex = (colorIndex + 1) % 3
    ObjectReference bolt = player.PlaceAtMe(asset,1,false,true)
    If !bolt
        Return
    EndIf
    liveBolt = bolt
    bolt.MoveTo(player,dx,dy,-player.GetPositionZ(),false)
    bolt.SetAngle(0,0,Utility.RandomFloat(0,360))
    If player.GetWorldSpace() != Haven || liveBolt != bolt
        Return
    EndIf
    float x = bolt.GetPositionX()
    float y = bolt.GetPositionY()
    liveLight = AtGround(player,lamp,x,y,390.0)
    If liveBolt != bolt || player.GetWorldSpace() != Haven
        ClearBolt()
        Return
    EndIf
    float distance = player.GetDistance(bolt)
    ; Compressed landscape scale: 6000 game units are one acoustic travel second.
    float delay = distance/6000.0
    StrikeX.SetValue(x)
    StrikeY.SetValue(y)
    float emitted = Utility.GetCurrentRealTime()
    bolt.EnableNoWait()
    If liveLight
        liveLight.EnableNoWait()
    EndIf
    CloudFlash.SetValue(1 + (colorIndex+2)%3)
    StartTimer(0.32,40)
    Debug.Trace("SafeHavenSky flash t=" + emitted + " d=" + distance + " delay=" + delay + " x=" + x + " y=" + y)
    float remaining = delay - (Utility.GetCurrentRealTime()-emitted)
    If remaining > 0
        Utility.Wait(remaining)
    EndIf
    If liveBolt == bolt && player.GetWorldSpace() == Haven && !player.IsInInterior()
        Sound voice = NearThunder
        If distance > 5700.0
            voice = FarThunder
        EndIf
        If voice
            int instance = voice.Play(player)
            If instance >= 0
                Sound.SetInstanceVolume(instance,0.95/(1.0+distance/19000.0))
            EndIf
            Debug.Trace("SafeHavenSky thunder t=" + Utility.GetCurrentRealTime() + " id=" + instance + " d=" + distance)
        EndIf
    EndIf
    Utility.Wait(1.0)
    If liveBolt == bolt
        ClearBolt()
    EndIf
EndFunction
