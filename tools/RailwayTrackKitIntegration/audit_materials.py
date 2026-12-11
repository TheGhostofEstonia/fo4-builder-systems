from pathlib import Path
import sys,json,statistics
HERE=Path(__file__).resolve().parent; GAME=HERE.parents[1]
sys.path.insert(0,str(GAME/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
from pyn.pynifly import NifFile
from pyn.bgsmaterial import BGSMaterial
from pyn.nifconstants import ShaderFlags1FO4,ShaderFlags2FO4
result={'materials':{},'shapes':[]}
for p in (GAME/'Data/Materials/RailwayTrackKit').glob('*.bgsm'):
 m=BGSMaterial(str(p)); vals={}
 for name,t in m._fields_:
  v=getattr(m,name)
  if not isinstance(v,(int,float,bool,str,bytes)): v=list(v)
  if isinstance(v,bytes):v=v.decode(errors='replace')
  vals[name]=v
 result['materials'][p.name]={'values':vals,'textures':m.textures}
with NifFile(str(GAME/'Data/Meshes/Static/RailwayTrackKit/SM_Track_01_StandardStraight_12m.nif')) as n:
 seen=set()
 for s in n.shapes:
  if s.shader.name in seen:continue
  seen.add(s.shader.name)
  s.shader._checked_for_materials=True;s.shader._materials=None
  props=s.shader.properties
  vals={}
  for name,t in props._fields_:
   v=getattr(props,name)
   if not isinstance(v,(int,float,bool,str,bytes)):v=list(v)
   if isinstance(v,bytes):v=v.decode(errors='replace')
   vals[name]=v
  uv=s.uvs; norms=s.normals
  result['shapes'].append({'name':s.name,'shader':s.shader.name,'props':vals,'textures':s.textures,'shape_properties':str(s.properties),'uv_first':uv[:5],'uv_bounds':[[min(v[i] for v in uv),max(v[i] for v in uv)] for i in (0,1)],'normals_first':norms[:5],'flags1':str(ShaderFlags1FO4(props.Shader_Flags_1)),'flags2':str(ShaderFlags2FO4(props.Shader_Flags_2))})
(HERE/'material-audit-before.json').write_text(json.dumps(result,indent=2))
for s in result['shapes']:
 print(s['name'],s['shader'],{k:s['props'][k] for k in ['Shader_Type','Shader_Flags_1','Shader_Flags_2','UV_Scale_U','UV_Scale_V','Emissive_Color','Emissive_Mult','Alpha','Spec_Str']},s['uv_bounds'],s['textures'])
print('BGSM',[(k,v['textures'],v['values']['UV_Scale_U'],v['values']['emitEnabled']) for k,v in result['materials'].items()])
