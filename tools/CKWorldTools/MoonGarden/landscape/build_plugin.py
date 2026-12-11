"""Assemble the Moon Garden cell, native placed water and author-supplied assets."""
from pathlib import Path
from collections import defaultdict
import json
import math
import random
import struct
import sys

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
GAME=PROJECT.parents[2]
sys.path[:0]=[str(PROJECT),str(PROJECT.parent),str(GAME/'Tools/FalloutAnimationPipeline')]
from game_test.plugin_records import Record,group,packed,records,sub,zstr
from garden import UNITS,WATER,channels,ground,xyz,water_tiles,reflection_bounds
from flowers import meadow_plan
from forest.wind_layout import models as wind_models, placed_base

OUT=PROJECT/'stage/Data/MoonGarden.esp'
TAIL=struct.pack('<IHH',0,131,0)
CELL=0x01000800
def local(n):return 0x01000000|n
def u32(n):return struct.pack('<I',n)
def rec(sig,form,fields,flags=0):
    return Record(sig,form,flags,b''.join(sub(k,v) for k,v in fields),TAIL)

def build(understory_only=False):
    master=GAME/'Data/Fallout4.esm'
    want={0x1f7a9,0x197c58,0x197c59,0x995b4}
    donors={r.form_id:r for r in records(master,{b'CELL',b'WATR',b'ACTI',b'LIGH'}) if r.form_id in want}
    groups=defaultdict(list);persistent=[];temp=[];reference_cursor=0xB00
    layouts=json.loads((HERE/'mesh-layout.json').read_text())
    wind=wind_models()
    def clone(sig,base,fid,name,changes):
        source=donors[base];groups[sig].append(rec(sig,local(fid),[(t,changes.get(t,zstr(name) if t==b'EDID' else v)) for t,v in source.subs()]))
    def model(sig,fid,name,mesh,bounds,flags=0):
        fields=[('EDID',zstr(name)),('OBND',struct.pack('<6h',*bounds)),('MODL',zstr(mesh))]
        fields+=([('DNAM',struct.pack('<fIff',90,0,1,1))] if sig==b'STAT' else [('DATA',b'\1')])
        groups[sig].append(rec(sig,local(fid),fields,flags))
    def place(base,name,pos,rot=(0,0,0),scale=1,persist=False,fid=None):
        nonlocal reference_cursor
        if fid is None:fid=reference_cursor;reference_cursor+=1
        base=placed_base(base,pos,wind)
        fields=[('EDID',zstr(name)),('NAME',u32(base))]
        if scale!=1:fields.append(('XSCL',struct.pack('<f',scale)))
        fields.append(('DATA',struct.pack('<6f',*pos,*rot)))
        (persistent if persist else temp).append(rec(b'REFR',local(fid),fields,0x400 if persist else 0))
    place(0x32,'MoonGardenArrival',[0,-2800,4],persist=True,fid=0x801)
    # The game's Water1024 activator writes the native water pass in interiors.
    # Give the garden its own WATR so refinements never affect the parent preset.
    water=bytearray(dict(donors[0x197c58].subs())[b'DNAM'])
    water[4:8]=bytes((22,40,44,0));water[8:12]=bytes((8,19,29,0))
    struct.pack_into('<f',water,52,.28);struct.pack_into('<f',water,64,.91);struct.pack_into('<f',water,68,.095)
    water[96:100]=bytes((16,21,30,0));water[-1]=1
    clone(b'WATR',0x197c58,0x802,'MoonGardenStreamWater',{b'DNAM':bytes(water),b'XNAM':u32(0),b'YNAM':u32(0)})
    clone(b'ACTI',0x197c59,0x803,'MoonGardenStreamSurface',{b'WNAM':u32(local(0x802))})
    water_centers=water_tiles()
    for x,y in water_centers:
        place(local(0x803),f'MoonGardenWater{x//1024+4}{y//1024+4}',(x,y,WATER*UNITS))
    light=bytearray(dict(donors[0x995b4].subs())[b'DATA'])
    struct.pack_into('<I',light,4,244);light[8:12]=bytes((242,177,106,0))
    clone(b'LIGH',0x995b4,0x804,'MoonGardenLanternGlow',{b'DATA':bytes(light),b'FNAM':struct.pack('<f',.82)})
    bounce=bytearray(light);struct.pack_into('<I',bounce,4,235);bounce[8:12]=bytes((221,179,156,0))
    clone(b'LIGH',0x995b4,0x807,'MoonGardenFontBounce',{b'DATA':bytes(bounce),b'FNAM':struct.pack('<f',.68)})
    model(b'MSTT',0x805,'MoonGardenFireflies','MoonGarden\\Fireflies.nif',[-160,-160,-35,160,160,185])
    ids={}
    for i,row in enumerate(layouts):
        fid=0x810+i;name=row['id'];ids[name]=local(fid)
        model(b'STAT',fid,'MoonGarden'+name,row['mesh'],row['bounds'])
        if name not in ('PathLantern','StreamStone'):place(local(fid),'MoonGarden'+name+'Ref',row['pos'])
    for i,y in enumerate((-38,-31,-24,-17,-10,-3.6)):
        for sign in (-1,1):
            x=sign*1.67
            place(ids['PathLantern'],f'MoonGardenL{i+1}S{sign+1}',xyz(x,y,.035))
            place(local(0x804),f'MoonGardenLamp{i+1}S{sign+1}',xyz(x,y,1.14))
    rng=random.Random(631)
    for i in range(178):
        x,y=rng.uniform(-22,22),rng.uniform(-43,31)
        d=channels(x,y)
        if .57<d<1.50 and abs(x)>2 and math.hypot(x,y)>4.4:
            place(ids['StreamStone'],f'MoonGardenShoreStone{i}',xyz(x,y,ground(x,y)-.1),
                  (rng.uniform(-.18,.18),rng.uniform(-.13,.13),rng.uniform(0,6.2)),rng.uniform(.43,1.65))
    for i,(x,y) in enumerate([(-7,-36),(7,-32),(-8,-25),(6,-20),(-10,-13),(8,-8),(-7,1),(8,9),(-9,18),(14,-39)]):
        place(local(0x805),f'MoonGardenFireflyColony{i}',xyz(x,y,.16),(0,0,rng.uniform(0,6.2)),rng.uniform(1,1.5))
    for i,(x,y) in enumerate([(-9,-32),(7,-36),(-10,-18),(7,-21),(10,-7),(-8,2),(11,5),(-9,15)]):
        place(0x2b785,f'MoonGardenWaterMist{i}',xyz(x,y,-.47),(0,0,rng.uniform(0,6.2)),rng.uniform(.90,1.5))
    for row in json.loads((PROJECT/'scene-assets.json').read_text()):
        base=row['local']
        model(b'STAT',base,row['id'],row['mesh'],row['bounds'])
        if row['id']=='MoonGardenCherry':
            # Keep the published STAT and all placed IDs. An animated movable
            # static provides native controller updates, as on RaiderWindmill02.
            base=0x2F00
            model(b'MSTT',base,'MoonGardenWindCherry',row['mesh'],row['bounds'],0x10000)
        for r in row['refs']:
            place(local(base),r['id'],r['pos'],r.get('rot',(0,0,0)),r.get('scale',1),r.get('persistent',False),r['local'])
    river_petals=json.loads((HERE/'river-petals.json').read_text())
    for i,row in enumerate(river_petals):
        model(b'MSTT',0x3000+i,'MoonGarden'+row['id'],row['mesh'],row['bounds'],0x10000)
        place(local(0x3000+i),'MoonGarden'+row['id']+'Ref',row['pos'],fid=0x3100+i)
    gusts=json.loads((HERE/'gust-petals.json').read_bytes())
    for row in gusts:
        model(b'MSTT',row['local'],'MoonGarden'+row['id'],row['mesh'],row['bounds'],0x10000)
        place(local(row['local']),'MoonGarden'+row['id']+'Ref',row['pos'],fid=row['ref'])
    for row in wind.values():
        model(b'MSTT',row['local'],'MoonGardenWind'+row['id'].removesuffix('Wind'),row['mesh'],row['bounds'],0x10000)
    forest=json.loads((PROJECT/'forest/placements.json').read_text())
    for row in forest:
        base=row['local']
        model(b'STAT',base,'MoonGarden'+row['id'],row['mesh'],row['bounds'])
        for r in row['refs']:
            place(local(base),f"MoonGarden{row['id']}Ref{r['local']:04X}",r['pos'],
                  r.get('rot',(0,0,0)),r.get('scale',1),fid=r['local'])
    # One soft, short-range light at each showcase herb lets its colour reach the soil.
    # Elsewhere the plants use their emission masks alone.
    for i,(species,tint,height) in enumerate([('Moonbell',(110,203,160),17),('StarRosette',(161,120,207),9)]):
        soft=bytearray(light);struct.pack_into('<I',soft,4,56);soft[8:12]=bytes((*tint,0))
        clone(b'LIGH',0x995b4,0x3300+i,'MoonGarden'+species+'Light',{b'DATA':bytes(soft),'FNAM':struct.pack('<f',.36)})
        x,y,z=next(row for row in forest if row['id']==species)['refs'][0]['pos']
        place(local(0x3300+i),'MoonGarden'+species+'GlowRef',(x,y,z+height),fid=0x7000+i)
    # Native transparent water first; only the moving sky glint comes from
    # these non-colliding companions. The bank geometry occludes both layers.
    model(b'MSTT',0x806,'MoonGardenStreamReflection','MoonGarden\\StreamReflection.nif',reflection_bounds(water_centers))
    place(local(0x806),'MoonGardenStreamReflection00',(0,0,WATER*UNITS+1.6))
    # Retire the other per-tile references without reassigning their published IDs.
    reference_cursor+=len(water_centers)-1
    place(local(0x807),'MoonGardenOfferingLight',(32,-52,147))
    # Native pre-war ferns and sedges follow the higher bank in small groups.
    # Keep roots out of the channel and keep the shrine and lane unobstructed.
    flora_rng=random.Random(8781)
    planted=0
    for y0 in range(-43,30,3):
        for side in (-1,1):
            y=y0+flora_rng.uniform(-1.3,1.3)
            choices=[(side*k*.33,y) for k in range(10,65) if 1.14<channels(side*k*.33,y)<2.05
                     and math.hypot(side*k*.33,y)>5 and ground(side*k*.33,y)>WATER+.20]
            if not choices:continue
            x,y=flora_rng.choice(choices)
            for j in range(flora_rng.choice((2,3,4))):
                fx=x+flora_rng.uniform(-.74,.74);fy=y+flora_rng.uniform(-.8,.8)
                h=ground(fx,fy)
                if h<WATER+.16 or abs(fx)<3 or math.hypot(fx,fy)<4.9:continue
                base=flora_rng.choice((0x133875,0x133872)) if j==0 else flora_rng.choice((0x1aae16,0x1aae17))
                slope_x=(ground(fx+.16,fy)-ground(fx-.16,fy))/.32
                slope_y=(ground(fx,fy+.16)-ground(fx,fy-.16))/.32
                rz=flora_rng.uniform(0,math.tau)
                # FO4 rotates clockwise. Tilt in the mesh's local XY axes.
                du=slope_x*math.cos(rz)-slope_y*math.sin(rz)
                dv=slope_x*math.sin(rz)+slope_y*math.cos(rz)
                rx=-math.atan(dv)*.70;ry=math.atan(du)*.70
                place(base,f'MoonGardenBankPlant{planted:03d}',xyz(fx,fy,h-.024),(rx,ry,rz),flora_rng.uniform(.38,.72))
                planted+=1
    swathes=json.loads((HERE/'understory-layout.json').read_text())
    for i,row in enumerate(swathes):
        fid=0xD00+i
        model(b'STAT',fid,'MoonGarden'+row['id'],row['mesh'],row['bounds'])
        place(local(fid),'MoonGarden'+row['id']+'Ref',row['pos'],fid=0xE00+i)
    flowering=[] if understory_only else meadow_plan()
    meadow,woodland={},{}
    if flowering:
        grove=json.loads((PROJECT/'forest/north-botanicals.json').read_text())
        for row in flowering:
            row['refs'].extend(grove.get(row['id'],[]))
            assert len(row['refs'])<=64
        meadow=json.loads((PROJECT/'flora/meadow/export-report.json').read_text())
        woodland=json.loads((PROJECT/'flora/woodland/manifest.json').read_text())
    def botanical_bounds(name):
        bounds=woodland[name]['bounds'] if name in woodland else [[q*UNITS for q in v] for v in meadow[name]['bounds_metres']]
        return [math.floor(q) for q in bounds[0]]+[math.ceil(q) for q in bounds[1]]
    flowering_layout=[]
    for i,row in enumerate(flowering):
        name=row['id'];mesh='MoonGarden\\Flora\\'+name+'.nif'
        if not (OUT.parent/'Meshes'/mesh).is_file():
            raise FileNotFoundError('Unbuilt flower model '+mesh+' (use --understory-only for a groundcover preview)')
        model(b'STAT',row['model'],'MoonGarden'+name,mesh,botanical_bounds(name))
        alternate=name+'B'
        if alternate in meadow:
            alt_mesh='MoonGarden\\Flora\\'+alternate+'.nif';assert (OUT.parent/'Meshes'/alt_mesh).is_file()
            model(b'STAT',row['model']+32,'MoonGarden'+alternate,alt_mesh,botanical_bounds(alternate))
        for n,r in enumerate(row['refs']):
            # Sparser botanical variants feather the edge of each meadow colony.
            mixed=alternate in meadow and (n%3 in (1,2))
            fid=0x2000+64*i+n
            place(local(row['model']+(32 if mixed else 0)),f'MoonGarden{name}{n:02d}',r['pos'],r['rot'],r['scale'],fid=fid)
            flowering_layout.append(dict(species=name,variant=alternate if mixed else name,ref=f'{fid:06x}',pos=r['pos'],rot=r['rot'],scale=r['scale'],habitat=row['habitat']))
    if flowering:
        (HERE/'flora-layout.json').write_text(json.dumps(flowering_layout,indent=2))
    lighting=bytearray(dict(donors[0x1f7a9].subs())[b'XCLL'])
    # A small cool sky fill reveals the shoulders between warm lantern pools.
    # Give upward-facing cobbles a little more fill than vertical banks.
    for offset,color in {0:(16,21,34),4:(43,54,77),8:(11,15,27),40:(19,24,36),44:(14,18,29),
                         48:(18,24,37),52:(14,19,30),56:(10,14,23),60:(25,31,46),72:(13,18,32),
                         100:(11,15,27),104:(13,18,32)}.items():
        lighting[offset:offset+4]=bytes((*color,0))
    # This enclosed sky is physical geometry. Its far side is up to 27,400
    # units from a visitor on the outer bank. Keep the whole sphere in view;
    # the hand-placed low mist already provides depth at the water's edge.
    struct.pack_into('<ffii',lighting,12,3200,54000,36,49);struct.pack_into('<f',lighting,28,.57)
    struct.pack_into('<f',lighting,32,64000)
    struct.pack_into('<f',lighting,76,.025);struct.pack_into('<I',lighting,80,0)
    fields=[('EDID',zstr('MoonGarden')),('FULL',zstr('Garden of the Moon')),('DATA',struct.pack('<H',3)),
            ('XCLL',bytes(lighting)),('XCLW',struct.pack('<f',WATER*UNITS)),('XCWT',u32(local(0x802))),
            ('XWEM',zstr(r'data\Textures\MoonGarden\MoonReflection.dds'))]
    cell=rec(b'CELL',CELL,fields)
    nested=group(u32(CELL),6,group(u32(CELL),8,b''.join(map(packed,persistent)))+group(u32(CELL),9,b''.join(map(packed,temp))))
    cell_tree=group(b'CELL',0,group(u32((CELL&0xffffff)%10),2,group(u32(((CELL&0xffffff)//10)%10),3,packed(cell)+nested)))
    count=sum(map(len,groups.values()))+len(temp)+len(persistent)+1
    next_local=max(r.form_id&0xFFFFFF for r in [cell,*persistent,*temp,*(r for rows in groups.values() for r in rows)])+1
    header=rec(b'TES4',0,[('HEDR',struct.pack('<fII',1.0,count,next_local)),('CNAM',zstr('Moon Garden')),
               ('SNAM',zstr('Moonlit river garden and astronomical fountain.')),('MAST',zstr('Fallout4.esm')),('DATA',bytes(8)),('INTV',u32(1))])
    stream=packed(header)
    for sig in (b'LIGH',b'STAT',b'MSTT',b'ACTI',b'WATR'):
        stream+=group(sig,0,b''.join(map(packed,groups[sig])))
    OUT.parent.mkdir(parents=True,exist_ok=True);OUT.write_bytes(stream+cell_tree)
    reread=list(records(OUT));assert len(reread)==count+1
    assert len({r.form_id for r in reread})==len(reread)
    refbase=lambda r:struct.unpack('<I',dict(r.subs())[b'NAME'])[0]
    report={'cell':'MoonGarden','records':count,'water_tiles':sum(refbase(r)==local(0x803) for r in temp),'mist_refs':sum(refbase(r)==0x2b785 for r in temp),
            'firefly_refs':sum(refbase(r)==local(0x805) for r in temp),'lights':sum(refbase(r)==local(0x804) for r in temp),
            'landscape_sections':sum(x['id'].startswith('GardenBank') for x in layouts),'bank_plants':planted,
            'understory_sections':len(swathes),'custom_species':len(flowering),'flower_patches':sum(len(f['refs']) for f in flowering),
            'reflection_tiles':len(water_centers),'reflection_surfaces':sum(refbase(r)==local(0x806) for r in temp),'offering_lights':1,'path_m':40,
            'river_petal_reaches':len(river_petals),'gust_petal_reaches':len(gusts),
            'wind_placements':{role:sum(refbase(r) in {local(w['local']) for w in wind.values() if w['role']==role}
                                      for r in temp) for role in ('spruce','flower','grass')},
            'forest_refs':sum(len(row['refs']) for row in forest),'botanical_lights':2}
    (HERE/'records.json').write_text(json.dumps(report,indent=2));print(report)
if __name__=='__main__':build(understory_only='--understory-only' in sys.argv)
