"""Append the howitzer assembly while preserving every existing test-cell record."""
import hashlib,json,math,os,struct,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;GAME=HERE.parents[1]
sys.path.insert(0,str(GAME/'Tools/FalloutAnimationPipeline'))
from game_test.plugin_records import Record,records,sub,packed,replace_subs,zstr
EXPORT=Path('E:/000UEProjects/Truck_PostApocalyptic_2026-11-28/HowitzerTruck/FalloutExport')
TAIL=b'\0\0\0\0\x83\0\0\0'
def rec(sig,fid,fields):return Record(sig.encode(),fid,0,b''.join(sub(k,v) for k,v in fields),TAIL)
def i32(n):return struct.pack('<I',n)
def sha(data):return hashlib.sha256(data).hexdigest()
def main():
 target=GAME/'Data/000UPT_AssetTest.esp';original=target.read_bytes();prior=list(records(target))
 assert not any(r.editor_id.startswith('UPTHowitzer') for r in prior),'Howitzer assembly already exists'
 header=prior[0];assert header.signature==b'TES4'
 assert [d.rstrip(b'\0') for s,d in header.subs() if s==b'MAST']==[b'Fallout4.esm']
 cell=next(r for r in prior if r.signature==b'CELL' and r.editor_id=='UPTAssetTest')
 assert not any(s in {b'VISI',b'XPRI'} for s,d in cell.subs()),'Cell now has visibility data; regenerate through CK'
 installed=json.loads((EXPORT/'installed_assets.json').read_text());new=installed['assets']
 shared=json.loads((EXPORT/'shared_geometry_audit.json').read_text())
 assert installed['installed_hashes_verified'] and len(new)==13 and all(r['matches'] for r in shared)
 statics={dict(r.subs())[b'MODL'].rstrip(b'\0').decode().replace('/','\\').lower():r for r in prior if r.signature==b'STAT'}
 frame=statics['000upt\\0001\\0001.nif']
 frame_ref=next(r for r in prior if r.signature==b'REFR' and dict(r.subs()).get(b'NAME')==i32(frame.form_id))
 pose=struct.unpack('<6f',dict(frame_ref.subs())[b'DATA']);assert all(abs(v)<1e-7 for v in pose[3:])
 offset=[pose[0],pose[1]+2100,pose[2]]
 version,oldcount,nextid=struct.unpack('<fII',dict(header.subs())[b'HEDR'])
 cursor=max(nextid,max(r.form_id&0xffffff for r in prior)+1)
 def fresh():
  nonlocal cursor
  fid=0x01000000|cursor;cursor+=1;return fid
 new_stats=[];new_refs=[];placements=[];mapping={}
 audit={r['asset']:r for r in installed['audit']}
 # The new bay must fit the extended floor and remain beyond the existing row.
 for row in audit.values():
  low,high=row['bounds']
  assert -512<=low[0]+offset[0] and high[0]+offset[0]<=512
  assert 1536<=low[1]+offset[1] and high[1]+offset[1]<=2560
 for row in new:
  number=row['asset'];path=Path(row['mesh']);assert path.is_file()
  relative=str(path.relative_to(GAME/'Data/Meshes'))
  assert relative.lower() not in statics
  low,high=audit[number]['bounds'];bounds=[math.floor(v) for v in low]+[math.ceil(v) for v in high]
  assert all(-32768<=v<=32767 for v in bounds)
  fid=fresh();mapping[row['object']]=(fid,number)
  new_stats.append(rec('STAT',fid,[('EDID',zstr('UPTHowitzer'+number+'_'+row['object'].removeprefix('TR_'))),
   ('OBND',struct.pack('<6h',*bounds)),('MODL',zstr(relative)),('DNAM',struct.pack('<4f',90,0,1,1))]))
 for row in shared:
  number=row['asset'];base=statics['000upt\\'+number+'\\'+number+'.nif']
  mapping[row['object']]=(base.form_id,number)
 assert len(mapping)==99
 for name,(base,number) in sorted(mapping.items()):
  fid=fresh();edid='UPTHowitzerRef_'+name.removeprefix('TR_')
  new_refs.append(rec('REFR',fid,[('EDID',zstr(edid)),('NAME',i32(base)),('DATA',struct.pack('<6f',*offset,0,0,0))]))
  placements.append(dict(object=name,asset=number,reference=f'{fid:08X}',base=f'{base:08X}',position=offset,scale=1))
 for y in (-300,300):
  new_refs.append(rec('REFR',fresh(),[('EDID',zstr('UPTHowitzerLight'+('Front' if y>0 else 'Rear'))),
   ('NAME',i32(0x517B0)),('DATA',struct.pack('<6f',0,y+2100,350,0,0,0))]))
 for index,(x,y) in enumerate(((-256,1792),(256,1792),(-256,2304),(256,2304))):
  new_refs.append(rec('REFR',fresh(),[('EDID',zstr('UPTHowitzerFloor'+str(index))),
   ('NAME',i32(0x491C5)),('DATA',struct.pack('<6f',x,y,0,0,0,0))]))
 addition_count=len(new_stats)+len(new_refs)
 header.payload=replace_subs(header,{b'HEDR':struct.pack('<fII',version,len(prior)-1+addition_count,cursor),
  b'SNAM':zstr('Reusable UPT asset test hall: box, logging, fuel tanker, dump, garbage, crane and howitzer trucks, scale 1, shared component origins.')})
 additions={(b'STAT',0):b''.join(map(packed,new_stats)),(i32(cell.form_id),9):b''.join(map(packed,new_refs))}
 used=[]
 def rewrite(start,end):
  output=[];pos=start
  while pos<end:
   sig=original[pos:pos+4];size=struct.unpack_from('<I',original,pos+4)[0]
   if sig==b'GRUP':
    assert size>=24 and pos+size<=end
    key=struct.unpack_from('<4si',original,pos+8)
    body=rewrite(pos+24,pos+size)
    if key in additions:body+=additions[key];used.append(key)
    gh=bytearray(original[pos:pos+24]);struct.pack_into('<I',gh,4,24+len(body));output.append(bytes(gh)+body);pos+=size
   else:
    assert pos+24+size<=end
    output.append(packed(header) if sig==b'TES4' else original[pos:pos+24+size]);pos+=24+size
  assert pos==end
  return b''.join(output)
 result=rewrite(0,len(original));assert sorted(used)==sorted(additions)
 stage=HERE/'000UPT_AssetTest.howitzer.staged.esp';stage.write_bytes(result)
 checked=list(records(stage));assert len(checked)==len(prior)+addition_count
 assert len({r.form_id for r in checked})==len(checked)
 old_by_id={r.form_id:r for r in prior if r.form_id}
 for r in checked:
  fields=dict(r.subs())
  if r.form_id in old_by_id:
   old=old_by_id[r.form_id];assert packed(r)==packed(old) and r.groups==old.groups
  if r.signature==b'STAT':assert (GAME/'Data/Meshes'/fields[b'MODL'].rstrip(b'\0').decode()).is_file()
  if r.editor_id.startswith('UPTHowitzerRef_'):
   assert fields[b'DATA']==struct.pack('<6f',*offset,0,0,0) and b'XSCL' not in fields
   assert (i32(cell.form_id).hex(),9) in r.groups
 backup=HERE/'000UPT_AssetTest.before_howitzer.esp';assert not backup.exists()
 backup.write_bytes(original);assert backup.read_bytes()==original
 assert target.read_bytes()==original,'Plugin changed during update'
 os.replace(stage,target);assert target.read_bytes()==result
 receipt=dict(plugin=str(target),cell='UPTAssetTest',backup=str(backup),before_sha256=sha(original),after_sha256=sha(result),
  added_statics=len(new_stats),howitzer_components=len(placements),reused_components=len(shared),new_assets=len(new),
  added_lights=2,added_floor_tiles=4,original_records_preserved=True,shared_offset=offset,placements=placements)
 (HERE/'howitzer_assembly.json').write_text(json.dumps(receipt,indent=2))
 print(json.dumps({k:v for k,v in receipt.items() if k!='placements'},indent=2))
if __name__=='__main__':main()
