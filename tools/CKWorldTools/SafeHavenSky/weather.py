"""Build the Safe Haven companion from the saved master and the base-game climate."""
import argparse
import os
import struct
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
GAME=HERE.parents[2]
sys.path.insert(0,str(GAME/'Tools/FalloutAnimationPipeline'))
from game_test.plugin_records import Record, records, sub, packed, group, zstr
from installation import enabled_lists, transact

MASTER='000UPTFINAL.esp'
PLUGIN='SafeHavenSky.esp'
STAGE=HERE/'stage/Data'
CLIMATE=0x02000800
PHASES={'Night':0x02000801,'Dawn':0x02000802,'Day':0x02000803,'Dusk':0x02000804,'Cycle':0x02000806,'Squall':0x02000808,'Afterglow':0x02000809}
STORMS={'Squall':'CommonwealthRain','Afterglow':'CommonwealthMistyRainy'}
EXTRA={'Front':0x0200080A,'BoltIce':0x0200080C,'BoltViolet':0x0200080D,'BoltAmber':0x0200080E,'Thunder':0x0003fbf7}
EXTRA.update(FlashIce=0x02000810,FlashViolet=0x02000811,FlashAmber=0x02000812,CloudFlash=0x02000813,
             Groundfall=0x02000814,DepthMist=0x02000815,NearThunder=0x02000816,FarThunder=0x02000817,StrikeX=0x02000818,StrikeY=0x02000819,SurfaceFall=0x0200081A)
QUEST=0x02000805


def make(template,fid,fields):
    return Record(template.signature,fid,template.flags,b''.join(sub(k,v) for k,v in fields),template.tail)


def phase_weather(donor,phase):
    fields=dict(donor.subs())
    sky=bytearray(fields[b'NAM0'])
    assert len(sky)==608
    for field,rgb in {0:(3,8,11),1:(9,19,21),6:(40,49,60),7:(8,24,18),8:(14,39,23),12:(13,31,26)}.items():
        offset=(field*8+3)*4
        sky[offset:offset+3]=bytes(rgb)
    if phase in STORMS:
        for period in range(8):
            for field in (0,1,6,7,8,12):
                at=(field*8+period)*4
                rgb=sky[at:at+3]
                sky[at:at+3]=bytes((min(255,int(rgb[0]*.91+8)),min(255,int(rgb[1]*.97+16)),int(rgb[2]*.74)))
    fog=list(struct.unpack('<18f',fields[b'FNAM']))
    near,far={'Squall':(1350,42000),'Afterglow':(2000,59000),'Cycle':(3400,200000),'Day':(3400,200000),'Night':(1050,74000),'Dawn':(650,52000),'Dusk':(1600,116000)}[phase]
    fog[:8]=(near,far,near,far,.42,.43,.70,.78)
    if phase=='Cycle':fog[2:4]=(1050,74000)
    fog[8:14]=(15,4600,15,4600,.34,.34)
    fog[14:18]=(30,5400,30,5400)
    if phase in STORMS:
        fog[:4]=(780,26700,650,21800) if phase=='Squall' else (1150,33500,890,24800)
        fog[8:14]=(9,3700,9,3600,.45,.46)
    params=bytearray(fields[b'DATA'])
    params[0],params[3]=(125 if phase in STORMS else 75),18
    if phase in STORMS:params[12:15]=bytes((178,206,255) if phase=='Squall' else (238,188,222))
    params[11]=(params[11]|16)&~32  # private effect sky is visible during all solar periods
    changes={b'EDID':zstr('SafeHavenSky'+phase),b'NAM0':sky,b'FNAM':struct.pack('<18f',*fog),
             b'NAM1':struct.pack('<I',0xffffffff),b'DATA':params,b'NNAM':fields[b'NNAM'] if phase in STORMS else bytes(4)}
    result=[]
    for sig,v in donor.subs():
        if phase in STORMS and sig==b'SNAM' and int.from_bytes(v[4:8],'little')==3:continue
        if sig==b'TNAM':continue  # Boston-specific skyline elements
        if sig==(b'GNAM' if b'GNAM' in fields else b'UNAM'):
            model='Cycle' if phase in STORMS else phase
            result.append((b'MODL',zstr('SafeHavenSky\\'+model+'.nif')))
        result.append((sig,changes.get(sig,v)))
    return make(donor,PHASES[phase],result)


