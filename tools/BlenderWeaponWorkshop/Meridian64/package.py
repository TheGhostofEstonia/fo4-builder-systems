"""Build Meridian's private weapon, ammunition, animation registration and hall display."""
from pathlib import Path
import math
import random
import struct
import sys
import wave
from array import array
here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path.insert(0,str(game/'Tools/FalloutAnimationPipeline'))
from game_test.plugin_records import records,Record,packed,sub,zstr,group
out=here/'build/Data';ns='UPTW_Meridian64'
u=lambda n:struct.pack('<I',n)
fid=lambda n:0x01000000+n
bounds=lambda *v:struct.pack('<6h',*v)
tail=struct.pack('<IHH',0,131,0)
def record(sig,id,ed,fields,flags=0):
    return Record(sig.encode(),id,flags,sub('EDID',zstr(ed))+b''.join(sub(k,v) for k,v in fields),tail)
def header(masters,count,nextid):
    return packed(Record(b'TES4',0,0,sub('HEDR',struct.pack('<fII',1,count,nextid))+sub('CNAM',zstr('UPT Workshop'))+
        b''.join(sub('MAST',zstr(m))+sub('DATA',bytes(8)) for m in masters),tail))
def model(n):
    return zstr('Weapons\\Meridian64\\'+n+'.nif')
assembly=[]
def add(sig,local,ed,fields):
    r=record(sig,fid(local),ed,fields);assembly.append(r);return r
gun=0x800;ammo=0x801;proj=0x802;anim=0x803
add('KYWD',anim,'M64AnimationSet',[('CNAM',u(0xffffff)),('TNAM',u(0))])
# Weapon-role subgraphs inherit common locomotion and action dispatch. Our private
# folder has first priority for aiming, firing and exchanging the cassette.
race=[('BOD2',u(0)),('DATA',bytes(200)),('MNAM',b''),('FNAM',b'')]
race.extend([('NAME',b'\0')]*32)
race.extend([('RBPC',bytes(128)),('VNAM',u(0xffffffff)),('SADD',u(0x166729))])
for fp,behavior,paths in [
    (True,'Pistol_GunWrappingBehavior',['Meridian64','Paired','Pistol','Common']),
    (False,'NoHandIKRelaxedWeaponWrappingBehavior',['Weapon\\Meridian64','Weapon\\Pistol','Weapon\\Rifle\\Neutral','Paired',''])]:
    root='Actors\\Character\\'+('_1stPerson\\' if fp else '')
    race.extend([('STKD',u(fid(anim))),('SGNM',zstr(root+'Behaviors\\'+behavior+'.hkx'))])
    race.extend(('SAPT',zstr((root+'Animations\\'+path).rstrip('\\'))) for path in paths)
    race.append(('SRAF',struct.pack('<HH',1,int(fp))))
add('RACE',0x804,'M64HumanWeaponSubgraphs',race)
audio=['Discharge','CassetteOut','CassetteIn','Slide','Dry']
def synth(name,idx):
    # All waveforms originate here. A swept oscillator gives the report its 1960s radio tone.
    path=out/'Sound/FX/Meridian64'/(name+'.wav');path.parent.mkdir(parents=True,exist_ok=True)
    rate=44100;length=[.48,.29,.26,.21,.10][idx];rng=random.Random(6400+idx)
    pcm=array('h');last=0.
    for i in range(round(rate*length)):
        t=i/rate;white=rng.uniform(-1,1);last=last*.72+.28*white
        if idx==0:
            s=(1.8*last*math.exp(-t*16)+.50*math.sin(2*math.pi*(83*t+24*(1-math.exp(-t*25))))*math.exp(-t*13)
                +.18*math.sin(2*math.pi*(360*t+16*(1-math.exp(-t*16))))*math.exp(-t*12))
        else:
            pulse=max(0,t-length*.53)
            s=.52*white*math.exp(-t*56)+.24*math.sin(2*math.pi*(320+64*idx)*t)*math.exp(-t*35)
            if t>length*.53:s+=(.62*white+.24*math.sin(2*math.pi*1550*t))*math.exp(-pulse*61)
        pcm.append(round(29500*math.tanh(s)*min(1,(length-t)*130)))
    with wave.open(str(path),'wb') as w:w.setparams((1,2,rate,0,'NONE','not compressed'));w.writeframes(pcm.tobytes())
