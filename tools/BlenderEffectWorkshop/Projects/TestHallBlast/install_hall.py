"""Install the burst station and expand the existing hall, preserving its FormIDs."""
from collections import Counter, defaultdict
from pathlib import Path
import math
import hashlib
import re
import struct
import sys
import tempfile

here = Path(__file__).resolve().parent
game = here.parents[3]
data = game/'Data'
stage = here/'Build/Data'
sys.path[:0] = [str(game/'Tools/FalloutAnimationPipeline'), str(here.parent/'TestHallFalls')]
from game_test.plugin_records import Record, records, packed, group, replace_subs, sub, zstr
from installation import transact
from train_runtime import vmad, decode_vmad
import place_falls

plugin = data/'000UPT_AssetTest.esp'
old = plugin.read_bytes()
prior = list(records(plugin))
header = prior[0]
by_name = {r.editor_id:r for r in prior if r.editor_id}
by_id = {r.form_id:r for r in prior}
assert len(by_id) == len(prior)
assert [v for k,v in header.subs() if k == b'MAST'] == [b'Fallout4.esm\0']
version, count, next_id = struct.unpack('<fII',dict(header.subs())[b'HEDR'])
assert count == len(prior)-1
cell = by_name['UPTAssetTest']
temporary = by_name['UPTTestSplitLogFireRef'].groups
persistent = by_name['UPTTestCOCMarker'].groups
assert temporary[-1] == (struct.pack('<I',cell.form_id).hex(),9)
assert persistent[-1] == (struct.pack('<I',cell.form_id).hex(),8)

FLOOR, WALL, LIGHT, PAD = 0x491c5,0x84674,0x517b0,0x1064
needed = {FLOOR,WALL,LIGHT,PAD,0x65f71,0x3b,0x1f8c5,*place_falls.vanilla}
vanilla = {r.form_id:r for r in records(data/'Fallout4.esm',
           {b'STAT',b'MSTT',b'LIGH',b'ACTI',b'EXPL'}) if r.form_id in needed}
assert needed == vanilla.keys()
additions = defaultdict(list)
expected = {}
replacements = {}

def register(sig, name, fields, path=None, flags=0):
    global next_id
    if path is None:
        path = ((sig.hex(),0),)
    existing = by_name.get(name)
    if existing:
        fid = existing.form_id
    else:
        fid = 0x01000000 | next_id
        assert fid not in by_id and fid not in expected
        next_id += 1
    rec = Record(sig,fid,flags,sub('EDID',zstr(name))+fields,cell.tail,path)
    if existing:
        assert existing.groups == path and packed(existing) == packed(rec), name
    else:
        additions[path].append(rec)
    expected[fid] = rec
    return fid

def place(name, base, xyz, angles=(0,0,0), scale=1, persist=False):
    fields = sub('NAME',struct.pack('<I',base))
    if scale != 1:
        fields += sub('XSCL',struct.pack('<f',scale))
    fields += sub('DATA',struct.pack('<6f',*xyz,*angles))
    return register(b'REFR',name,fields,persistent if persist else temporary,0x400 if persist else 0)

def position(r):
    return struct.unpack('<6f',dict(r.subs())[b'DATA'])

# Move the four existing references together, including the original pool and wall.
for name, base, xyz, scale in place_falls.placements:
    ref = by_name[name]
    fields = dict(ref.subs())
    assert struct.unpack('<I',fields[b'NAME'])[0] == (base or by_name['UPTFX_TestHallFalls_Spillway'].form_id)
    assert fields[b'XSCL'] == struct.pack('<f',scale) if scale != 1 else b'XSCL' not in fields
    payload = replace_subs(ref,{b'DATA':struct.pack('<6f',*xyz,*position(ref)[3:])})
    moved = Record(ref.signature,ref.form_id,ref.flags,payload,ref.tail,ref.groups)
    if ref.payload != payload:
        replacements[ref.form_id] = moved
    expected[ref.form_id] = moved

# Fill a single 8 by 10 grid, retaining every previously placed floor tile.
xs = range(-1792,2048,512)
ys = range(-1792,3072,512)
occupied = Counter(position(r)[:3] for r in prior if r.signature == b'REFR'
                   and dict(r.subs())[b'NAME'] == struct.pack('<I',FLOOR)
                   and abs(position(r)[2]) < 1)
grid = {(x,y,0) for x in xs for y in ys}
assert set(occupied) <= grid and all(n == 1 for n in occupied.values())
for i,x in enumerate(xs):
    for j,y in enumerate(ys):
        if (x,y,0) not in occupied:
            place(f'UPTFXHallFloor{i}_{j}',FLOOR,(x,y,0))

# Each solid, two-sided wall spans 1024 units at 4x. Centering it on
# the edge overlaps the floor and ceiling by half its thickness.
for tier,z in enumerate((0,1024)):
    for i,x in enumerate(range(-1536,2048,1024)):
        place(f'UPTFXHallNorth{tier}_{i}',WALL,(x,3072,z),scale=4)
        place(f'UPTFXHallSouth{tier}_{i}',WALL,(x,-2048,z),(0,0,math.pi),4)
    for j,y in enumerate(range(-1536,3072,1024)):
        place(f'UPTFXHallEast{tier}_{j}',WALL,(2048,y,z),(0,0,math.pi/2),4)
        place(f'UPTFXHallWest{tier}_{j}',WALL,(-2048,y,z),(0,0,-math.pi/2),4)
for i,x in enumerate(range(-1536,2048,1024)):
    for j,y in enumerate(range(-1536,3072,1024)):
        place(f'UPTFXHallCeiling{i}_{j}',FLOOR,(x,y,2046),(math.pi,0,0),2)