def build():
    source=GAME/'Data'
    world,=[r for r in records(source/MASTER,{b'WRLD'}) if r.editor_id=='000UPT']
    header=next(records(source/MASTER,{b'TES4'}))
    assert [v for k,v in header.subs() if k==b'MAST']==[zstr('Fallout4.esm')]
    base={r.editor_id:r for r in records(source/'Fallout4.esm',{b'WTHR',b'CLMT'})}
    weathers=[phase_weather(base[STORMS.get(p,'CommonwealthClear2')],p) for p in PHASES]
    climate=base['DefaultClimate']
    timing=bytes([30,47,105,126,60,dict(climate.subs())[b'TNAM'][-1]])
    choices=struct.pack('<IiI',PHASES['Cycle'],100,0)
    changes={b'EDID':zstr('SafeHavenVerdantClimate'),b'WLST':choices,b'TNAM':timing}
    clmt=make(climate,CLIMATE,[(k,changes.get(k,v)) for k,v in climate.subs()])
    worldfields=[]
    for k,v in world.subs():
        if k==b'CNAM':continue
        if k==b'NAM2':worldfields.append((b'CNAM',struct.pack('<I',CLIMATE)))
        if k==b'PNAM':v=struct.pack('<H',struct.unpack('<H',v)[0]&~16)
        worldfields.append((k,v))
    assert sum(k==b'CNAM' for k,v in worldfields)==1
    override=make(world,world.form_id,worldfields)
    sys.path.insert(0,str(HERE.parent))
    from quest_native_records import _script,decode_vmad
    props=[dict(name='Haven',form=world.form_id)]+[dict(name=k,form=v) for k,v in (PHASES|EXTRA).items()]
    binding=struct.pack('<HHHBH',6,2,0,3,0)+bytes(2)+struct.pack('<HHhIHHH',1,0,0,QUEST,6,2,1)+_script('SafeHavenSkyClock',props)
    decode_vmad(binding)
    u32=lambda v:struct.pack('<I',v)
    qfields=[('EDID',zstr('SafeHavenSkyClockQuest')),('VMAD',binding),('FULL',zstr('Safe Haven sky')),
             ('DNAM',struct.pack('<HBBfB3x',1,30,0,0.,0)),('NEXT',b''),('ANAM',u32(1)),
             ('ALST',u32(0)),('ALID',zstr('Observer')),('FNAM',u32(0)),('ALFR',u32(0x14)),('ALED',b'')]
    quest=Record(b'QUST',QUEST,0,b''.join(sub(k,v) for k,v in qfields),world.tail)
    properties=dict(world.subs())
    x0,y0=struct.unpack('<ff',properties[b'NAM0'])
    x1,y1=struct.unpack('<ff',properties[b'NAM9'])
    regionfields=[('EDID',zstr('SafeHavenSkyRegion')),('RCLR',bytes((32,119,78,0))),('WNAM',u32(world.form_id)),
                  ('RPLI',u32(0)),('RPLD',struct.pack('<8f',x0,y0,x0,y1,x1,y1,x1,y0)),
                  ('RDAT',struct.pack('<IBB2x',3,1,100)),('RDWT',choices)]
    region=Record(b'REGN',0x02000807,0,b''.join(sub(k,v) for k,v in regionfields),world.tail)
    def item(sig,name,fields):
        return Record(sig,EXTRA[name],0,b''.join(sub(k,v) for k,v in [('EDID',zstr('SafeHavenSky'+name)),*fields]),world.tail)
    front=item(b'GLOB','Front',[('FNAM',b'f'),('FLTV',struct.pack('<f',0.0))])
    bolts=[item(b'MSTT',name,[('OBND',struct.pack('<6h',-4200,-4200,-100,4200,4200,7500)),
        ('MODL',zstr('SafeHavenSky\\'+name+'.nif')),('DATA',bytes(1))]) for name in EXTRA if name.startswith('Bolt')]
    cloud=item(b'GLOB','CloudFlash',[('FNAM',b'f'),('FLTV',struct.pack('<f',0))])
    light=next(r for r in records(source/'Fallout4.esm',{b'LIGH'}) if r.editor_id=='RadStormLight01NS')
    lights=[]
    for name,color in [('FlashIce',(163,218,255)),('FlashViolet',(208,166,255)),('FlashAmber',(255,210,157))]:
        ld=bytearray(dict(light.subs())[b'DATA'])
        struct.pack_into('<I',ld,4,3750)
        ld[8:11]=bytes(color)
        struct.pack_into('<I',ld,12,1)  # dynamic, nonshadowed omni
        lights.append(item(b'LIGH',name,[('OBND',dict(light.subs())[b'OBND']),('DATA',ld),('FNAM',struct.pack('<f',7.0))]))
    for name,box in [('Groundfall',(-1150,-1150,-24,1150,1150,610)),('DepthMist',(-20000,-20000,-1000,20000,20000,1100)),('SurfaceFall',(-2300,-2300,-2300,2300,2300,2300))]:
        bolts.append(item(b'MSTT',name,[('OBND',struct.pack('<6h',*box)),('MODL',zstr('SafeHavenSky\\'+name+'.nif')),('DATA',bytes(1))]))
    snd=next(r for r in records(source/'Fallout4.esm',{b'SNDR'}) if r.editor_id=='AMBWeatherThunderDistantHi')
    sounds=[]
    for name,wav in [('NearThunder','Near'),('FarThunder','Distant')]:
        fields=[('EDID',zstr('SafeHavenSky'+name))]
        for k,v in snd.subs():
            if k==b'EDID':continue
            if k==b'ANAM':
                if any(a==b'ANAM' for a,_ in fields):continue
                v=zstr('data\\Sound\\FX\\SafeHavenSky\\'+wav+'.wav')
            if k==b'BNAM':v=bytes([0,0,128,0,0,0])  # exact playback rate and nominal gain
            fields.append((k,v))
        sounds.append(make(snd,EXTRA[name],fields))
    positions=[item(b'GLOB',n,[('FNAM',b'f'),('FLTV',struct.pack('<f',0))]) for n in ('StrikeX','StrikeY')]
    groups=[[front,cloud,*positions],sounds,lights,bolts,[clmt],weathers,[region],[override],[quest]]
    head=make(header,0,[(b'HEDR',struct.pack('<fII',1.0,sum(len(rr)+1 for rr in groups),0x81b)),(b'CNAM',zstr('Safe Haven')),(b'SNAM',zstr('Safe Haven weather. Milky Way photograph: ESO/S. Brunier (CC BY 4.0), rotated and color graded. Daylight photographs: Poly Haven (CC0). See Docs/SafeHavenSky/Credits.txt.')),
        (b'MAST',zstr('Fallout4.esm')),(b'DATA',bytes(8)),(b'MAST',zstr(MASTER)),(b'DATA',bytes(8))])
    dest=STAGE/PLUGIN
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_bytes(packed(head)+b''.join(group(rr[0].signature,0,b''.join(map(packed,rr))) for rr in groups))
    seq=STAGE/'Seq/SafeHavenSky.seq'
    seq.parent.mkdir(parents=True,exist_ok=True)
    seq.write_bytes(u32(QUEST))
    rebuilt=list(records(dest))
    assert [r.editor_id for r in rebuilt[1:]]==[r.editor_id for rr in groups for r in rr]
    return dest


def install():
    local=Path(os.environ['LOCALAPPDATA'])/'Fallout4'
    versions={GAME/'Data'/f.relative_to(STAGE):f.read_bytes() for f in STAGE.rglob('*') if f.is_file()}
    lists=enabled_lists(local,MASTER)
    for path,raw in lists.items():
        prefix='*' if path.name.lower()=='plugins.txt' else ''
        lines=[s for s in raw.decode('utf-8-sig').splitlines() if s.lstrip('*').casefold()!=PLUGIN.casefold()]
        # Preserve the master's original position if the user already enabled it.
        old=path.read_text(encoding='utf-8-sig').splitlines() if path.exists() else []
        if prefix+MASTER in old:
            lines=[s for s in old if s.lstrip('*').casefold()!=PLUGIN.casefold()]
        versions[path]=('\r\n'.join([*lines,prefix+PLUGIN])+'\r\n').encode()
    return transact(versions,history=HERE/'install-history',label='Safe Haven sky')['receipt']


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install',action='store_true')
    args=parser.parse_args()
    print(build())
    if args.install:print(install())

