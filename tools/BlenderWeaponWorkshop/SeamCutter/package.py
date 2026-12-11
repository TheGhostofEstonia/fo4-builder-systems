"""Assemble the new native records and HUD using the installed workshop writers (Blender)."""
from pathlib import Path
from types import SimpleNamespace
import struct
import sys
import tempfile

here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path[:0]=[str(here),str(game/'Tools/FalloutAnimationPipeline'),str(game/'Tools/CKWorldTools')]
from game_test.plugin_records import records, Record, sub, packed, group, zstr
from fo4_weapon_workshop import publish
from quest_native_records import _script, decode_vmad

out=here/'build/Data'
base=game/'Data/Fallout4.esm'
name='UPTW_M7SeamCutter'
hall='000UPT_AssetTest.esp'
u32=lambda n:struct.pack('<I',n)
def payload(fields):
    return b''.join(sub(k,v) for k,v in fields)
def clone(r,fid,overrides,omit=()):
    return Record(r.signature,fid,r.flags,payload((k,overrides.get(k,v)) for k,v in r.subs() if k not in omit),r.tail)

def header(tail,masters,count,next_id):
    fields=[('HEDR',struct.pack('<fII',1,count,next_id)),('CNAM',zstr('UPT Weapon Workshop'))]
    for master in masters:
        fields.extend([('MAST',zstr(master)),('DATA',bytes(8))])
    return packed(Record(b'TES4',0,0,payload(fields),tail))

wanted={0x9983B,0x91FB5,0x12ECED,0xDD4B6,0x60CB4}
donors={r.form_id:r for r in records(base,{b'WEAP',b'OMOD',b'PROJ',b'CONT'}) if r.form_id in wanted}
barrel,receiver=donors[0x91FB5],donors[0x12ECED]
loose_id,=struct.unpack('<I',dict(receiver.subs())[b'LNAM'])
loose=next(r for r in records(base,{b'MISC'}) if r.form_id==loose_id)
cfg=SimpleNamespace(title='M-7 Seam Cutter',weight=8.5,value=285,damage=8,auto_rpm=540,semi_rpm=180)
raw=publish.weapon_plugin(donors[0x9983B],cfg,name,None,[r'Weapons\M7SeamCutter\Cutter.nif'],barrel,None,receiver,loose)
with tempfile.TemporaryDirectory() as work:
    p=Path(work)/'base.esp'
    p.write_bytes(raw)
    exported={r.form_id:r for r in records(p)}
item=exported[0x01000800]
template=bytearray(dict(item.subs())[b'OBTS'])
for i in range(18,len(template),7):
    if template[i:i+4]==u32(0x01000809):
        template[i:i+4]=u32(0x0100080A)
assert u32(0x0100080A) in template
# The gun record supplies the grip and draw animations. It launches zero projectiles.
stats=bytearray(dict(item.subs())[b'DNAM'])
struct.pack_into('<I',stats,0,0)
flags,=struct.unpack_from('<I',stats,48)
struct.pack_into('<IH',stats,48,flags & ~0x18000,0)
fire=bytearray(dict(item.subs())[b'FNAM'])
fire[28]=0
struct.pack_into('<I',fire,29,0)
item=clone(item,item.form_id,{b'OBTS':template,b'DNAM':stats,b'FNAM':fire,b'DAMA':struct.pack('<II',0x60A81,0)},(b'LNAM',))
emitter=exported[0x01000802]
emitter=clone(emitter,emitter.form_id,{b'FULL':zstr('Sealed cutting head')},(b'LNAM',))
drive=exported[0x01000809]
drive=clone(drive,0x0100080A,{b'EDID':zstr('M7ThermalSupply'),b'FULL':zstr('M-7 thermal supply')},(b'LNAM',))
tail=item.tail
qfid=0x01000810
props=[dict(name='Cutter',form=item.form_id),dict(name='CellAmmo',form=0xC1897)]
binding=struct.pack('<HHHBH',6,2,0,3,0)+b'\0\0'+struct.pack('<HHhIHHH',1,0,0,qfid,6,2,1)+_script('M7ThermalController',props)
decode_vmad(binding)
quest=Record(b'QUST',qfid,0,payload([('EDID',zstr('M7ThermalSystem')),('VMAD',binding),('FULL',zstr('M-7 Thermal Control')),
    ('DNAM',struct.pack('<HBBfB3x',1,30,0,0.,0)),('NEXT',b''),('ANAM',u32(1)),('ALST',u32(0)),('ALID',zstr('Operator')),
    ('FNAM',u32(0)),('ALFR',u32(0x14)),('ALED',b'')]),tail)