for i,s in enumerate(audio):
    synth(s,i)
    add('SNDR',0x810+i,'M64'+s,[('CNAM',u(0x1eef540a)),('GNAM',u(0x4aeef)),
        ('ANAM',zstr('Data\\Sound\\FX\\Meridian64\\'+s+'.wav')),('ONAM',u(0x38bf0)),('LNAM',bytes(4)),('BNAM',struct.pack('<bbBBH',0,2,70,0,140))])
flash_light=0x815
light_data=struct.pack('<iI4BI10fIf',-1,92,166,88,255,0,0,1.8,90,1,0,0,0,1,1,1,0,0,0)
add('LIGH',flash_light,'M64CoronaLight',[('OBND',bounds(-1,-1,-1,1,1,1)),('DATA',light_data),('FNAM',struct.pack('<f',.75))])
# Native on-strike burn. The engine applies one duration-limited effect per hit.
base=game/'Data/Fallout4.esm'
burn=next(r for r in records(base,{b'MGEF'}) if r.editor_id=='ModEnergyWeaponFireDamage')
value=bytearray(dict(burn.subs())[b'DATA'])
assert len(value)==152 and struct.unpack_from('<I',value,68)[0]==0x2d4
# Preserve the damage-over-time effect. Impact records own the localized visuals.
struct.pack_into('<I',value,32,0)
add('MGEF',0x826,'M64SurfaceFusion',[('FULL',zstr('Surface fusion')),('DATA',value),('SNDD',b''),('DNAM',zstr('Residual heat'))])
add('ENCH',0x827,'M64ThermalAfterburn',[('OBND',bounds(0,0,0,0,0,0)),('FULL',zstr('Thermal afterburn')),
    ('ENIT',struct.pack('<9I',0,4,1,0,1,6,0,0,0)),('EFID',u(fid(0x826))),('EFIT',struct.pack('<fII',4,0,3))])
glow=bytearray(157)
struct.pack_into('<III4B9f',glow,0,5,1,3,255,170,54,0,.05,.38,.55,.72,.05,2,.014,-.065,3.8)
struct.pack_into('<4B8fI4fI',glow,52,244,79,14,0,.05,.32,.6,.04,.02,2,1,.13,2,0,10,255,0,0)
struct.pack_into('<4B4BB6fI2f',glow,112,255,98,19,0,131,39,12,0,4,1.35,1,.6,0,.38,1,8,3.8,3.8)
add('EFSH',0x825,'M64MoltenFissures',[('ICON',zstr(r'Weapons\Meridian64\FusionVeins.dds')),('NAM7',zstr('')),('NAM8',zstr('')),('DATA',b''),('DNAM',glow)])
decal=struct.pack('<7fBBH4B',10,15,10,15,12,.12,1,0,10,32,255,255,255,0)
add('TXST',0x828,'M64VitrifiedScar',[('OBND',bounds(-8,-8,-2,8,8,2)),('TX00',zstr(r'Weapons\Meridian64\VitrifiedScar.dds')),
    ('DODT',decal),('DNAM',struct.pack('<H',1))])
add('IPCT',0x829,'M64MoltenContact',[('MODL',model('AuroraContact')),('DATA',struct.pack('<fIffII',2.65,0,89,0,1,0)),
    ('DODT',decal),('DNAM',u(fid(0x828)))])
# Parents resolve material variants, including armor and synths that are actors
# but return metal from their collision. Keep the existing impact for other surfaces.
mat_records={r.form_id:r for r in records(base,{b'MATT'})}
by_editor={
    'Material_Metal':'Metal','MaterialActorMetal':'Metal','MaterialActorSynthGen1':'Metal','Material_Casing':'Metal',
    'MaterialStoneConcrete':'Concrete','MaterialStoneConcreteStairs':'Concrete','Material_Stone':'Concrete',
    'Material_Actor':'Flesh','Material_Organic':'Flesh',
    'MaterialActorGhost':'Other','MaterialActorSkeleton':'Other','MaterialCeramicCoffeeMug':'Other','MaterialGroundTileVinyl':'Other'}
def surface_family(material):
    seen=set()
    while material and material not in seen:
        seen.add(material);row=mat_records[material]
        if row.editor_id in by_editor:return by_editor[row.editor_id]
        material=int.from_bytes(dict(row.subs()).get(b'PNAM',bytes(4)),'little')
    return 'Other'
