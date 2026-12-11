import sys,pathlib,dataclasses,json,hashlib
sys.path.insert(0,r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\BlenderAutoCollision\reference\pynifly-29.1.0\io_scene_nifly\hkx')
import anim_fo4 as fo,anim_skyrim as sk
# Use pointer-aware skeleton struct parser with actual FO4 v11 section parser.
sk._parse_hkx_sections=fo._parse_hkx_sections
sk._parse_local_fixups=fo._parse_local_fixups
sk._parse_virtual_fixups=fo._parse_virtual_fixups
out=pathlib.Path(__file__).parent
paths=[pathlib.Path(r'C:\Users\taavi\Downloads\Fallout4_AnimationKit_v1-0-5-16694-1-0-5\Tools\havok2fbx_release_0.1a\skeleton.hkx'),pathlib.Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Data\Tools\Bodyslide\res\skeleton_fo4.hkx'),pathlib.Path(r'C:\Users\taavi\Downloads\Blender Animation Rig Human-82537-2-8-0-1774480906\assets\skeletons\H3.hkx'),pathlib.Path(r'C:\Users\taavi\Downloads\Blender Animation Rig Human-82537-2-8-0-1774480906\assets\skeletons\H1.hkx')]
rows=[]
for i,path in enumerate(paths):
 try:
  raw=path.read_bytes();s=sk._parse_skeleton_hkx(raw);dest=out/(str(i)+'-'+path.stem+'-reference.json');dest.write_text(json.dumps(dataclasses.asdict(s),indent=2))
  rows.append(dict(source=str(path),output=str(dest),sha256=hashlib.sha256(raw).hexdigest(),pointer_size=raw[16],name=s.name,count=len(s.bones),roots=[(i,n) for i,n in enumerate(s.bones) if s.parents[i]<0],first=s.bones[:12]))
 except Exception as e:rows.append(dict(source=str(path),error=repr(e)))
print(json.dumps(rows,indent=2));(out/'reference-summary.json').write_text(json.dumps(rows,indent=2))
