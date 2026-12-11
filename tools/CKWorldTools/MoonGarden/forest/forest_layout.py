"""Lay out the spruce copses, woodland floor colonies and batched grass tiles."""
import json
import math
import random
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
LAND=HERE.parent/'landscape'
sys.path.insert(0,str(LAND))
from garden import UNITS,WATER,ground,channels

STEP=32/36
NAMES=('FlyAgaric','Chanterelle','AmethystDeceiver','Moonbell','StarRosette')
# Sparse, offset source points leave clearings between mature stands and preserve
# cross-river views. The open swathe at north-centre frames the moon and shrine.
COPSES=(
    (-53,-52),(-43,-45),(-25,-51),(-4,-56),(16,-51),(37,-54),(52,-46),
    (52,-29),(40,-30),(31,-21),(54,-9),(38,0),(50,14),(33,22),
    (54,37),(41,47),(29,40),(24,56),(-24,48),(-40,50),(-53,42),
    (-41,29),(-53,18),(-33,12),(-46,0),(-35,-12),(-49,-26),(-29,-32)
)
HEROSITE=(4.12,-23.65)

def soil(x,y):
    """Interpolate the same 36×36 tessellation that the player walks on."""
    i=math.floor((x+64)/STEP);j=math.floor((y+64)/STEP)
    xx=-64+i*STEP;yy=-64+j*STEP;a=(x-xx)/STEP;b=(y-yy)/STEP
    sw=ground(xx,yy);ne=ground(xx+STEP,yy+STEP)
    if b<=a:return (1-a)*sw+(a-b)*ground(xx+STEP,yy)+b*ne
    return (1-b)*sw+(b-a)*ground(xx,yy+STEP)+a*ne

def metres(x,y,z):
    return [round(a*UNITS,3) for a in (x,y,z)]

def placement(fid,x,y,z,yaw,size=1.,slope=False):
    rx=ry=0.
    if slope:
        px=(soil(x+.09,y)-soil(x-.09,y))/.18
        py=(soil(x,y+.09)-soil(x,y-.09))/.18
        sn,cs=math.sin(yaw),math.cos(yaw)
        rx=-math.atan(px*sn+py*cs);ry=math.atan(px*cs-py*sn)
    return dict(local=fid,pos=metres(x,y,z),rot=[round(a,5) for a in (rx,ry,yaw)],scale=round(size,4))

def open_soil(x,y,margin=.3):
    return (max(abs(x),abs(y))<62.-margin and soil(x,y)>WATER+.16
            and channels(x,y)>1.30 and math.hypot(x,y)>4.4+margin
            and (y>1.8 or y< -42.1 or abs(x)>1.86+margin))

def outer_weight(x,y):
    return min(1.,max(0.,max((abs(x)-19)/13,(y-19)/16,(-y-35)/15)))

def specimens(models):
    rows=[dict(id=m['id'],mesh=m['mesh'],bounds=m['bounds'],local=0x3200+i,refs=[]) for i,m in enumerate(models)]
    rng=random.Random(508131)
    planted=[]
    for ci,(cx,cy) in enumerate(COPSES):
        desired=rng.randint(5,9)
        for i in range(66):
            if desired<=0:break
            x=cx+rng.gauss(0,5.3);y=cy+rng.gauss(0,4.7)
            mi=(i+ci)%len(models)
            size=rng.uniform(.78,1.15) if i<9 else rng.uniform(.47,.86)
            radius=models[mi]['radius_m']*size
            if not open_soil(x,y,radius*.58):continue
            if y>6 and abs(x)<8.7+.080*(y+40)+radius:continue
            if any(math.hypot(x-a,y-b)<1.9+.45*(r+radius) for a,b,r in planted):continue
            if abs(x)<20 and -43<y<22:continue
            if abs(x)>61-radius or abs(y)>61-radius:continue
            z=soil(x,y)-.055*size
            refs=rows[mi]['refs']
            refs.append(placement(0x4000+mi*256+len(refs),x,y,z,rng.uniform(0,math.tau),size))
            planted.append((x,y,radius));desired-=1
    return rows,planted

def existing_floor():
    d=json.loads((LAND/'understory-diagnostic.json').read_text())
    plants=[(x,y,(.39 if k.startswith('Wood') else .14)*s) for k,x,y,s in d['plants']
            if 0<x<9 and -27<y<-20]
    return plants+[(r['pos'][0]/UNITS,r['pos'][1]/UNITS,.34*r['scale']) for r in
                  json.loads((LAND/'flora-layout.json').read_text()) if 0<r['pos'][0]/UNITS<9 and -27<r['pos'][1]/UNITS<-20]

