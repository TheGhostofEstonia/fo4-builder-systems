import json,hashlib,struct,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;GAME=HERE.parents[1]
sys.path.insert(0,str(GAME/'Tools/FalloutAnimationPipeline'))
from game_test.plugin_records import records
ROOT=Path('E:/000UEProjects/Truck_PostApocalyptic_2026-11-28/HowitzerTruck/FalloutExport')
receipt=json.loads((HERE/'howitzer_assembly.json').read_text())
path=Path(receipt['plugin']);assert hashlib.sha256(path.read_bytes()).hexdigest()==receipt['after_sha256']
rs=list(records(path));forms={r.form_id:r for r in rs}
assets=json.loads((ROOT/'installed_assets.json').read_text())
audit={r['asset']:r for r in assets['audit']}
for p in receipt['placements']:
 ref=forms[int(p['reference'],16)];fields=dict(ref.subs())
 assert struct.unpack('<I',fields[b'NAME'])[0]==int(p['base'],16)
 assert fields[b'DATA']==struct.pack('<6f',*p['position'],0,0,0)
 stat=forms[int(p['base'],16)];sf=dict(stat.subs())
 assert (GAME/'Data/Meshes'/sf[b'MODL'].rstrip(b'\0').decode()).is_file()
 if p['asset'] in audit:
  bounds=struct.unpack('<6h',sf[b'OBND']);low,high=audit[p['asset']]['bounds']
  assert all(bounds[i]<=low[i] and bounds[i+3]>=high[i] for i in range(3))
report=dict(plugin=str(path),cell=receipt['cell'],howitzer_references=len(receipt['placements']),
 all_paths_and_bounds_valid=True,common_transform_verified=True,original_records_preserved=receipt['original_records_preserved'])
(HERE/'howitzer_plugin_validation.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
