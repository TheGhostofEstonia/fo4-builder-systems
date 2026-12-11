"""Bank pockets shared by the continuous petal current and occasional gust releases."""
from dataclasses import dataclass
import json
import math

import numpy as np

from garden import UNITS,WATER,ground,east_x,west_x


@dataclass(frozen=True)
class Pocket:
    name: str
    reach: str
    gust: str
    x: float
    y: float
    side: int
    radius: float
    camera: tuple


# Coordinates are metres. Positive side is the east bank of its northbound river.
POCKETS=(
    Pocket('Shrine Bend','West04','',-3.54,4.0,1,.39,(-172,166,-41,326,38)),
    Pocket('Cherry Bank','East04','GustEastReach',7.87,-6.43,-1,.29,(585,-365,-57,206,39)),
    Pocket('Fork Mouth','West05','',-9.73,14.3,-1,.38,(-775,930,-47,53,39)),
    Pocket('Entry Bend','West02','GustWestEntry',-12.65,-26.85,-1,.30,(-948,-1966,-48,42,38)),
)


def mesh_floor(x,y):
    """Conservative surface height from either triangulation of the exported 32m / 36 bank grid."""
    h=32/36
    i,j=math.floor(x/h),math.floor(y/h)
    a,b=x/h-i,y/h-j
    x0,y0=i*h,j*h
    z0,z1,z2,z3=(ground(x0,y0),ground(x0+h,y0),ground(x0+h,y0+h),ground(x0,y0+h))
    uphill=(1-max(a,b))*z0+min(a,b)*z2+max(0,a-b)*z1+max(0,b-a)*z3
    downhill=max(0,1-a-b)*z0+max(0,a+b-1)*z2+min(a,1-b)*z1+min(b,1-a)*z3
    return max(uphill,downhill)


def shoreline(pocket,y):
    x=(east_x if pocket.reach.startswith('East') else west_x)(y)
    while mesh_floor(x,y)<WATER:
        x+=pocket.side*.02
        if abs(x)>40:
            raise ValueError(f'No bank found near {pocket.name}')
    return x


def nearest_shore(pocket):
    closest=4.
    for angle in range(0,360,3):
        x,y=math.cos(math.radians(angle)),math.sin(math.radians(angle))
        for i in range(1,math.ceil(closest/.02)):
            distance=.02*i
            if mesh_floor(pocket.x+distance*x,pocket.y+distance*y)>=WATER:
                closest=distance
                break
    return round(closest,3)


def hermite(a,b,tangent_a,tangent_b,seconds,length):
    u=max(0.,min(1.,seconds/length))
    return tuple((2*u**3-3*u*u+1)*p+(u**3-2*u*u+u)*length*v+
                 (-2*u**3+3*u*u)*q+(u**3-u*u)*length*w
                 for p,q,v,w in zip(a,b,tangent_a,tangent_b))