recipe=exported[0x01000801]
fx=Record(b'ACTI',0x01000812,0,payload([('EDID',zstr('M7PersistentStream')),
    ('OBND',struct.pack('<6h',-12,-3,-5,12,520,5)),('MODL',zstr(r'Weapons\M7SeamCutter\Stream.nif')),('FNAM',bytes(2))]),tail)
minerals=('Copper','Lead','Aluminum')
rocks=[]
for i,kind in enumerate(minerals):
    rocks.append(Record(b'STAT',0x01000820+i,0,payload([
        ('EDID',zstr('M7'+kind+'Deposit')),('OBND',struct.pack('<6h',-48,-57,-51,112,63,40)),
        ('MODL',zstr(r'Weapons\M7SeamCutter'+'\\'+kind+'Deposit.nif'))]),tail))
chunks=[]
ores=[]
smelting=[]
orders=[]
bench_keyword=0x01000850
category=0x01000851
for i,kind in enumerate(minerals):
    ore_id=0x01000840+i
    chunk_model=zstr(r'Weapons\M7SeamCutter'+'\\'+kind+'Chunk.nif')
    bounds=struct.pack('<6h',-11,-8,-6,11,8,7)
    ores.append(Record(b'MISC',ore_id,0,payload([
        ('EDID',zstr('M7Raw'+kind+'Ore')),('OBND',bounds),('FULL',zstr('Raw '+kind+' Ore')),
        ('MODL',chunk_model),('DATA',struct.pack('<If',1,0.5))]),tail))
    order_id=0x01000880+i
    orders.append(Record(b'MISC',order_id,0,payload([
        ('EDID',zstr('M7'+kind+'Casting')),('OBND',bounds),('FULL',zstr(kind+' Casting')),
        ('MODL',zstr(r'SetDressing\Quest\MS07\CopperBar01.nif' if kind=='Copper' else
                     r'Props\Component\Component_Lead.nif')),('DATA',struct.pack('<If',0,0))]),tail))
    smelting.append(Record(b'COBJ',0x01000860+i,0,payload([
        ('EDID',zstr('M7Refine'+kind)),('FVPA',struct.pack('<II',ore_id,1)),
        ('CNAM',u32(order_id)),('BNAM',u32(bench_keyword)),('FNAM',u32(category)),('INTV',u32(1))]),tail))
    script=struct.pack('<HHH',6,2,1)+_script('M7OreChunk',[dict(name='Material',form=ore_id)])
    chunks.append(Record(b'ACTI',0x01000830+i,0,payload([
        ('EDID',zstr('M7'+kind+'Chunk')),('VMAD',script),('OBND',bounds),
        ('FULL',zstr(kind+' Ore Chunk')),('MODL',chunk_model),
        ('RNAM',zstr('Take')),('FNAM',bytes(2))]),tail))
stove=next(r for r in records(base,{b'FURN'}) if r.editor_id=='WorkbenchCookingStove')
keywords=[k for k, in struct.iter_unpack('<I',dict(stove.subs())[b'KWDA'])]
cooking=0x102152
assert keywords.count(cooking)==1
keys=[Record(b'KYWD',bench_keyword,0,payload([('EDID',zstr('M7WorkbenchSmelting')),
    ('CNAM',u32(0xffffff)),('TNAM',u32(0))]),tail),
    Record(b'KYWD',category,0,payload([('EDID',zstr('M7RecipeSmelting')),('CNAM',u32(0xffffff)),
    ('TNAM',u32(9)),('FULL',zstr('Refine Ore'))]),tail)]
alloy_category=0x01000894
keys.append(Record(b'KYWD',alloy_category,0,payload([('EDID',zstr('M7RecipeAlloys')),
    ('CNAM',u32(0xffffff)),('TNAM',u32(9)),('FULL',zstr('Smelt Alloys'))]),tail))
alloy_bounds=struct.pack('<6h',-4,-14,0,4,14,5)
alloy_model=zstr(r'Weapons\M7SeamCutter\AluminumBronze.nif')
def alloy_item(fid,editor,title,value,weight):
    return Record(b'MISC',fid,0,payload([('EDID',zstr(editor)),('OBND',alloy_bounds),
        ('FULL',zstr(title)),('MODL',alloy_model),('DATA',struct.pack('<If',value,weight))]),tail)
bronze=alloy_item(0x01000890,'M7AluminumBronzeIngot','Aluminum Bronze Ingot',8,.2)
order=alloy_item(0x01000891,'M7AluminumBronzeCasting','Aluminum Bronze Casting',0,0.)
orders.append(order)
smelting.append(Record(b'COBJ',0x01000893,0,payload([('EDID',zstr('M7CastAluminumBronze')),
    ('FVPA',struct.pack('<4I',0x6907C,1,0x6907A,1)),('CNAM',u32(order.form_id)),
    ('BNAM',u32(bench_keyword)),('FNAM',u32(alloy_category)),('INTV',u32(1))]),tail))
