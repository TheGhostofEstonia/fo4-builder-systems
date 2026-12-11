"""Layer young conifers and a woodland understory on the north side of the shrine."""
from collections import Counter
import math
import random

from forest_layout import UNITS,WATER,soil,placement
from garden import trees as cherries
from flowers import meadow_plan

def dry(x,y,margin=.12):
    return (4.28<y<63.48-margin and abs(x)<63.48-margin and math.hypot(x,y)>4.39+margin
            and soil(x,y)>WATER+.075)

def north_trees(models,tree_rows,old):
    rng=random.Random(161195);all_roots=list(old)
    cherry=[(r['pos'][0]/UNITS,r['pos'][1]/UNITS) for r in cherries()]
    placed=[];counts=[0]*len(models)
    # The near islands alternate with water and the shorter centre crowns open onto
    # an unbroken outer skyline. Size follows depth, available soil, and sky elevation.
    stations=[(-3.3,7.3),(4.1,8.7),(-1.3,11.1),(8.6,13),(-14,12),(-18,20),
              (2,18.7),(-4.3,22.6),(14,20),(0,26),(-17,28),(18,28),
              (-3,33),(4.6,34),(-18,37),(16,37),(.4,40.5),(-8,45),(8,46),
              (-20,47),(21,49),(-2,51),(2.3,55),(-11,54),(13,56),(-18,59),
              (21,58),(-4,59),(5.4,60),(-11,60),(11.8,61)]
    for ci,(cx,cy) in enumerate(stations):
        desired=2 if cy<18 else rng.randint(2,4)
        for j in range(48):
            x=cx+(0 if not j else rng.gauss(0,1.9 if cy<16 else 3.2))
            y=cy+(0 if not j else rng.gauss(0,1.6 if cy<16 else 2.8))
            mi=(ci+j)%len(models);m=models[mi]
            depth=max(0,min(1,(y-6)/52))
            h=rng.uniform(.78,1.17)*(1.55+12.0*depth)
            if j>1 and rng.random()<.30:h*=rng.uniform(.45,.7)
            if abs(x)>(y+40)*.093:h*=rng.uniform(1,1.24)
            z=soil(x,y);radius=m['radius_m']*h/m['height_m']
            if abs(x)<(y+40)*math.tan(math.radians(4.5))+radius:
                # The actual lunar disc is centred about 13.8 degrees high at COC.
                h=min(h,1.60+(y+40-radius)*math.tan(math.radians(9.2))-z)
            if h<1.10:continue
            size=h/m['height_m'];radius=m['radius_m']*size
            if not dry(x,y,.27+radius*.12) or y<5.4+radius*.55:continue
            if any(not dry(x+.25*radius*math.cos(q),y+.25*radius*math.sin(q),.12) for q in (0,1.57,3.14,4.71)):continue
            if any(math.hypot(x-a,y-b)<1.05+.47*(s+radius) for a,b,s in all_roots):continue
            if any(math.hypot(x-a,y-b)<1.35+.30*radius for a,b in cherry):continue
            fid=0x5900+mi*256+counts[mi];counts[mi]+=1
            ref=placement(fid,x,y,z-.045*size,rng.uniform(0,math.tau),size)
            tree_rows[mi]['refs'].append(ref)
            all_roots.append((x,y,radius));placed.append((x,y,radius,h))
            desired-=1
            if desired==0:break
    assert len(placed)>50 and all(q>0 for q in counts)
    return placed

