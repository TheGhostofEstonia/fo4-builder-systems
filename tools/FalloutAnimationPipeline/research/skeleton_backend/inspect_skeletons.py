import importlib.util, sys, json, pathlib, dataclasses, hashlib
source=pathlib.Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\BlenderAutoCollision\reference\pynifly-29.1.0\io_scene_nifly\hkx\anim_fo4.py')
spec=importlib.util.spec_from_file_location('anim_fo4',source)
m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
root=pathlib.Path(r'C:\Users\taavi\Downloads\Blender Animation Rig Human-82537-2-8-0-1774480906')
output=pathlib.Path(__file__).parent
result=[]
for path in [root/'skeleton Human 3rdP for Havok Viewer.hkx',root/'skeleton Human 1stP for Havok Viewer.hkx',root/'assets/skeletons/H3.hkx',root/'assets/skeletons/H1.hkx',root/'assets/skeletons/ImpSkelH3.hkx']:
 try:
  sk=m.load_fo4_skeleton(path); raw=path.read_bytes()
  full=dataclasses.asdict(sk) if sk else {}
  if sk:
   (output/(path.stem+'.json')).write_text(json.dumps(full,indent=2))
   result.append(dict(path=str(path),size=len(raw),sha256=hashlib.sha256(raw).hexdigest(),version=raw[40:56].split(b'\0')[0].decode(errors='replace'),pointer_size=raw[16],name=sk.name,bones=len(sk.bones),poses=len(sk.reference_pose),parents=len(sk.parents),roots=[(i,n) for i,n in enumerate(sk.bones) if sk.parents[i]<0],float_slots=sk.float_slots,first_bones=sk.bones[:20]))
  else: result.append(dict(path=str(path),error='no skeleton'))
 except Exception as e:result.append(dict(path=str(path),error=repr(e)))
print(json.dumps(result,indent=2));(output/'skeleton-summary.json').write_text(json.dumps(result,indent=2))