sys.path.insert(0,str(game/'Tools/BlenderEffectWorkshop/fo4_effect_workshop'))
from cue import bindings
smelt_fx=[]
for i,stage in enumerate((*minerals,'Heat','Sparks','Pour')):
    model='Smelt'+stage
    bounds=((-12,-12,-12,12,12,12) if stage in minerals else
            (-60,-60,-35,60,60,70) if stage=='Sparks' else (-18,0,45,65,90,135))
    smelt_fx.append(Record(b'MSTT',0x01000870+i,0,payload([
        ('EDID',zstr('M7'+model)),('OBND',struct.pack('<6h',*bounds)),
        ('MODL',zstr('Weapons\\M7SeamCutter\\'+model+'.nif')),('DATA',b'\x01')]),tail))
ids=[r.form_id for r in smelt_fx]
bronze_charge=Record(b'MSTT',0x01000892,0,payload([('EDID',zstr('M7SmeltAluminumBronze')),
    ('OBND',alloy_bounds),('MODL',zstr(r'Weapons\M7SeamCutter\SmeltAluminumBronze.nif')),('DATA',b'\x01')]),tail)
smelt_fx.append(bronze_charge)
def form_list(fid,editor,items):
    return Record(b'FLST',fid,0,payload([('EDID',zstr(editor))]+[('LNAM',u32(item)) for item in items]),tail)
# Queue indices are saved on each station. Always append new casting types.
catalog=[form_list(0x01000895,'M7CastingOrders',[r.form_id for r in orders]),
         form_list(0x01000896,'M7CastingCharges',[*ids[:3],bronze_charge.form_id]),
         form_list(0x01000897,'M7CastingProducts',[0x6907C,0xAEC63,0x6907A,bronze.form_id])]
timeline=bindings([('Effects',11,ids[3:]),('Starts',14,[0,.8,3.8]),('Durations',14,[7.8,4.7,4])],
    script_name='M7SmelterCue')
original=dict(stove.subs())[b'VMAD']
assert original[:6]==timeline[:6]==struct.pack('<3H',6,2,1)
smelter=clone(stove,0x01000852,{b'EDID':zstr('M7OreSmelter'),b'FULL':zstr('Ore Smelter'),
    b'MODL':zstr(r'Weapons\M7SeamCutter\SmelterStove.nif'),
    b'VMAD':struct.pack('<3H',6,2,2)+original[6:]+timeline[6:],
    b'KWDA':b''.join(u32(bench_keyword if k==cooking else k) for k in keywords)},(b'MODT',))
# Native FO4 membrane shader. Its warm fill and edge fade on the physical bar.
glow=bytearray(157)
struct.pack_into('<III4B9f',glow,0,5,1,3,255,162,43,0, .04,.2,2.1,0,0,1,0,0,1)
struct.pack_into('<4B8fI4fI',glow,52,255,67,8,0, .04,.2,2.1,0,0,1,1,.65,2,0,10,255,0,0)
struct.pack_into('<4B4BB6fI2f',glow,112,255,92,16,0,125,24,4,0,4,2,1,.3,0,.4,1,8,1,1)
cooling=Record(b'EFSH',0x01000883,0,payload([('EDID',zstr('M7CoolingMetal')),
    ('ICON',zstr(r'Effects\Embers_d.dds')),('NAM7',zstr('')),('NAM8',zstr('')),('DATA',b''),('DNAM',glow)]),tail)
# The cooling jacket replaces the sealed cutting head. Both retain identical beam operations.
marker=Record(b'KYWD',0x010008A0,0,payload([('EDID',zstr('M7HasBronzeCoolingJacket')),
    ('CNAM',u32(0xffffff)),('TNAM',u32(0))]),tail)
head,ops=publish.mod_operations(emitter)
# OMOD FormID operation 2 adds an entry to the weapon instance's keyword list.
add_keyword=struct.pack('<6I',4,2,31,marker.form_id,0,0)
stock_loose=clone(loose,0x010008A2,{b'EDID':zstr('miscmod_M7SealedHead'),b'FULL':zstr('M-7 Sealed Cutting Head')})
jacket_loose=clone(loose,0x010008A3,{b'EDID':zstr('miscmod_M7BronzeCoolingJacket'),b'FULL':zstr('M-7 Aluminum Bronze Cooling Jacket')})
def cutting_head(fid,changes,loose_item,description):
    changes[b'MNAM']=u32(0x01000808)
    fields=[(k,changes.get(k,v)) for k,v in emitter.subs() if k!=b'MODT']
    fields.insert(2,(b'DESC',zstr(description)))
    fields.append((b'LNAM',u32(loose_item.form_id)))
    return Record(b'OMOD',fid,emitter.flags,payload(fields),tail)
