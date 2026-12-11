"""Build a disposable side-by-side renderer study in MoonGarden."""
from pathlib import Path
import struct
import sys

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[1]
sys.path.insert(0,str(PROJECT/'landscape'))
from build_plugin import CELL, rec, records, zstr, packed, group, u32


def build():
    cell=next(r for r in records(PROJECT.parents[2]/'Data/MoonGarden.esp',{b'CELL'}) if r.form_id==CELL)
    base=rec(b'MSTT',0x02000800,[('EDID',zstr('MoonGardenRippleStudy')),
        ('OBND',struct.pack('<6h',-180,-80,-8,180,80,40)),
        ('MODL',zstr(r'MoonGardenQA\RippleStudy.nif')),('DATA',b'\1')],0x10000)
    placed=rec(b'REFR',0x02000801,[('EDID',zstr('MoonGardenRippleStudyRef')),
        ('NAME',u32(base.form_id)),('DATA',struct.pack('<6f',531.49,-487.30,-40.70,0,0,0))])
    fields=[('HEDR',struct.pack('<fII',1.0,3,0x802)),('CNAM',zstr('MoonGarden QA'))]
    for master in ('Fallout4.esm','MoonGarden.esp'):
        fields.extend([('MAST',zstr(master)),('DATA',bytes(8))])
    nest=group(u32(CELL),6,group(u32(CELL),9,packed(placed)))
    cells=group(b'CELL',0,group(u32((CELL&0xffffff)%10),2,group(u32(((CELL&0xffffff)//10)%10),3,packed(cell)+nest)))
    dst=HERE/'MoonGardenRippleStudy.esp'
    dst.write_bytes(packed(rec(b'TES4',0,fields))+group(b'MSTT',0,packed(base))+cells)
    assert len(list(records(dst)))==4


if __name__=='__main__':build()
