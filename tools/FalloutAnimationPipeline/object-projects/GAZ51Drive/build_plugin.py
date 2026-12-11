"""Build a standalone Sanctuary truck and a driver seat using the Workshop record writer."""
from pathlib import Path
import struct,sys
ROOT=Path(__file__).resolve().parent
GAME=ROOT.parents[3]
sys.path.insert(0,str(GAME/'Tools/CKWorldTools'))
from quest_native_records import Record,TAIL,sub,zstr,packed,group,records,_script
from quest_contacts import placed_reference
u=lambda i:struct.pack('<I',i)
def record(sig,local,fields):
    return Record(sig,0x01000000|local,0,b''.join(sub(k,v) for k,v in fields),TAIL)
master=GAME/'Data/Fallout4.esm'
anchor=310906
found={r.form_id:r for r in records(master,{b'FURN',b'REFR',b'WRLD',b'CELL'}) if r.form_id in (anchor,0x23f950) or r.signature==b'WRLD' or r.signature==b'CELL' and r.flags&0x400}
def placement(base,num,name,offset=(650,40,10),yaw=0):
    return placed_reference(dict(anchor=anchor,offset=list(offset),yaw=yaw),base,num,name,b'REFR',found)
world,truck,pos,_=placement(0x01000800,0x01000801,'UPTGAZ51DriveRef')
_,seat,_,_=placement(0x01000802,0x01000803,'UPTGAZ51DriverSeatRef',(680.096,56.798,56.894),180)
box=struct.pack('<6h',-93,-198,0,93,232,152)
base=record(b'MSTT',0x800,[(b'EDID',zstr('UPTGAZ51Drive')),(b'VMAD',struct.pack('<3H',6,2,1)+_script('UPTGAZ51Board',[dict(name='DriverSeat',form=seat.form_id)])),(b'OBND',box),(b'FULL',zstr('GAZ-51 - driver door')),(b'MODL',zstr(r'000UPT\GAZ51Drive\GAZ51Drive.nif')),(b'DATA',b'\0')])
fields=[(b'EDID',zstr('UPTGAZ51DriverSeat')),(b'VMAD',struct.pack('<3H',6,2,1)+_script('UPTGAZ51Seat',[])),(b'OBND',box),(b'FULL',zstr('Drive the GAZ-51')),(b'MODL',zstr(r'000UPT\GAZ51Drive\GAZ51Seat.nif'))]
fields+= [(k,v) for k,v in found[0x23f950].subs() if k in (b'KSIZ',b'KWDA',b'PNAM',b'FNAM',b'MNAM',b'WBDT',b'SNAM')]
chair=record(b'FURN',0x802,fields)
entry=record(b'IDLE',0x804,[(b'EDID',zstr('UPTGAZ51ClimbIntoCab')),
    (b'DNAM',zstr(r'Actors\Character\Behaviors\RaiderRootBehavior.hkx')),
    (b'ENAM',zstr('dyn_ActivationLoop')),(b'ANAM',bytes(8)),(b'DATA',bytes.fromhex('ffff01000000')),
    (b'GNAM',zstr(r'Actors\Character\Animations\GAZ51Drive\GAZ51Entry.hkx'))])
wid,cid=world
w=Record(b'WRLD',wid,0x4000,sub('EDID',zstr(found[wid].editor_id)),TAIL)
refs=group(u(cid),8,packed(truck)+packed(seat))
worlds=group(b'WRLD',0,packed(w)+group(u(wid),1,packed(found[cid])+group(u(cid),6,refs)))
header=Record(b'TES4',0,0,sub('HEDR',struct.pack('<fII',1.0,7,0x805))+sub('CNAM',zstr('UPT Vehicle Workshop'))+sub('MAST',zstr('Fallout4.esm'))+sub('DATA',bytes(8)),TAIL)
dest=ROOT/'Data/UPTGAZ51Drive.esp'
dest.write_bytes(packed(header)+group(b'MSTT',0,packed(base))+group(b'FURN',0,packed(chair))+group(b'IDLE',0,packed(entry))+worlds)
assert any(r.editor_id=='UPTGAZ51DriveRef' for r in records(dest,{b'REFR'}))
print(dest,pos,hex(wid),hex(cid))
