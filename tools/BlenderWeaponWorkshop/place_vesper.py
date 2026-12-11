"""Publish the optional ExpRifle01 display beside the UPTAssetTest entrance."""
import json
import os
from pathlib import Path
import struct
import sys
import tempfile

here=Path(__file__).resolve().parent
game=here.parents[1]
sys.path.insert(0,str(game/'Tools/FalloutAnimationPipeline'))
from game_test.plugin_records import Record,group,packed,records,sub,zstr
from installation import digest,enabled_lists,transact

hall='000UPT_AssetTest.esp'
weapon='UPTW_VesperPrism.esp'
data=game/'Data'
target=data/'UPTW_VesperPrism_Hall.esp'
cell,=(r for r in records(data/hall,{b'CELL'}) if r.editor_id=='UPTAssetTest')
item,=records(data/weapon,{b'WEAP'})
key=struct.pack('<I',cell.form_id)

def placed(local,name,base,position,rotation=0):
    fields=sub('EDID',zstr(name))+sub('NAME',struct.pack('<I',base))
    fields+=sub('DATA',struct.pack('<6f',*position,0,0,rotation))
    return packed(Record(b'REFR',0x03000000|local,0x400,fields,cell.tail))

display=placed(0x800,'UPTExpRifle01DisplayTable',0xE37D5,(420,-490,0))
display+=placed(0x802,'UPTExpRifle01FieldCaseRef',0x03000803,(404,-490,56),1.57)
display+=placed(0x804,'UPTExpRifle01BenchRef',0x17B3A4,(365,-740,0))
box=next(r for r in records(data/'Fallout4.esm',{b'CONT'}) if r.form_id==0x60CB4)
contents={b'EDID':zstr('UPTExpRifle01FieldCase'),b'FULL':zstr('ExpRifle01 Field Case')}
inventory=[(0x02000000|(item.form_id&0xffffff),1),(0xC1897,90),(0x6907C,3),(0x69085,3)]
box_fields=b''
for k,v in box.subs():
    if k==b'COCT':
        box_fields+=sub(k,struct.pack('<I',len(inventory)))
        box_fields+=b''.join(sub('CNTO',struct.pack('<Ii',base,n)) for base,n in inventory)
    elif k not in (b'VMAD',b'CNTO'):
        box_fields+=sub(k,contents.get(k,v))
crate=group(b'CONT',0,packed(Record(b'CONT',0x03000803,0,box_fields,box.tail)))
children=packed(cell)+group(key,6,group(key,8,display))
for label,kind in reversed(cell.groups):
    children=group(bytes.fromhex(label),kind,children)
fields=sub('HEDR',struct.pack('<fII',1,5,0x805))+sub('CNAM',zstr('Fallout Weapon Workshop'))
for name in ('Fallout4.esm',hall,weapon):
    fields+=sub('MAST',zstr(name))+sub('DATA',bytes(8))
raw=packed(Record(b'TES4',0,0,fields,cell.tail))+crate+children
with tempfile.TemporaryDirectory() as work:
    probe=Path(work)/target.name
    probe.write_bytes(raw)
    refs=list(records(probe,{b'REFR'}))
    assert len(refs)==3 and all(r.groups[-1]==(key.hex(),8) for r in refs)
    case,=records(probe,{b'CONT'})
    assert [struct.unpack('<Ii',v) for k,v in case.subs() if k==b'CNTO']==inventory
history=here/'exports'/'vesper-hall'
if target.exists() and target.read_bytes()!=raw:
    known={f['after_sha256'] for p in history.glob('*/receipt.json')
           for f in json.loads(p.read_bytes())['files'] if Path(f['path'])==target}
    if digest(target) not in known:raise ValueError('Hall plugin was edited outside the publisher')
changes={target:raw}
local=Path(os.environ['LOCALAPPDATA'])/'Fallout4'
for path,content in enabled_lists(local,target.name,(hall,weapon)).items():
    lines=path.read_text(encoding='utf-8-sig').casefold().splitlines()
    prefix='*' if path.name.lower()=='plugins.txt' else ''
    order=[prefix+name.casefold() for name in (hall,weapon,target.name)]
    if order[-1] not in lines or any(lines.index(m)>lines.index(order[-1]) for m in order[:2]):
        changes[path]=content
changes={p:b for p,b in changes.items() if not p.exists() or p.read_bytes()!=b}
if changes:print(transact(changes,history=history,label='Place ExpRifle01 display')['receipt'])