jacket=cutting_head(0x010008A1,{b'EDID':zstr('M7BronzeCoolingJacket'),
    b'FULL':zstr('Aluminum Bronze Cooling Jacket'),b'MODL':zstr(r'Weapons\M7SeamCutter\CutterBronzeJacket.nif'),
    b'DATA':publish.encode_operations(head,[*ops,add_keyword])},jacket_loose,
    'Bronze radiator fins slow heat buildup during sustained cutting.')
emitter=cutting_head(emitter.form_id,{},stock_loose,'Standard sealed head with the original heat capacity.')
def bench_recipe(fid,editor,mod,ingredients):
    fields=[('EDID',zstr(editor))]
    if ingredients:
        fields.append(('FVPA',b''.join(struct.pack('<II',kind,qty) for kind,qty in ingredients)))
    fields.extend([('CNAM',u32(mod.form_id)),('INTV',struct.pack('<H',1))])
    return Record(b'COBJ',fid,0,payload(fields),tail)
jacket_recipe=bench_recipe(0x010008A4,'co_M7BronzeCoolingJacket',jacket,[(bronze.form_id,1)])
stock_recipe=bench_recipe(0x010008A5,'co_M7SealedHead',emitter,[])
groups=[[exported[0x01000808],*keys,marker],[fx,*chunks],[*ores,*orders,bronze,stock_loose,jacket_loose],rocks,smelt_fx,[smelter],[item],[recipe,*smelting,jacket_recipe,stock_recipe],[quest],[emitter,drive,jacket],[cooling],catalog]
esp=header(tail,['Fallout4.esm'],sum(map(len,groups)),0x8A6)
for rows in groups:
    assert all(r.signature==rows[0].signature for r in rows)
    esp+=group(rows[0].signature,0,b''.join(map(packed,rows)))
(out/(name+'.esp')).write_bytes(esp)
(out/'Seq').mkdir(exist_ok=True)
(out/'Seq'/(name+'.seq')).write_bytes(u32(qfid))

cell=next(r for r in records(game/'Data'/hall,{b'CELL'}) if r.editor_id=='UPTAssetTest')
key=u32(cell.form_id)
box=donors[0x60CB4]
box_fields=[]
for k,v in box.subs():
    if k==b'COCT':
        box_fields.extend([('COCT',u32(1)),('CNTO',struct.pack('<Ii',0x02000800,1))])
    elif k not in (b'VMAD',b'CNTO'):
        box_fields.append((k,{b'EDID':zstr('M7ToolChest'),b'FULL':zstr('Mine Survey Tool Chest')}.get(k,v)))
crate=Record(b'CONT',0x03000800,0,payload(box_fields),tail)
ref=Record(b'REFR',0x03000801,0x400,payload([('EDID',zstr('M7ToolChestRef')),('NAME',u32(crate.form_id)),
    ('DATA',struct.pack('<6f',175,-500,7,0,0,1.57))]),tail)
placed=[ref]
for i,(kind,x) in enumerate(zip(minerals,(280,40,-195))):
    placed.append(Record(b'REFR',0x03000810+i,0x400,payload([
        ('EDID',zstr('M7'+kind+'DepositRef')),('NAME',u32(0x02000820+i)),
        ('XSCL',struct.pack('<f',1.25)),('DATA',struct.pack('<6f',x,-1020,28,0,0,i*.7))]),tail))
placed.append(Record(b'REFR',0x03000813,0x400,payload([('EDID',zstr('M7OreSmelterRef')),
    ('NAME',u32(0x02000852)),('DATA',struct.pack('<6f',-435,-1050,8,0,0,3.141593))]),tail))
children=packed(cell)+group(key,6,group(key,8,b''.join(map(packed,placed))))
for label,kind in reversed(cell.groups):children=group(bytes.fromhex(label),kind,children)
hall_path=out/(name+'_Hall.esp')
hall_path.write_bytes(header(tail,['Fallout4.esm',hall,name+'.esp'],2+len(placed),0x814)+group(b'CONT',0,packed(crate))+children)
assert len(list(records(out/(name+'.esp'))))==1+sum(map(len,groups))
assert len(list(records(hall_path,{b'REFR'})))==len(placed)
print('Packaged M-7, ore deposits, physical chunks, raw ore and smelting station.')

