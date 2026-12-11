"""Make grove-only spruce variants from the published meshes and authored bough ownership."""
from collections import defaultdict
import math
import os
from pathlib import Path
import sys

import bpy
from mathutils import Vector
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'botany'))
from wind import assign_faces,attach,subset,vec

TIERS=('WindSpruceLower','WindSpruceMiddle','WindSpruceUpper')
# A conservative envelope for runtime rotations in any wind direction.
MAX_DEGREES=(3.,4.5,6.)


def tier(height_fraction):
    if height_fraction<.43:return TIERS[0]
    return TIERS[1] if height_fraction<.74 else TIERS[2]


def rig_source(name,collection,objects,surfaces,pivots,offset):
    arm=bpy.data.objects.new(name+' wind',bpy.data.armatures.new(name+' bough pivots'))
    collection.objects.link(arm)
    bpy.context.view_layer.objects.active=arm
    bpy.ops.object.mode_set(mode='EDIT')
    trunk=arm.data.edit_bones.new('Trunk');trunk.head=(0,0,0);trunk.tail=(0,.32,0)
    for label,point in pivots.items():
        bone=arm.data.edit_bones.new(label);bone.head=point;bone.tail=point+Vector((0,.32,0));bone.parent=trunk
    bpy.ops.object.mode_set(mode='OBJECT')
    for obj,surf in zip(objects,surfaces):
        groups=defaultdict(set)
        for owner,face in zip(surf.face_branches,surf.faces):groups[owner].update(face)
        assert sum(len(v) for v in groups.values())==len(surf.verts)
        for label,idx in groups.items():obj.vertex_groups.new(name=label).add(sorted(idx),1.,'REPLACE')
        mod=obj.modifiers.new('Boughs','ARMATURE');mod.object=arm
        obj.parent=arm
    arm.location.x=offset;arm.display_type='WIRE';arm.hide_set(True);arm.hide_render=True


def write(static, surfaces, pivots, units):
    addons=Path(os.environ['APPDATA'])/'Blender Foundation/Blender'
    sys.path.append(str(sorted(addons.glob('*/scripts/addons/io_scene_niftools/dependencies'),reverse=True)[0]))
    from nifgen.formats.nif import NifFile,classes as N
    with static.open('rb') as f:doc=NifFile.from_stream(f)
    root=doc.roots[0];root.name=static.stem+'Wind'
    # Keep anatomical NiNodes in the runtime scene for the shared wind driver.
    flags=next(b for b in doc.blocks if isinstance(b,N.BSXFlags));flags.integer_data|=137
    fixed=Vector((0,0,0))
    positions={'Trunk':fixed,**{name:point*units for name,point in pivots.items()}}
    nodes={'Trunk':root};children=defaultdict(list)
    for name in TIERS:
        node=N.NiNode(doc);node.name=name;node.flags=14
        vec(node.translation,positions[name]);node.rotation.set_identity();node.scale=1.
        nodes[name]=node;children['Trunk'].append(node)
    low=np.full(3,np.inf);high=-low
    for source in list(root.children):
        atlas=source.alpha_property is not None
        groups=assign_faces(source,surfaces[int(atlas)],units)
        for group,tris in groups.items():
            mesh=subset(doc,source,tris,group+('_Needles' if atlas else '_Wood'),positions[group])
            children[group].append(mesh)
            points=np.array([tuple(v.vertex) for v in mesh.vertex_data])
            radius=np.linalg.norm(points-np.asarray(positions[group]),axis=1)
            angle=0 if group=='Trunk' else math.radians(MAX_DEGREES[TIERS.index(group)])
            margin=2*math.sin(angle/2)*radius[:,None]
            low=np.minimum(low,(points-margin).min(axis=0))
            high=np.maximum(high,(points+margin).max(axis=0))
    for group,node in nodes.items():attach(node,children[group])
    assert len(children['Trunk'])==4 and all(len(children[k])==2 for k in TIERS)
    dst=static.with_name(static.stem+'Wind.nif')
    tmp=dst.with_suffix('.partial')
    with tmp.open('wb') as f:NifFile.to_stream(doc,f)
    tmp.replace(dst)
    return np.r_[np.floor(low-1),np.ceil(high+1)].astype(int).tolist()
