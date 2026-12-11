"""Shared meter-based route/timing model for NIF authoring and independent checks."""
import bisect,math

UNITS_PER_METER=70.0
RADIUS=100.0
STATION_SPACING=50.0
FPS=30
PEAK_SPEED=8.0
DWELL_FRAMES=180
DOOR_FRAMES=36
DOOR_SLIDE=1.05
WHEEL_RADIUS=.34
CIRCUMFERENCE=math.tau*RADIUS
STATIONS=[i*STATION_SPACING for i in range(math.ceil(CIRCUMFERENCE/STATION_SPACING))]
LEGS=[(STATIONS[(i+1)%len(STATIONS)]-s)%CIRCUMFERENCE for i,s in enumerate(STATIONS)]
TRAVEL_FRAMES=[round(1.875*d/PEAK_SPEED*FPS) for d in LEGS]
STARTS=[]
cursor=0
for frames in TRAVEL_FRAMES:
    STARTS.append(cursor);cursor+=DWELL_FRAMES+frames
TOTAL_FRAMES=cursor
WHEEL_TURNS=round(CIRCUMFERENCE/(math.tau*WHEEL_RADIUS))

def smooth(u):
    u=max(0.0,min(1.0,u));return u*u*u*(u*(u*6-15)+10)

def sample(frame):
    if frame>=TOTAL_FRAMES:
        return {'distance':CIRCUMFERENCE,'door':0.0,'station':0,'moving':False}
    frame=max(0,frame);i=max(0,bisect.bisect_right(STARTS,frame)-1);local=frame-STARTS[i]
    if local<DWELL_FRAMES:
        # Open left, hold, close right, then pause before departure.
        door=smooth(local/DOOR_FRAMES)*(1-smooth((local-126)/DOOR_FRAMES))
        return {'distance':STATIONS[i],'door':door,'station':i,'moving':False}
    u=(local-DWELL_FRAMES)/TRAVEL_FRAMES[i]
    return {'distance':STATIONS[i]+LEGS[i]*smooth(u),'door':0.0,'station':i,'moving':True}

def pose(frame):
    state=sample(frame);theta=state['distance']/RADIUS
    state.update(x=RADIUS*math.cos(theta),y=RADIUS*math.sin(theta),yaw=theta,
                 wheel=-math.tau*WHEEL_TURNS*state['distance']/CIRCUMFERENCE,
                 door_slide=-DOOR_SLIDE*state['door'])
    return state


# ---------------------------------------------------------------------------
# Moving-reference route (version 2)
# The train is its own reference, moved by Papyrus TranslateToRef between
# markers. TranslateTo runs at a constant speed per call, so acceleration and
# braking are approximated by slower segments next to each station.
# ---------------------------------------------------------------------------

SEGMENT_LENGTH=6.25                 # target marker spacing along the arc, meters
RAMP=(0.3,0.6)                      # speed fraction of the first/last and second/second-last segments
DOOR_OPEN_SECONDS=DOOR_FRAMES/FPS
DOOR_HOLD_SECONDS=3.0
DEPART_PAUSE_SECONDS=0.6


def segment_speeds(count):
    """Speed fraction of each segment in a leg of `count` segments."""
    speeds=[]
    for i in range(count):
        edge=min(i,count-1-i)       # segments counted from the nearer station
        speeds.append(RAMP[edge] if edge<len(RAMP) else 1.0)
    return speeds


def waypoints():
    """Markers around the loop, starting at station 1.

    Each entry: arc distance (m), position (m), heading for the reference
    (Bethesda Z rotation, radians, clockwise), whether it is a station, and the
    speed (m/s) used to travel from the previous marker to this one.
    """
    points=[]
    for i,start in enumerate(STATIONS):
        count=max(2,round(LEGS[i]/SEGMENT_LENGTH))
        speeds=segment_speeds(count)
        for k in range(count):
            # k == 0 is the station itself; the next station starts the next leg.
            distance=start+LEGS[i]*k/count
            theta=distance/RADIUS
            arrive_speed=PEAK_SPEED*speeds[k-1] if k else PEAK_SPEED*speeds[-1]
            points.append({'distance':distance,'x':RADIUS*math.cos(theta),'y':RADIUS*math.sin(theta),
                           'heading':-theta,'station':k==0,'station_index':i if k==0 else None,
                           'arrive_speed':arrive_speed})
    return points


def wheel_period(speed):
    """Seconds per wheel revolution at a ground speed in m/s."""
    return math.tau*WHEEL_RADIUS/speed
