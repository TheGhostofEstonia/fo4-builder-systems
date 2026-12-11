from pathlib import Path
import sys,shutil
H=Path(__file__).resolve().parent;G=H.parents[1];D=G/'Tools/RTKCKTest/Data'
sys.path.insert(0,str(G/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
from pyn.pynifly import NifFile
for p in (D/'Meshes/Static/RailwayTrackKit').glob('*.nif'):
 shutil.copy2(p,H/'editor-diagnosis'/('before-own-emit-'+p.name))
 with NifFile(str(p)) as n:
  for s in n.shapes:
   s.shader._checked_for_materials=True;s.shader._materials=None
   s.shader.properties.Shader_Flags_1|=1<<22
   s.save_shader_attributes()
  n.save()
 print('Set OWN_EMIT:',p.name)