def forest_floor(floor,trees):
    rng=random.Random(684216);roots=[];counts=Counter()
    for row in floor:
        for p in row['refs']:
            x,y,_=p['pos'];roots.append((x/UNITS,y/UNITS,.40*p['scale']))
    for i,(cx,cy) in enumerate([(-2.2,5.8),(2.5,6.6),(-3.5,9.3),(.4,10.6),(4.1,11.5),
                  (-10.5,13),(6.1,17),(.9,18.9),(-3.2,21),(15.5,20),(-14,23),
                  (1.3,24),(-1.9,27),(17,29),(.9,31),(-14,33),(1.2,34.8),
                  (13,37),(-4.7,39),(3.8,42),(-12,45),(1.2,47),(7,50),(-5,53),(2,57)]):
        for j in range(16):
            row=floor[(i+j//4)%len(floor)];x=cx+rng.gauss(0,1.45);y=cy+rng.gauss(0,1.35)
            size=rng.uniform(.74,1.19);r=.43*size
            if not dry(x,y,r) or any(math.hypot(x-a,y-b)<r+s+.13 for a,b,s in roots):continue
            if any(math.hypot(x-a,y-b)<.35+r for a,b,*_ in trees):continue
            n=floor.index(row);fid=0x5B00+n*128+counts[n];counts[n]+=1
            row['refs'].append(placement(fid,x,y,soil(x,y)-.013,rng.uniform(0,math.tau),size,True))
            roots.append((x,y,r))
            if j>=2:break
    return counts

def botanicals(trees,floor):
    rng=random.Random(11139)
    existing=meadow_plan()
    busy=[(r['pos'][0]/UNITS,r['pos'][1]/UNITS,.31*r['scale']) for row in existing for r in row['refs'] if r['pos'][1]>0]
    busy.extend((r['pos'][0]/UNITS,r['pos'][1]/UNITS,.33*r['scale']) for row in floor for r in row['refs'] if r['pos'][1]>0)
    desired={'DryopterisFilixMas':25,'HyacinthoidesNonScripta':22,'AlliumUrsinum':18,'AnemoneNemorosa':18,
             'DigitalisPurpurea':15,'PrimulaVulgaris':14,'ViolaOdorata':13,'LeucanthemumVulgare':12,
             'MyosotisScorpioides':13,'IrisPseudacorus':10,'FilipendulaUlmaria':12,'PrimulaVeris':10}
    out={}
    for row in existing:
        species,habitat=row['id'],row['habitat']
        if species not in desired:continue
        goal=min(desired[species],63-len(row['refs']));placed=[]
        for ci in range(24):
            if len(placed)>=goal:break
            candidates=[]
            for attempt in range(100):
                x=rng.uniform(-22,22);y=rng.uniform(4.8,45 if species=='DryopterisFilixMas' else 34.0)
                if ci<2:x=rng.uniform(-5.4,5.4);y=rng.uniform(5.1,14.4)
                if not dry(x,y,.4):continue
                h=soil(x,y)-WATER
                if habitat in ('damp','waterline') and not .09<h<.49:continue
                lightdist=min(math.hypot(x-a,y-b) for a,b,*_ in trees)
                goal_lightdist=2.1 if habitat=='woodland' else 4.7
                candidates.append((rng.random()*.9-abs(lightdist-goal_lightdist)*.13,x,y))
            if not candidates:continue
            _,cx,cy=max(candidates)
            count=min(goal-len(placed),rng.randint(2,5))
            for j in range(50):
                x=cx+rng.gauss(0,1.0);y=cy+rng.gauss(0,.84)
                size=rng.uniform(.54,.91) if species=='DryopterisFilixMas' else rng.uniform(.72,1.12)
                r=(.43 if species=='DryopterisFilixMas' else .32)*size
                if not dry(x,y,r) or any(math.hypot(x-a,y-b)<r+s+.16 for a,b,s in busy):continue
                if any(math.hypot(x-a,y-b)<.28+r for a,b,*_ in trees):continue
                if habitat in ('waterline','damp') and soil(x,y)-WATER>.55:continue
                ref=placement(0,x,y,soil(x,y)-.012,rng.uniform(0,math.tau),size)
                del ref['local'];placed.append(ref);busy.append((x,y,r));count-=1
                if count==0:break
        assert len(placed)>=min(8,goal),(species,len(placed),goal)
        out[species]=placed
    return out
