"""Recover the receipt after a reporting typo, without rewriting the installed ESP."""
import json,hashlib,struct
from add_garbage_truck import HERE,GAME,EXPORT,records,packed,i32
target=GAME/'Data/000UPT_AssetTest.esp';backup=HERE/'000UPT_AssetTest.before_garbage.esp'
original=backup.read_bytes();current=target.read_bytes();sha=lambda data:hashlib.sha256(data).hexdigest()
assert sha(original)=='4a8b58672a2b3144b458e7f9edee0638050258fea8ecdfa8459e453ccd16174e'
old=list(records(backup));new=list(records(target));old_ids={r.form_id:r for r in old if r.form_id};forms={r.form_id:r for r in new}
assert len(forms)==len(new) and len(new)==len(old)+20+107+2
for fid,r in old_ids.items():assert packed(forms[fid])==packed(r) and forms[fid].groups==r.groups
new_assets=json.loads((EXPORT/'installed_assets.json').read_text())['assets'];shared=json.loads((EXPORT/'shared_geometry_audit.json').read_text())
mapping={r['object']:r['asset'] for r in new_assets+shared};assert len(mapping)==107
refs=[r for r in new if r.editor_id.startswith('UPTGarbageRef_')];assert len(refs)==107
positions=[];placements=[]
for r in refs:
 fields=dict(r.subs());base=struct.unpack('<I',fields[b'NAME'])[0];obj='TR_'+r.editor_id.removeprefix('UPTGarbageRef_');number=mapping[obj]
 stat=forms[base];model=dict(stat.subs())[b'MODL'].rstrip(b'\0').decode().replace('\\','/')
 assert model.lower()=='000upt/'+number+'/'+number+'.nif'
 pose=struct.unpack('<6f',fields[b'DATA']);assert pose[3:]==(0,0,0) and b'XSCL' not in fields
 positions.append(pose[:3]);placements.append(dict(object=obj,asset=number,reference=f'{r.form_id:08X}',base=f'{base:08X}',position=list(pose[:3]),scale=1))
assert len(set(positions))==1
assert abs(positions[0][0]-250.0437317)<.001 and abs(positions[0][1]-1013.1583567)<.001
assert len([r for r in new if r.signature==b'STAT' and r.editor_id.startswith('UPTGarbage')])==20
assert len([r for r in new if r.editor_id.startswith('UPTGarbageLight')])==2
receipt=dict(plugin=str(target),cell='UPTAssetTest',backup=str(backup),before_sha256=sha(original),after_sha256=sha(current),added_statics=20,garbage_components=107,reused_components=87,new_assets=20,added_lights=2,added_floor_tiles=0,original_records_preserved=True,shared_offset=list(positions[0]),placements=placements)
(HERE/'garbage_assembly.json').write_text(json.dumps(receipt,indent=2))
assert target.read_bytes()==current
print('RECEIPT_RECOVERED',receipt['after_sha256'])
