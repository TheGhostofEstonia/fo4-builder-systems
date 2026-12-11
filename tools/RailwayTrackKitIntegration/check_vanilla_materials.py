from pathlib import Path
import sys,json
HERE=Path(__file__).resolve().parent; GAME=HERE.parents[1]
sys.path.insert(0,str(GAME/'Tools/FalloutAnimationPipeline'))
sys.path.insert(0,str(GAME/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
import ba2_assets
from pyn.pynifly import NifFile
from pyn.bgsmaterial import BGSMaterial
archive=GAME/'Data/Fallout4 - Materials.ba2'
idx=ba2_assets.index(archive)
names=[n for n in idx if 'rail' in n and n.endswith('.bgsm')][:6]
for name in names:
 p=ba2_assets.extract(archive,name,HERE/'vanilla-reference'/name)
 m=BGSMaterial(str(p)); print(name,m.textures,{k:getattr(m,k) for k in ['version','specularMult','smoothness','emitEnabled','Alpha','UV_Scale_U']})
archive=GAME/'Data/Fallout4 - Meshes.ba2';idx=ba2_assets.index(archive)
names=[n for n in idx if 'railroadtrack' in n and n.endswith('.nif')][:2]
if not names:names=[n for n in idx if 'track' in n and n.endswith('.nif')][:2]
for name in names:
 p=ba2_assets.extract(archive,name,HERE/'vanilla-reference'/name)
 with NifFile(str(p)) as n:
  for s in n.shapes[:3]:
   s.shader._checked_for_materials=True;s.shader._materials=None
   print(name,s.name,s.shader.name,s.textures,str(s.properties),str(s.shader.properties))
