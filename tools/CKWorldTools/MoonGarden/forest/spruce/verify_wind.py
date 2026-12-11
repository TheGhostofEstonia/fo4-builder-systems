"""Reopen native spruce variants and compare their geometry and Havok against the static trees."""
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
from collections import defaultdict
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.append(str(next((Path(os.environ['APPDATA'])/'Blender Foundation/Blender').glob(
    '*/scripts/addons/io_scene_niftools/dependencies'))))
from nifgen.formats.nif import NifFile, classes as N

TIERS=('WindSpruceLower','WindSpruceMiddle','WindSpruceUpper')
MAX_DEGREES=(3.,4.5,6.)
DIGEST=lambda data:hashlib.sha256(data).hexdigest()


def inspect(path,bounds=None):
    raw=path.read_bytes();doc=NifFile.from_stream(io.BytesIO(raw));root=doc.roots[0]
    wind=bounds is not None
    assert root.collision_object is not None and root.controller is None
    payload=next(b.binary_data for b in doc.blocks if isinstance(b,N.BhkPhysicsSystem))
    sets=defaultdict(list);pivots={};witness={}
    lower=np.full(3,np.inf);upper=-lower
    def traverse(node,origin,group):
        nonlocal lower,upper
        assert node.controller is None and abs(float(node.scale)-1)<1e-6
        assert node.rotation.is_identity()
        offset=origin+np.array(tuple(node.translation))
        if node.name in TIERS:
            assert group=='Trunk' and len(node.children)==2
            group=node.name;pivots[group]=offset.copy()
        if not isinstance(node,N.BSTriShape):
            for c in node.children:
                traverse(c,offset,group)
            return
        # Every authored corner remains at its original tree-space position in calm.
        assert np.max(abs(offset))<.0002,(node.name,offset)
        shader=node.shader_property
        key=(shader.name,int(shader.shader_flags_1),int(shader.shader_flags_2),
             int(node.flags), int(node.alpha_property.flags) if node.alpha_property else 0,
             int(node.alpha_property.threshold) if node.alpha_property else 0,
             tuple(shader.texture_set.textures))
        # Compare packed native positions, normals, tangents, bitangents and UVs for every triangle.
        first=node.vertex_data[0].io_start;stride=node.vertex_data[0].io_size
        attrs=[raw[first+stride*i:first+stride*(i+1)] for i in range(len(node.vertex_data))]
        for t in node.triangles:sets[key].append(attrs[int(t.v_1)]+attrs[int(t.v_2)]+attrs[int(t.v_3)])
        if wind:
            verts=np.array([tuple(v.vertex) for v in node.vertex_data])
            if group=='Trunk':
                assert node.name=='Trunk_Wood'
                low=high=verts
            else:
                pivot=pivots[group]
                angle=math.radians(MAX_DEGREES[TIERS.index(group)])
                radius=np.linalg.norm(verts-pivot,axis=1)
                margin=2*math.sin(angle/2)*radius[:,None]
                low=verts-margin;high=verts+margin
                if node.alpha_property is not None:
                    idx=int(np.argmax(radius))
                    witness[group]={'node':node.name,'vertex':idx,'meshPoint':verts[idx].round(5).tolist(),
                        'armLengthUnits':round(float(radius[idx]),4)}
            lower=np.minimum(lower,low.min(axis=0));upper=np.maximum(upper,high.max(axis=0))
    traverse(root,np.zeros(3),'Trunk')
    if wind:
        assert len(root.children)==4 and set(pivots)==set(TIERS) and set(witness)==set(TIERS)
        assert (lower>=bounds[:3]).all() and (upper<=bounds[3:]).all()
    fingerprint={k:(len(ts),DIGEST(b''.join(sorted(ts)))) for k,ts in sets.items()}
    return fingerprint,DIGEST(payload),pivots,witness


def main():
    rows=json.loads((HERE/'wind-models.json').read_text())
    report=[]
    for row in rows:
        dst=HERE.parents[1]/'stage/Data/Meshes'/row['mesh']
        original=dst.with_name(dst.stem.removesuffix('Wind')+'.nif')
        source,source_havok,_,_=inspect(original)
        variant,variant_havok,pivots,witness=inspect(dst,row['bounds'])
        assert source==variant and source_havok==variant_havok, original.name
        report.append({'id':row['id'],'nifSHA256':DIGEST(dst.read_bytes()),'staticReferenceSHA256':DIGEST(original.read_bytes()),
            'havokPayloadSHA256':variant_havok,'geometry':{k[0]:{'triangles':v[0],'packedTriangleSHA256':v[1]} for k,v in variant.items()},
            'fixedTrunk':'Trunk_Wood','drawShapes':7,'pivots':{k:p.round(4).tolist() for k,p in pivots.items()},
            'needleWitness':witness,'sweptBounds':row['bounds'],'degreesInVerifiedEnvelope':dict(zip(TIERS,MAX_DEGREES))})
        print(row['id'],'verified',sum(n for n,_ in source.values()),'native triangles and static root collision',flush=True)
    (HERE/'wind-readback.json').write_text(json.dumps(report,indent=2))


if __name__=='__main__':main()
