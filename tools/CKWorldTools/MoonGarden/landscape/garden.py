"""Moon Garden, in metres relative to the fountain. The lane approaches from -Y."""
import math
import random

UNITS = 70
WATER = -.61

def west_x(y):
    return -8.7 + 2.3*math.sin(y*.092+.5) + 1.4*math.cos(y*.15)

def east_x(y):
    return 10.1 + 3.8*math.cos(y*.085-.8) + 1.4*math.sin(y*.18)

def south_y(x):
    return -19 + 3.1*math.sin(x*.17) + .11*x

def fork_y(x):
    return 15.4 + 3.5*math.sin(x*.105-.7) - .29*x

def channels(x, y):
    west,east = west_x(y),east_x(y)
    south,fork = south_y(x),fork_y(x)
    return min(abs(x-west)/(2.65+.54*math.cos(.12*y)),
               abs(x-east)/(3.55+.72*math.sin(.1*y)),
               abs(y-south)/1.08+max(0,abs(x)-12)*.48,
               abs(y-fork)/1.38+max(0,abs(x)-18)*.4)

def ground(x, y):
    t = min(1.,channels(x,y)/1.58)
    t = t*t*(3-2*t)
    waves = .46*math.sin(.22*x+.12*y)+.24*math.sin(.18*y-.33*x)+.12*math.cos(.48*x+.27*y)
    n = max(0.,min(1.,(abs(x)-2.5)/7,(math.hypot(x,y)-5)/5))
    land = -.17 + n*(waves+.46)
    # Hills fold around the perimeter and conceal the ends of the waterways.
    edge = min(1.,max(0,(max(abs(x)/63,abs(y)/65)-.59)/.34))
    hills = edge*edge*(9.5+3.1*math.sin(.094*x+.06*y)+2.4*math.cos(.071*y-.04*x))
    return -1.65 + t*(1.65+land) + hills

def xyz(x,y,z=None):
    return tuple(round(v*UNITS,3) for v in (x,y,ground(x,y) if z is None else z))

def water_tiles():
    """Centers of native 1024-unit sheets touched by a riverbed."""
    centers=[]
    for i in range(-4,5):
        for j in range(-4,5):
            x,y=i*1024,j*1024
            if any(ground((x+u)/UNITS,(y+v)/UNITS)<WATER
                   for u in range(-512,513,128) for v in range(-512,513,128)):
                centers.append((x,y))
    return centers

def reflection_bounds(tiles):
    xs,ys=zip(*tiles)
    return [min(xs)-512,min(ys)-512,-1,max(xs)+512,max(ys)+512,1]

def trees():
    # Hand-set canopy corridors; avoid channels, lanterns and the moon axis.
    picks = [(-5.1,-34), (11.8,-31),(-5.1,-24.5),(12.0,-17.5),(-5.0,-14.5),(5.6,-7.2),
             (6.6,1.8),(-7,6.6),(12.4,8.2),(-16,2),(-14,-16),(17,-24),
             (19,-37),(-17,-31),(-12,23),(17,24),(25,4),(-26,-6)]
    rng=random.Random(93)
    result=[]
    for x,y in picks:
        for dx in (0,-.8,.8,-1.7,1.7,-2.5,2.5):
            if channels(x+dx,y)>1.40 and abs(x+dx)>4.5:
                x+=dx
                break
        if channels(x,y)<1.15:continue
        result.append(dict(pos=xyz(x,y),rot=[0,0,round(rng.uniform(-math.pi,math.pi),3)],scale=round(rng.uniform(.85,1.12),3)))
    return result