impact_ids={'Other':0x829}
for family,local,texture,width,length in [('Metal',0x830,'AlloyScar',17,42),('Flesh',0x832,'TissueScar',12,2),('Concrete',0x834,'MasonryScar',22,42)]:
    decal=struct.pack('<7fBBH4B',width,width,width,width,32,.24,1,16,10,0,255,255,255,0)
    tex=lambda suffix:zstr('Weapons'+chr(92)+'Meridian64'+chr(92)+texture+suffix+'.dds')
    maps=[('TX00',tex(''))]
    if family!='Flesh':maps.append(('TX01',tex('Normal')))
    add('TXST',local,'M64'+family+'Scar',[('OBND',bounds(-12,-12,-2,12,12,2)),*maps,('DODT',decal),('DNAM',struct.pack('<H',1))])
    add('IPCT',local+1,'M64'+family+'Impact',[('MODL',model('Contact'+family)),('DATA',struct.pack('<fIffII',length,0,89,0,1,0)),('DODT',decal),('DNAM',u(fid(local)))])
    impact_ids[family]=local+1
for family,node,local in [('Metal',1640,0x836),('Flesh',1641,0x837),('Concrete',1642,0x838)]:
    add('ADDN',local,'M64'+family+'Particles',[('OBND',bounds(-64,-64,-64,64,64,64)),
        ('MODL',model('Particles'+family)),('DATA',u(node)),('DNAM',struct.pack('<HH',0,1))])
bindings={mat:impact_ids[surface_family(mat)] for mat in sorted(mat_records)}
assert set(bindings.values())==set(impact_ids.values())
add('IPDS',0x82a,'M64ContactMaterials',[('PNAM',struct.pack('<II',mat,fid(impact))) for mat,impact in bindings.items()])
projectile=bytearray(93)
struct.pack_into('<HHfff',projectile,0,0x208,4,0.,10000.,12288.)
struct.pack_into('<I',projectile,20,fid(flash_light))
struct.pack_into('<fff',projectile,40,.045,.055,2.)
struct.pack_into('<4f',projectile,64,0.,2.5,.21,.25)
struct.pack_into('<I',projectile,84,0x88767)
projectile[88]=1
add('PROJ',proj,'M64AuroraProjectile',[('OBND',bounds(-3,0,-3,3,1,3)),('MODL',model('AuroraPulse')),
    ('DATA',b''),('DNAM',bytes(projectile)),('NAM1',model('Corona')),('VNAM',u(1))])
add('AMMO',ammo,'M64AuroraAmmo',[('OBND',bounds(-4,-3,-2,4,3,2)),('FULL',zstr('Aurora No. 64 Cartridge')),
    ('MODL',model('AuroraCarton')),('KSIZ',u(1)),('KWDA',u(0xf4ae8)),('DATA',struct.pack('<If',2,.025)),
    ('DNAM',struct.pack('<IIII',fid(proj),4,0,0)),('NAM1',model('AuroraCase'))])
stats=bytearray(132)
struct.pack_into('<I8f',stats,0,fid(ammo),1,1,1,220,840,.30,0,.5)
struct.pack_into('<IHBffIH',stats,48,2,8,9,4,2.1,128,24)
struct.pack_into('<I8I',stats,69,1,fid(0x810),fid(0x810),0,fid(0x814),0,0,0,0)
struct.pack_into('<f',stats,106,.30);struct.pack_into('<f',stats,112,20)
struct.pack_into('<f',stats,128,3.4028234e38)
fire=struct.pack('<7fBIII',.30,.26,.41,.13,1.8,0,.24,1,fid(proj),0,0)
# A named factory-finish slot makes the complete receiver inspectable at a
# weapons workbench. Its only mod is metadata; the painted geometry is the base model.
add('KYWD',0x82b,'ma_M64Finish',[('CNAM',u(0xffffff)),('TNAM',u(5))])
finish_slot=0x24004  # ap_gun_receiver
mod_header=struct.pack('<IIBB4sBBII',0,0,0,0,b'WEAP',0,0,finish_slot,0)
add('OMOD',0x82c,'mod_M64FactoryFinish',[('FULL',zstr('Survey Division factory finish')),
    ('DESC',zstr('Lagoon enamel, satin nickel and molded phenolic.')),('DATA',mod_header),('MNAM',u(fid(0x82b))),('LNAM',u(fid(0x82e)))])
