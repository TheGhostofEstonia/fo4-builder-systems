"""Stage an isolated regular ESP with new statics, test interior and placement."""
from pathlib import Path
import sys,struct,json,hashlib
HERE=Path(__file__).resolve().parent;GAME=HERE.parents[1]
sys.path.insert(0,str(GAME/'Tools/FalloutAnimationPipeline/game_test'))
from plugin_records import Record,records,packed,group,sub,zstr
STAGE=HERE/'staging';STAGE.mkdir(exist_ok=True)
TAIL=b'\0\0\0\0\x83\0\0\0'
def u(n):return struct.pack('<I',n)
def rec(sig,fid,fields,flags=0):return Record(sig.encode(),fid,flags,b''.join(sub(s,d) for s,d in fields),TAIL)
def bounds(lo,hi):return struct.pack('<6h',*lo,*hi)
def static(fid,edid,path,lo,hi):return rec('STAT',fid,[('EDID',zstr(edid)),('OBND',bounds(lo,hi)),('MODL',zstr(path)),('DNAM',struct.pack('<fIff',90,0,1,1))])
def ref(fid,edid,base,xyz,persistent=False):return rec('REFR',fid,[('EDID',zstr(edid)),('NAME',u(base)),('DATA',struct.pack('<6f',*xyz,0,0,0))],0x400 if persistent else 0)
TRACK,FLOOR,CELL,TRACKREF,FLOORREF,ARRIVAL,LIGHT1,LIGHT2,LIGHT3,LIGHT4=range(0x01000800,0x0100080A)
track=static(TRACK,'RTK_Track_StandardStraight12m',r'Static\RailwayTrackKit\SM_Track_01_StandardStraight_12m.nif',(0,-156,-44),(840,156,7))
floor=static(FLOOR,'RTK_TestFloor',r'Static\RailwayTrackKit\RTK_TestFloor.nif',(-1100,-800,-32),(1100,800,0))
# Only the light-data bytes are reused from the local test-room template. No
# source-plugin records, forms, masters or references are overridden/imported.
template=next(r for r in records(GAME/'Data/FAPAnimationLab.esp',signatures={b'CELL'}) if r.editor_id=='FAPAnimationLab')
lighting=bytearray(dict(template.subs())[b'XCLL'])
lighting[:12]=bytes((100,105,112,0,160,155,145,0,28,31,36,0))
struct.pack_into('<ff',lighting,12,10000,30000)
cell=rec('CELL',CELL,[('EDID',zstr('RTKTrackTest01')),('FULL',zstr('Railway Track Material Test')),('DATA',b'\x01\x00'),('XCLL',bytes(lighting))])
persistent=[ref(ARRIVAL,'RTK_TestArrival',0x32,(0,-280,12),True)]
temporary=[ref(TRACKREF,'RTK_TrackTest_Placed',TRACK,(-420,0,44)),ref(FLOORREF,'RTK_FloorTest_Placed',FLOOR,(0,0,0))]
for fid,xyz in [(LIGHT1,(-350,-210,280)),(LIGHT2,(350,-210,280)),(LIGHT3,(-350,210,280)),(LIGHT4,(350,210,280))]:temporary.append(ref(fid,'RTK_TestLight'+str(fid-LIGHT1+1),0x517B0,xyz))
children=group(u(CELL),6,group(u(CELL),8,b''.join(packed(r) for r in persistent))+group(u(CELL),9,b''.join(packed(r) for r in temporary)))
tree=group(b'CELL',0,group(u((CELL&0xffffff)%10),2,group(u((CELL&0xffffff)//10%10),3,packed(cell)+children)))
body=group(b'STAT',0,packed(track)+packed(floor))+tree
count=3+len(persistent)+len(temporary)
header=rec('TES4',0,[('HEDR',struct.pack('<fII',1.,count,0x80A)),('CNAM',zstr('Railway Track Kit')),('SNAM',zstr('Full-detail railway static with native DDS/BGSM and an isolated test interior.')),('MAST',zstr('Fallout4.esm')),('DATA',b'\0'*8),('INTV',u(1))])
path=STAGE/'RTK_RailwayTrackTest.esp';path.write_bytes(packed(header)+body)
rr=list(records(path));assert len(rr)==count+1
assert sum(r.signature==b'STAT' for r in rr)==2 and sum(r.signature==b'CELL' for r in rr)==1
assert all(r.form_id>>24==1 for r in rr[1:])
report={'plugin':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'masters':['Fallout4.esm'],'new_records':count,'cell_editor_id':'RTKTrackTest01','cell_form_id':f'{CELL:08X}','static_editor_id':track.editor_id,'static_form_id':f'{TRACK:08X}','track_reference':f'{TRACKREF:08X}','track_position_game_units':[-420,0,44],'coc_command':'coc RTKTrackTest01','existing_records_overridden':0,'runtime_tested':False,'creation_kit_checked':False}
(HERE/'plugin-manifest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