for i,xyz in enumerate([(-900,-680,340),(1400,-1280,340),(-1360,-1450,380),
                        (250,-1500,380),(1500,450,380),(-1480,2180,380),(1420,2250,380)]):
    place(f'UPTFXHallBayLight{i}',LIGHT,xyz)

exported, = records(stage/'UPTFX_TestHallBlast.esp',{b'EXPL'})
fx = dict(exported.subs())
# Copy the donor's light and sounds. All damage, impulse and spawned forms stay zero.
effect_data = bytearray(fx[b'DATA'])
assert effect_data in (bytes(84),bytes(36)+struct.pack('<f',256)+bytes(44))
effect_data[:12] = dict(vanilla[0x1f8c5].subs())[b'DATA'][:12]
burst = register(b'EXPL',exported.editor_id,sub('OBND',fx[b'OBND'])+sub('MODL',fx[b'MODL'])+sub('DATA',effect_data))
target_xyz = (-900,-680,25)
marker = place('UPTTestBurstTarget',0x3b,target_xyz,persist=True)
place('UPTTestBurstPad',PAD,(-900,-680,-9))
button_script = 'UPTTestBurstButton'
bindings = vmad([(button_script,[('Burst','object',burst),('TargetMarker','object',marker)])])
button = dict(vanilla[0x65f71].subs())
act = register(b'ACTI','UPTTestBurstConsole',
               sub('VMAD',bindings)+sub('OBND',button[b'OBND'])+sub('FULL',zstr('Explosion Test Button'))+
               sub('MODL',button[b'MODL'])+sub('MODT',button[b'MODT'])+sub('PNAM',button[b'PNAM'])+
               sub('ATTX',zstr('Trigger'))+sub('FNAM',bytes(2)))
place('UPTTestBurstConsoleRef',act,(195,-358,0),(0,0,-math.pi/2),persist=True)

# Insert new top-level record types ahead of CELL without reserializing old records.
present = {r.groups[0] for r in prior[1:]}
new_top = {}
for path in list(additions):
    if len(path)==1 and path[0] not in present:
        new_top[bytes.fromhex(path[0][0])] = b''.join(map(packed,additions.pop(path)))
added = len(set(expected)-set(by_id))
if added:
    replacements[0] = Record(b'TES4',0,header.flags,replace_subs(header,{
        b'HEDR':struct.pack('<fII',version,count+added,next_id)}),header.tail)

def rewrite(start, end, parents=()):
    chunks = []
    while start < end:
        sig, size = struct.unpack_from('<4sI',old,start)
        if sig == b'GRUP':
            label, kind = struct.unpack_from('<4si',old,start+8)
            path = parents+((label.hex(),kind),)
            if not parents and label==b'STAT' and b'ACTI' in new_top:
                chunks.append(group(b'ACTI',0,new_top.pop(b'ACTI')))
            if not parents and label==b'CELL' and b'EXPL' in new_top:
                chunks.append(group(b'EXPL',0,new_top.pop(b'EXPL')))
            content = rewrite(start+24,start+size,path)
            content += b''.join(map(packed,additions.pop(path,[])))
            chunks.append(b'GRUP'+struct.pack('<I',24+len(content))+old[start+8:start+24]+content)
            start += size
        else:
            fid, = struct.unpack_from('<I',old,start+12)
            chunks.append(packed(replacements[fid]) if fid in replacements else old[start:start+24+size])
            start += 24+size
    assert start == end
    return b''.join(chunks)

result = rewrite(0,len(old))
assert not new_top and not additions
def verify(path):
    rs = list(records(path))
    lookup = {r.form_id:r for r in rs}
    assert len(rs)==len(lookup)==count+added+1
    assert set(lookup)==set(by_id)|set(expected)
    for fid in lookup:
        want = expected.get(fid) or replacements.get(fid) or by_id[fid]
        got = lookup[fid]
        assert packed(got)==packed(want) and got.groups==want.groups
    assert struct.unpack('<fII',dict(rs[0].subs())[b'HEDR'])==(version,count+added,next_id)
    floors = Counter(position(r)[:3] for r in rs if r.signature==b'REFR' and
                     dict(r.subs())[b'NAME']==struct.pack('<I',FLOOR) and position(r)[2]==0)
    assert floors == Counter(grid)
    assert decode_vmad(dict(lookup[act].subs())[b'VMAD'])==decode_vmad(bindings)
with tempfile.TemporaryDirectory() as tmp:
    test = Path(tmp)/plugin.name
    test.write_bytes(result)
    verify(test)

model = Path('Meshes')/fx[b'MODL'][:-1].decode()
mesh = (stage/model).read_bytes()
atlases = set(re.findall(rb'Textures\\UPTFX\\[0-9a-f]{64}\.dds',mesh))
assert len(atlases) == 2
source = here/(button_script+'.psc')
pex = (here/'Build/Papyrus'/(button_script+'.pex')).read_bytes()
assert pex[:4]==bytes.fromhex('dec057fa') and all(s in pex for s in (b'OnActivate',b'PlaceAtMe',b'Cycling',b'TargetMarker'))
changes = {data/model:mesh,data/'Scripts/Source/User'/source.name:source.read_bytes(),
           data/'Scripts'/(button_script+'.pex'):pex,plugin:result}
for raw in atlases:
    asset = Path(raw.decode())
    bits = (stage/asset).read_bytes()
    assert hashlib.sha256(bits).hexdigest()==asset.stem
    changes[data/asset]=bits
assert plugin.read_bytes()==old
changes = {p:v for p,v in changes.items() if not p.exists() or p.read_bytes()!=v}
if changes:
    print(transact(changes,history=here/'install-history',label='Test hall burst station and expanded enclosure')['receipt'])
verify(plugin)
print('Verified',len(grid),'floor tiles;',hex(burst),hex(marker),hex(act),'new records',added)