add('MISC',0x82e,'miscmod_M64FactoryFinish',[('OBND',bounds(-2,-2,-1,2,2,1)),('FULL',zstr('Meridian factory optical assembly')),('MODL',model('AuroraCarton')),('DATA',struct.pack('<If',15,.2))])
add('COBJ',0x82d,'co_mod_M64FactoryFinish',[('FVPA',struct.pack('<II',0x1fabd,1)),('CNAM',u(fid(0x82c))),('INTV',struct.pack('<H',1))])
template=struct.pack('<IIIh4BIBBB',1,0,0,-1,1,0,0,0,fid(0x82c),0,0,1)
# Keep the entire instrument visible while giving its side profile more of the bench viewport.
add('TRNS',0x82f,'M64InstrumentPreview',[('DATA',struct.pack('<9f',13.5,145,0,0,0,4.71,1.38,-1,2.4))])
keys=[fid(anim),0x4a0a0,0x92a86,0xf4aea,0x10c485,0x3adb3,0xd192e,0xcf786,fid(0x82b)]
add('WEAP',gun,'UPTW_Meridian64',[('OBND',bounds(-3,-5,-9,3,15,6)),('PTRN',u(fid(0x82f))),('FULL',zstr('Meridian 64')),
    ('MODL',model('Meridian64')),('EITM',u(fid(0x827))),('EAMT',struct.pack('<H',10000)),('ETYP',u(0x4334d)),('KSIZ',u(len(keys))),('KWDA',b''.join(map(u,keys))),
    ('DESC',zstr('Meridian Instrument Co. | Survey Series, 1964.')),('APPR',u(finish_slot)),('OBTE',u(1)),('OBTF',b''),('FULL',zstr('Meridian 64')),('OBTS',template),('STOP',b''),('MOD4',model('Meridian64')),
    ('DNAM',bytes(stats)),('FNAM',fire),('CRDT',struct.pack('<ffI',2,1,0)),('INAM',u(fid(0x82a))),('WAMD',u(0x3a75d)),('WZMD',u(0x4b246))])
for local,product,count,cost in [(0x820,gun,1,4),(0x821,ammo,24,1)]:
    add('COBJ',local,'co_M64'+('Sidearm' if product==gun else 'Aurora'),[('FVPA',struct.pack('<IIII',0x1fabd,cost,0x1fa9c,1)),
        ('CNAM',u(fid(product))),('BNAM',u(0x102158)),('FNAM',u(0x6980c)),('INTV',struct.pack('<H',count))])
groups=[]
for sig in (b'KYWD',b'MISC',b'TXST',b'MGEF',b'ENCH',b'RACE',b'LIGH',b'WEAP',b'AMMO',b'PROJ',b'COBJ',b'SNDR',b'IPCT',b'IPDS',b'ADDN',b'EFSH',b'OMOD',b'TRNS'):
    groups.append(group(sig,0,b''.join(packed(r) for r in assembly if r.signature==sig)))
esp=out/(ns+'.esp');esp.write_bytes(header(['Fallout4.esm'],len(groups)+len(assembly),0x839)+b''.join(groups))
hall='000UPT_AssetTest.esp';cell=next(r for r in records(game/'Data'/hall,{b'CELL'}) if r.editor_id=='UPTAssetTest')
c=record('CONT',0x03000800,'M64DemoCase',[('OBND',bounds(-4,-3,-2,4,3,2)),('FULL',zstr('Meridian Instrument Co. | Demonstrator')),
    ('MODL',model('AuroraCarton')),('COCT',u(2)),('CNTO',struct.pack('<Ii',0x02000800,1)),('CNTO',struct.pack('<Ii',0x02000801,48)),('DATA',struct.pack('<Bf',0,0))])
r=record('REFR',0x03000801,'M64DemonstratorRef',[('NAME',u(c.form_id)),('XSCL',struct.pack('<f',3)),
    ('DATA',struct.pack('<6f',302,-808,13,0,0,-.24))],0x400)
tree=packed(cell)+group(u(cell.form_id),6,group(u(cell.form_id),8,packed(r)))
for label,typ in reversed(cell.groups):tree=group(bytes.fromhex(label),typ,tree)
(out/(ns+'_Hall.esp')).write_bytes(header(['Fallout4.esm',hall,esp.name],8,0x802)+group(b'CONT',0,packed(c))+tree)
assert len(list(records(esp)))==len(assembly)+1
