"""Build the reusable UPT asset test cell using the installed FO4 record library."""
import hashlib
import json
import math
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GAME = HERE.parents[1]
sys.path.insert(0, str(GAME / 'Tools/FalloutAnimationPipeline'))
from game_test.plugin_records import Record, records, sub, packed, group, zstr, replace_subs

SOURCE = Path('E:/000UEProjects/Truck_PostApocalyptic_2026-11-28/FalloutExport')
TAIL = b'\0\0\0\0\x83\0\0\0'
CELL = 0x01000800

def rec(sig, fid, fields, flags=0):
    return Record(sig.encode(), fid, flags, b''.join(sub(k, v) for k, v in fields), TAIL)

def i32(value):
    return struct.pack('<I', value)

def main():
    target = GAME / 'Data/000UPT_AssetTest.esp'
    if target.exists():
        raise FileExistsError('Refusing to overwrite the reusable test plugin. Edit it in CK.')
    rows = json.loads((SOURCE / 'installed_assets.json').read_text())['assets']
    manifests = [json.loads((Path(r['bundle']) / 'manifest.json').read_text()) for r in rows]
    bounds = [m['nif']['collision']['bounds'] for m in manifests]
    low = [min(b[0][i] for b in bounds) for i in range(3)]
    high = [max(b[1][i] for b in bounds) for i in range(3)]
    offset = [-(low[0]+high[0])/2, -(low[1]+high[1])/2, -low[2]]
    ids = {0x1F7A9, 0x1BF0AE, 0x491C5, 0x517B0, 0x32}
    vanilla = {r.form_id:r for r in records(GAME/'Data/Fallout4.esm', {b'CELL',b'NPC_',b'STAT',b'LIGH'}) if r.form_id in ids}
    assert set(vanilla) == ids
    cell = Record(b'CELL', CELL, 0, replace_subs(vanilla[0x1F7A9], {
        b'EDID':zstr('UPTAssetTest'), b'FULL':zstr('UPT Asset Test Hall')},
        remove=(b'XPRI', b'VISI')), TAIL)
    statics, refs, placements = [], [], []
    def place(fid, base, name, xyz, signature='REFR', flags=0):
        r = rec(signature, fid, [('EDID',zstr(name)),('NAME',i32(base)),
            ('DATA',struct.pack('<6f',*xyz,0,0,0))],flags)
        placements.append({'form':f'{fid:08X}','base':f'{base:08X}','name':name,'position':xyz,'scale':1})
        return r
    for n,(row,m,b) in enumerate(zip(rows,manifests,bounds),1):
        mesh = Path(row['mesh'])
        assert mesh.is_file() and m['nif']['verified'] and m['nif']['collision']['verified']
        relative = str(mesh.relative_to(GAME/'Data/Meshes'))
        obnd = [math.floor(x) for x in b[0]]+[math.ceil(x) for x in b[1]]
        assert all(-32768<=x<=32767 for x in obnd)
        name = 'UPTTruck'+row['asset']+'_'+row['object'].removeprefix('TR_')
        statics.append(rec('STAT',0x01001000+n,[('EDID',zstr(name)),
            ('OBND',struct.pack('<6h',*obnd)),('MODL',zstr(relative)),('DNAM',struct.pack('<4f',90,0,1,1))]))
        refs.append(place(0x01002000+n,0x01001000+n,name+'Ref',offset))
    fid = 0x01003000
    for x in (-768,-256,256,768):
        for y in (-768,-256,256,768):
            refs.append(place(fid,0x491C5,'UPTTestFloor'+str(fid&0xffff),(x,y,0)));fid+=1
    for x,y in ((-350,-350),(350,-350),(-350,350),(350,350),(0,0)):
        refs.append(place(fid,0x517B0,'UPTTestLight'+str(fid&0xffff),(x,y,350)));fid+=1
    persistent = [place(0x01000801,0x32,'UPTTestCOCMarker',(300,-500,16),flags=0x400),
                  place(0x01000802,0x1BF0AE,'UPTTestHumanScale',(180,-150,4),'ACHR',0x400)]
    children = group(i32(CELL),6,group(i32(CELL),8,b''.join(map(packed,persistent)))+
        group(i32(CELL),9,b''.join(map(packed,refs))))
    cells = group(i32((CELL&0xffffff)%10),2,group(i32((CELL&0xffffff)//10%10),3,packed(cell)+children))
    count = len(statics)+len(refs)+len(persistent)+1
    header = rec('TES4',0,[('HEDR',struct.pack('<fII',1.0,count,fid&0xffffff)),
        ('CNAM',zstr('UPT')),('SNAM',zstr('Reusable isolated asset validation hall. Truck 0001-0097 at shared origin, scale 1.')),
        ('MAST',zstr('Fallout4.esm')),('DATA',b'\0'*8),('INTV',i32(1))])
    raw = packed(header)+group(b'STAT',0,b''.join(map(packed,statics)))+group(b'CELL',0,cells)
    stage = HERE/'000UPT_AssetTest.esp';stage.write_bytes(raw)
    check=list(records(stage));assert len(check)==count+1
    assert len({r.form_id for r in check})==len(check)
    assert all(r.form_id>>24==1 for r in check[1:])
    for r in check:r.subs()
    target.write_bytes(raw)
    report={'plugin':str(target),'cell':'UPTAssetTest','coc':'coc UPTAssetTest','records':count,
        'truck_components':len(rows),'shared_offset':offset,'source_bounds': [low,high],
        'dimensions_metres':[(high[i]-low[i])/69.99125 for i in range(3)],
        'sha256':hashlib.sha256(raw).hexdigest(),'placements':placements}
    (HERE/'assembly.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!='placements'},indent=2))

if __name__=='__main__':main()