class BankOrbit:
    def __init__(self,pocket,landing,slot,duration=None):
        self.pocket=pocket
        self.landing=landing
        self.center=(pocket.x+.025*math.sin(slot*2.7),pocket.y+.031*math.cos(slot*1.6))
        self.rx=pocket.radius*(.65+.095*slot)
        self.ry=self.rx*(1.22+.045*slot)
        self.theta=(math.pi+.52 if pocket.side==1 else -.52)+.13*slot
        self.enter=(3.25+.23*slot if duration is None else 2.45+.10*slot)
        self.exit=(3.50+.22*slot if duration is None else 2.22+.06*slot)
        if duration is None:
            self.turns=1.38+.10*slot
            self.lap=10.4+.68*slot
            self.orbit=self.turns*self.lap
        else:
            self.orbit=duration-self.enter-self.exit
            self.turns=1.02+.047*slot
            self.lap=self.orbit/self.turns
        self.total=self.enter+self.orbit+self.exit
        self.omega=-pocket.side*math.tau/self.lap
        self.mouth=(pocket.x-pocket.side*(pocket.radius+.57+.09*slot),pocket.y+1.12+.10*slot)

    def ellipse(self,age):
        a=self.theta+self.omega*age
        c,s=math.cos(a),math.sin(a)
        return ((self.center[0]+self.rx*c,self.center[1]+self.ry*s),
                (-self.omega*self.rx*s,self.omega*self.ry*c))

    def xy(self,age):
        if age<self.enter:
            q,v=self.ellipse(0)
            return hermite(self.landing,q,(self.pocket.side*.035,.265),v,age,self.enter)
        age-=self.enter
        if age<=self.orbit:
            return self.ellipse(age)[0]
        q,v=self.ellipse(self.orbit)
        return hermite(q,self.mouth,v,(-self.pocket.side*.05,.29),age-self.orbit,self.exit)

    def proof(self,wet,age):
        """Integrate the reopened NIF positions in time order, including upstream portions."""
        p=self.pocket
        in_orbit=(age>=self.enter)&(age<=self.enter+self.orbit)
        curve=wet[in_orbit,:2]/UNITS-self.center
        phase=np.unwrap(np.arctan2(curve[:,1]/self.ry,curve[:,0]/self.rx))
        turns=float(abs(phase[-1]-phase[0])/math.tau)
        fitted=np.hypot(curve[:,0]/self.rx,curve[:,1]/self.ry)
        assert turns>self.turns-.09 and len(curve)>18,(p.name,turns,self.turns)
        assert np.max(abs(fitted-1))<.003 and np.max(np.diff(curve[:,1]))>.012 and np.min(np.diff(curve[:,1]))<-.012
        assert np.all(np.diff(phase)*self.omega>=-.0001)
        clearance=min(WATER-mesh_floor(x/UNITS,y/UNITS) for x,y,z in wet)
        assert clearance>.055,(p.name,clearance)
        assert np.linalg.norm(wet[-1,:2]/UNITS-self.mouth)<.16
        waterline=round(float(np.median(wet[:,2])),1)
        return dict(pocket=p.name,center=[round(a*UNITS,3) for a in self.center]+[waterline],
                    axes=[round(self.rx*UNITS,3),round(self.ry*UNITS,3)],
                    approachSec=round(self.enter,3),orbitSec=round(self.orbit,3),lapSec=round(self.lap,3),
                    measuredTurns=round(turns,3),rotation='clockwise' if self.omega<0 else 'counterclockwise',
                    exit=[round(v*UNITS,3) for v in self.mouth],minDepthM=round(clearance,3))


def write_manifest(folder):
    inputs=('river-petal-tracks.json','river-petals.json','gust-petal-check.json','gust-petals.json')
    if not all((folder/name).is_file() for name in inputs):
        return  # The other exporter finishes the shared manifest on a clean build.
    defaults=json.loads((folder/'river-petal-tracks.json').read_text())
    placements=json.loads((folder/'river-petals.json').read_text())
    gusts=json.loads((folder/'gust-petal-check.json').read_text())['reaches']
    bursts=json.loads((folder/'gust-petals.json').read_text())
    refs={row['id'].removeprefix('RiverPetals'):0x3100+i for i,row in enumerate(placements)}
    refs.update({row['id']:row['ref'] for row in bursts})
    result=[]
    for pocket in POCKETS:
        reaches=[row for row in defaults+gusts if row.get('reach',row.get('id')) in (pocket.reach,pocket.gust)]
        tracks=[]
        for reach in reaches:
            name=reach.get('reach',reach.get('id'))
            for t in reach['tracks']:
                ed=t.get('eddy')
                if ed and ed['pocket']==pocket.name:
                    loop=name==pocket.reach
                    touch=t['touchdownAt'] if loop else t['contactSec']
                    begin=touch+ed['approachSec']
                    end=begin+ed['orbitSec']
                    period=t['period'] if loop else 22
                    tracks.append(dict(node=t['node'],ref=refs[name],mode='loop' if loop else 'gust',
                        touchSec=touch,periodSec=period,orbitStartSec=round(begin%period,3),
                        orbitEndSec=round(end%period,3),**ed))
        bank=shoreline(pocket,pocket.y)
        recess=pocket.side*(bank-.5*(shoreline(pocket,pocket.y-2.4)+shoreline(pocket,pocket.y+2.4)))
        through=next(t for r in defaults if r['reach']==pocket.reach for t in r['tracks'] if not t.get('eddy'))
        result.append(dict(pocket=pocket.name,center=[round(pocket.x*UNITS,2),round(pocket.y*UNITS,2),through['landing'][2]],
                    bankSide='east' if pocket.side>0 else 'west',shorelineDistanceM=nearest_shore(pocket),
                    acrossChannelDistanceM=round(abs(bank-pocket.x),3),
                    shorelineRecessM=round(recess,3),camera=pocket.camera,
                    throughCurrent=dict(node=through['node'],ref=refs[pocket.reach],landing=through['landing']),
                    tracks=tracks))
    (folder/'petal-eddies.json').write_text(json.dumps(result,indent=2))
