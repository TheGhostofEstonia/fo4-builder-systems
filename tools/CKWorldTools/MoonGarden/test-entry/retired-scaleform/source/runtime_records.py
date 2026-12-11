"""Player alias keeps screen petals cell-local and drives the two persistent dial hands."""
import struct
from pathlib import Path
from game_test.plugin_records import Record, sub, zstr
from quest_native_records import _script, decode_vmad

def extend(records_by_group, persistent_refs, temporary_refs, cell_fields):
    quest = 0x01000A7E
    def u32(value):
        return struct.pack('<I', value)
    props = [dict(name='Garden', form=0x01000800), dict(name='MinuteHand', form=0x01000923),
             dict(name='HourHand', form=0x01000924)]
    binding = (struct.pack('<HHHBH',6,2,0,3,0) + bytes(2)
               + struct.pack('<HHhIHHH',1,0,0,quest,6,2,1) + _script('MoonGardenKeeper',props))
    decode_vmad(binding)
    fields = [('EDID',zstr('MoonGardenTimekeeper')), ('VMAD',binding), ('FULL',zstr('Moon Garden')),
              ('DNAM',struct.pack('<HBBfB3x',1,30,0,0.,0)), ('NEXT',b''), ('ANAM',u32(1)),
              ('ALST',u32(0)), ('ALID',zstr('Visitor')), ('FNAM',u32(0)), ('ALFR',u32(0x14)), ('ALED',b'')]
    records_by_group.setdefault(b'QUST',[]).append(Record(b'QUST',quest,0,b''.join(sub(k,v) for k,v in fields),struct.pack('<IHH',0,131,0)))
    seq=Path(__file__).resolve().parent/'stage/Data/Seq/MoonGarden.seq'
    seq.parent.mkdir(parents=True,exist_ok=True)
    seq.write_bytes(u32(quest))

