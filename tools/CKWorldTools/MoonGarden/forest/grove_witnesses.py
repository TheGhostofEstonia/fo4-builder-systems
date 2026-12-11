"""Read exact local vertex and skin weight from the staged native grove meshes."""
import json
import os
from pathlib import Path
import sys
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.append(str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons'))
from texture_workshop.nif_export import _library

def build():
    lib=_library()
    rows=json.loads((HERE/'placements.json').read_text())
    models=HERE.parent/'stage/Data/Meshes/MoonGarden'
    specs=[('Spruce',0x5902,'NorwaySpruceA','Forest/NorwaySpruceAWind.nif'),
           ('Flower',0x5C81,'Moonbell','Wind/Moonbell.nif'),
           ('Grass',None,'WoodGrass34','Wind/WoodGrass34.nif')]
    result={}
    for role,local,model,path in specs:
        refs=next(r['refs'] for r in rows if r['id']==model)
        pick=next((r for r in refs if r['local']==local),refs[0])
        mesh=lib.NifFile(str(models/path))
        if role=='Spruce':
            shape=next(s for s in mesh.shapes if s.name=='WindSpruceUpper_Needles')
            points=np.asarray(shape.verts);tip=int(points[:,2].argmax())
            anchor=next(s for s in mesh.shapes if s.name=='Trunk_Wood')
            apts=np.asarray(anchor.verts);base=int(apts[:,2].argmin())
            coords={'tip':{'vertex':tip,'shape':shape.name,'point':points[tip].tolist(),'weight':1},
                    'base':{'vertex':base,'shape':anchor.name,'point':apts[base].tolist(),'weight':0}}
        else:
            bone='Wind'+role+'01'
            aim=np.array([-172,638])-pick['pos'][:2]
            best=None
            for shape in mesh.shapes:
                weights=shape.bone_weights
                if bone not in weights:continue
                points=np.asarray(shape.verts);w=np.zeros(len(points))
                for idx,v in weights[bone]:w[idx]=v
                full=np.flatnonzero(w>=.94*w.max())
                if role=='Grass':
                    score=(points[full,:2]-aim)**2
                    vertex=int(full[np.argmin(score.sum(axis=1))])
                    rank=-float(np.linalg.norm(points[vertex,:2]-aim))
                else:
                    vertex=int(full[np.argmax(points[full,2])]);rank=points[vertex,2]
                base_indices=np.flatnonzero(w<.001)
                if not len(base_indices):continue
                base=int(base_indices[np.argmin(np.linalg.norm(points[base_indices,:2]-points[vertex,:2],axis=1))])
                if best is None or rank>best[0]:
                    best=(rank,{k:{'vertex':j,'shape':shape.name,'point':points[j].tolist(),'weight':float(w[j])}
                                for k,j in [('tip',vertex),('base',base)]})
            assert best
            coords=best[1]
        result[role]={'local':pick['local'],'mesh':path,'ref':pick,**coords}
    (HERE/'wind-witnesses.json').write_text(json.dumps(result,indent=2))
    for key,v in result.items():print(key,hex(v['local']),v['ref']['pos'],v['tip'])

if __name__=='__main__':build()