def floor_beds(models,trees):
    assets={m['id']:m for m in models}
    rows={name:dict(id=name,mesh=assets[name]['mesh'],bounds=assets[name]['bounds'],local=0x3220+i,refs=[])
          for i,name in enumerate(NAMES)}
    roots=[];nearby=existing_floor();hero={}
    rng=random.Random(138171)
    def plant(name,x,y,size,show=False):
        bounds=rows[name]['bounds']
        r=size*math.hypot(max(-bounds[0],bounds[3]),max(-bounds[1],bounds[4]))/UNITS
        if not open_soil(x,y,r) or any(math.hypot(x-a,y-b)<r+s+.14 for a,b,s in roots):return False
        if soil(x,y)-WATER<.22 or any(math.hypot(x-a,y-b)<.27+r for a,b,_ in trees):return False
        yaw=rng.uniform(0,math.tau)
        refs=rows[name]['refs'];n=NAMES.index(name)
        ref=placement(0x4400+n*0x300+len(refs),x,y,soil(x,y)-.013,yaw,size,True)
        refs.append(ref);roots.append((x,y,r))
        if show:hero[name]=ref['pos']
        return True
    # Find genuine vacant sockets near the lamplit bank and keep the bases apart.
    chosen=[]
    for i,name in enumerate(NAMES):
        options=[]
        for j in range(29):
            for k in range(28):
                x=2.65+j*.060;y=-25.25+k*.121
                if not open_soil(x,y) or soil(x,y)<-.43:continue
                existing=min(math.hypot(x-a,y-b)-r for a,b,r in nearby)
                spacing=min([math.hypot(x-a,y-b)-.91 for a,b in chosen] or [2])
                if spacing<0:continue
                options.append((min(existing,.8)+min(spacing,.3)*.51-.082*math.dist((x,y),HEROSITE),x,y))
        for _,x,y in sorted(options,reverse=True):
            if plant(name,x,y,.91 if i==0 else .78,True):chosen.append((x,y));break
    assert len(hero)==5,hero
    # Sparse fruiting clusters live beneath living spruce, usually toward the
    # drip line; occasional luminous woodland herbs appear in moister pockets.
    for i,(cx,cy,crown) in enumerate(trees):
        if i%3:continue
        name=NAMES[(i//3)%5]
        ang=rng.uniform(0,math.tau)
        r=rng.uniform(.40,1.1)*crown
        x=cx+r*math.cos(ang);y=cy+r*math.sin(ang)
        for j in range(1+(rng.random()<.54)):
            plant(name,x+rng.uniform(-.6,.6),y+rng.uniform(-.6,.6),rng.uniform(.65,1.10))
    # Points beside the stream supply additional cyan and violet clumps in view
    # as a visitor moves between the main garden and spruce perimeter.
    for centre in ((20,-30),(-18,-28),(18,-13),(-16,3),(20,13),(-18,20),(-7,28),(14,24)):
        for j in range(5):
            x=centre[0]+rng.uniform(-1.6,1.6);y=centre[1]+rng.uniform(-1.7,1.7)
            plant(NAMES[(j+3)%5],x,y,rng.uniform(.76,1.15))
    return list(rows.values()),hero

def build():
    def read(name):return json.loads((HERE/name).read_text())
    from north_grove import north_trees,forest_floor,botanicals
    spruce=read('spruce/models.json')
    rows,trees=specimens(spruce)
    floor,hero=floor_beds(read('floor-models.json'),trees)
    north=north_trees(spruce,rows,trees)
    added_floor=forest_floor(floor,north)
    understory=botanicals(north,floor)
    (HERE/'north-botanicals.json').write_text(json.dumps(understory,indent=2))
    rows+=floor
    grass=read('grass-sections.json')
    for m in grass:
        slot=m['tile']
        rows.append(dict(id=m['id'],mesh=m['mesh'],bounds=m['bounds'],local=0x3280+slot,
                     refs=[dict(local=0x6800+slot,pos=m['pos'],rot=[0,0,0],scale=1.)]))
    bases=[m['local'] for m in rows];refs=[r['local'] for m in rows for r in m['refs']]
    assert len(set(bases))==len(bases) and all(0x3200<=f<=0x32ff for f in bases)
    assert len(set(refs))==len(refs) and all(0x4000<=f<=0x6fff for f in refs)
    for m in rows:
        assert (HERE.parent/'stage/Data/Meshes'/m['mesh']).is_file() and m['refs'],m
    (HERE/'placements.json').write_text(json.dumps(rows,indent=2))
    stats=dict(trees=len(trees)+len(north),floor={r['id']:len(r['refs']) for r in floor},grassSections=len(grass),
               grassTufts=sum(g['tufts'] for g in grass),grassTriangles=sum(g['triangles'] for g in grass),
               showcase=hero,nearbyLamp=metres(1.67,-24,1.14),
               northTrees=len(north),northBotanicals={k:len(v) for k,v in understory.items()},
               northForestFloor={floor[i]['id']:n for i,n in added_floor.items()},
               northTreeHeightRange=[round(min(q[3] for q in north),2),round(max(q[3] for q in north),2)],
               northCentralTrunks=sum(abs(x)<6 for x,y,r,h in north),
               northMoonConeMaximumTipDegrees=round(max(math.degrees(math.atan2(soil(x,y)+h-1.6,y+40-r)) for x,y,r,h in north if abs(x)<(y+40)*math.tan(math.radians(4.5))+r),2))
    (HERE/'planting-check.json').write_text(json.dumps(stats,indent=2))
    print(stats)

if __name__=='__main__':build()
