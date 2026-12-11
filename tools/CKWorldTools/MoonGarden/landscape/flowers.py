"""Site the twenty custom species in irregular colonies along a moisture gradient."""
import math
import random
from garden import UNITS,WATER,channels,ground,xyz

# Local base IDs remain stable as meshes receive revisions. Diameters and
# heights are the flora artists' metre envelopes, with room for inflorescences.
SPECIES=(
    ('BellisPerennis','shoulder',.45,.12),('LeucanthemumVulgare','meadow',.75,.54),
    ('PapaverRhoeas','meadow',.72,.58),('CentaureaCyanus','meadow',.68,.55),
    ('TrifoliumPratense','shoulder',.56,.30),('RanunculusAcris','damp',.67,.53),
    ('AchilleaMillefolium','meadow',.70,.56),('LotusCorniculatus','shoulder',.56,.19),
    ('CentaureaNigra','meadow',.68,.54),('PrimulaVeris','shoulder',.48,.23),
    ('HyacinthoidesNonScripta','woodland',.65,.36),('PrimulaVulgaris','shoulder',.50,.19),
    ('ViolaOdorata','shoulder',.46,.17),('AnemoneNemorosa','woodland',.55,.25),
    ('AlliumUrsinum','woodland',.69,.40),('MyosotisScorpioides','waterline',.58,.36),
    ('IrisPseudacorus','waterline',.75,1.08),('FilipendulaUlmaria','damp',.68,1.0),
    ('DigitalisPurpurea','woodland',.58,1.18),('DryopterisFilixMas','woodland',1.,.62),
)

def meadow_plan():
    rows=[];occupied=[]
    for i,(species,habitat,diameter,height) in enumerate(SPECIES):
        rng=random.Random(31003+i)
        item=dict(id=species,model=0x1000+i,habitat=habitat,refs=[])
        planted=item['refs'];radius=diameter*.5
        # Alternate sides at each reach. Two pockets are close enough for a
        # walking visitor to identify flowers; two others cross the watershed.
        for pocket,(ylo,yhi) in enumerate(((-39,-28),(-26,-13),(-12,1),(3,17),(17,31))):
            sign=1 if (i+pocket)%2==0 else -1
            width=(2.18,7.8) if pocket<3 and habitat in ('shoulder','woodland') else (3.,28.)
            if habitat=='meadow' and pocket<3:width=(2.6,14.)
            candidates=[]
            for attempt in range(160):
                x=sign*rng.uniform(*width);y=rng.uniform(ylo,yhi)
                h=ground(x,y);d=channels(x,y)
                if math.hypot(x,y)<5.4 or h<WATER-.035:continue
                if habitat=='waterline':suit=-abs(h-(WATER+.09))*3.2
                elif habitat=='damp':suit=-abs(d-1.42)*.88
                elif habitat=='woodland':suit=-abs(abs(x)-(5.2 if pocket<3 else 14))*.055
                elif habitat=='shoulder':suit=-abs(abs(x)-(2.95 if y<0 else 8.5))*.15
                else:suit=-abs(d-2.45)*.15
                separation=min([math.hypot(x-u,y-v) for u,v in occupied]+[8])
                candidates.append((suit+.68*rng.random()-.45*max(0,2.4-separation),x,y))
            if not candidates:continue
            _,cx,cy=max(candidates);occupied.append((cx,cy))
            angle=rng.uniform(0,math.tau);copies=rng.randint(4,8) if height<.85 else rng.randint(3,5)
            for t in range(20):
                if copies<=0:break
                spread_a=rng.gauss(0,.66);spread_b=rng.gauss(0,.32)
                x=cx+spread_a*math.cos(angle)-spread_b*math.sin(angle)
                y=cy+spread_a*math.sin(angle)+spread_b*math.cos(angle)
                h=ground(x,y);scale=rng.uniform(.81,1.23)
                if (y<1 and abs(x)<1.86+radius*scale) or math.hypot(x,y)<4.35+radius*scale:continue
                if h<WATER+(-.08 if species=='IrisPseudacorus' else .035):continue
                if any((x-sign*1.67)**2+(y-lamp)**2<(.41+radius*scale)**2 for lamp in (-38,-31,-24,-17,-10,-3.6)):continue
                if any((x-r['pos'][0]/UNITS)**2+(y-r['pos'][1]/UNITS)**2<(radius*.77)**2 for r in planted):continue
                # The root rests in soil. Tiny sloping banks need a small key-in;
                # stalks grow upright instead of following the riverbank normal.
                planted.append(dict(pos=xyz(x,y,h-.018),rot=(0,0,rng.uniform(0,math.tau)),scale=scale))
                copies-=1
        assert 12<=len(planted)<=40,species
        rows.append(item)
    return rows
