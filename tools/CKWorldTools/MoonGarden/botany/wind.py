"""Pivot each cherry scaffold at its living fork, in Blender and native Fallout NIF."""
import copy
import math
import os
from pathlib import Path
import struct
import sys
from collections import defaultdict

import bpy
from mathutils import Euler, Vector, kdtree

PERIOD=9.0
STEPS=36


def rotation(name,t):
    idx=int(name[-2:])-1
    tip=name.startswith('Spray')
    phase=math.tau*t/PERIOD-.18*(idx%4)-.21*math.sin(2.4*idx)-(.40 if tip else 0)
    gust=.77*math.sin(phase)+.23*math.sin(2*phase-.66)
    amplitude=math.radians((2.15 if tip else 1.70)+.25*math.sin(idx*1.83))
    rocking=amplitude*gust
    cross=.27*amplitude*math.sin(2*phase+.54*idx)
    if tip:
        cross+=.23*amplitude*math.sin(3*phase+.74*idx)
    return Euler((.32*rocking+cross,rocking,.30*cross),'XYZ').to_quaternion()


def rig(bark,crown,wood,leaves,pivots,units):
    """Set up the editable source with the same pivots, poses and loop duration."""
    data=bpy.data.armatures.new('Scaffold and terminal forks')
    arm=bpy.data.objects.new('Cherry wind',data)
    bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active=arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    root=data.edit_bones.new('Trunk')
    root.head=(0,0,0); root.tail=(0,21,0)
    for name,(pos,parent) in pivots.items():
        bone=data.edit_bones.new(name);bone.head=pos*units
        bone.tail=bone.head+Vector((0,21,0));bone.parent=data.edit_bones[parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    for obj,surf in ((bark,wood),(crown,leaves)):
        grouped=defaultdict(set)
        for name,face in zip(surf.face_branches,surf.faces):grouped[name].update(face)
        assigned=set()
        for name in ['Trunk',*pivots]:
            group=obj.vertex_groups.new(name=name)
            ids=grouped[name]-assigned
            if ids:group.add(list(ids),1.,'REPLACE')
            assigned.update(ids)
        assert len(assigned)==len(surf.verts)
        mod=obj.modifiers.new('Wind at branch forks','ARMATURE');mod.object=arm
    scene=bpy.context.scene
    scene.render.fps=24;scene.frame_start=1;scene.frame_end=int(PERIOD*24)
    for name in pivots:
        bone=arm.pose.bones[name]
        for step in range(STEPS+1):
            seconds=step*PERIOD/STEPS
            bone.rotation_quaternion=rotation(name,seconds)
            bone.keyframe_insert(data_path='rotation_quaternion',frame=1+24*seconds,group=name)
    scene.frame_set(1)
    arm.hide_render=True;arm.display_type='WIRE';arm.hide_set(True)


def assign_faces(src,surface,units):
    # Native bark uses 32-bit coordinates, while the crown uses native half floats.
    code='f' if src.vertex_desc.vertex_attributes.full_precision else 'e'
    pack=struct.Struct('<3'+code).pack
    owners=defaultdict(set)
    for name,face in zip(surface.face_branches,surface.faces):
        for index in face:owners[pack(*(surface.verts[index]*units))].add(name)
    coords=[tuple(v.vertex) for v in src.vertex_data]
    # Some PyNifly revisions truncate half floats instead of rounding to nearest.
    tree=kdtree.KDTree(len(surface.verts))
    for i,point in enumerate(surface.verts):tree.insert(point*units,i)
    tree.balance()
    membership=[]
    for co in coords:
        options=owners.get(pack(*co))
        if not options:
            _,idx,dist=tree.find(co)
            if dist>(.45 if code=='e' else .008):raise ValueError((src.name,co,dist))
            options=owners[pack(*(surface.verts[idx]*units))]
        membership.append(options)
    groups=defaultdict(list)
    for tri in src.triangles:
        ids=(int(tri.v_1),int(tri.v_2),int(tri.v_3))
        common=set.intersection(*(membership[i] for i in ids))
        if len(common)!=1:raise ValueError((src.name,ids,common))
        groups[common.pop()].append(ids)
    return groups


def vec(dst,point):dst.x,dst.y,dst.z=point


def attach(parent,children):
    parent.num_children=len(children)
    parent.reset_field('children')
    for i,child in enumerate(children):parent.children[i]=child


def subset(doc,src,tris,name,pivot):
    # Reuse every packed normal, UV, tangent, card-alpha flag and material slot.
    shape=copy.copy(src);shape.name=name
    shape.shader_property=copy.copy(src.shader_property)
    if src.alpha_property:shape.alpha_property=copy.copy(src.alpha_property)
    ids=list(dict.fromkeys(i for face in tris for i in face))
    indices={v:i for i,v in enumerate(ids)}
    shape.num_vertices=len(ids);shape.num_triangles=len(tris)
    stride=(src.data_size-6*src.num_triangles)//src.num_vertices
    shape.data_size=stride*len(ids)+6*len(tris)
    shape.reset_field('vertex_data');shape.reset_field('triangles')
    pts=[]
    for i,orig in enumerate(ids):
        shape.vertex_data[i]=src.vertex_data[orig]
        pts.append(Vector(tuple(src.vertex_data[orig].vertex)))
    for dst,(a,b,c) in zip(shape.triangles,tris):
        dst.v_1,dst.v_2,dst.v_3=indices[a],indices[b],indices[c]
    shape.reset_field('translation');vec(shape.translation,-pivot)
    center=Vector([(max(v[i] for v in pts)+min(v[i] for v in pts))*.5 for i in range(3)])
    shape.reset_field('bounding_sphere');vec(shape.bounding_sphere.center,center)
    shape.bounding_sphere.radius=max((v-center).length for v in pts)+.5
    return shape


def controller(doc,N,node,name):
    data=N.NiTransformData(doc)
    data.num_rotation_keys=STEPS+1;data.rotation_type=1;data.reset_field('quaternion_keys')
    for step,key in enumerate(data.quaternion_keys):
        key.time=step*PERIOD/STEPS
        key.value.w,key.value.x,key.value.y,key.value.z=rotation(name,key.time)
    interp=N.NiTransformInterpolator(doc);interp.data=data
    # Rotation-only tracks still evaluate their cached translation when no translation keys exist.
    # Retain this fork's local bind offset so its child geometry stays attached.
    vec(interp.transform.translation,tuple(node.translation));interp.transform.scale=1.
    act=N.NiTransformController(doc);act.flags=72;act.frequency=1.
    act.start_time=0.;act.stop_time=PERIOD;act.target=node;act.interpolator=interp
    node.controller=act


def write(path,wood,leaves,pivots,units):
    addons=Path(os.environ['APPDATA'])/'Blender Foundation/Blender'
    sys.path.append(str(sorted(addons.glob('*/scripts/addons/io_scene_niftools/dependencies'),reverse=True)[0]))
    from nifgen.formats.nif import NifFile,classes as N
    with path.open('rb') as f:doc=NifFile.from_stream(f)
    root=doc.roots[0]
    # The animated/complex/articulated bits and auto-loop controller mirror RaiderWindmill02.
    bsx=next(b for b in doc.blocks if isinstance(b,N.BSXFlags));bsx.integer_data|=137
    parts=defaultdict(list)
    positions={'Trunk':Vector((0,0,0)),**{n:p*units for n,(p,_) in pivots.items()}}
    nodes={'Trunk':root}
    for name,(_pos,parent) in pivots.items():
        node=N.NiNode(doc);node.name=name;node.flags=14
        vec(node.translation,positions[name]-positions[parent]);node.rotation.set_identity();node.scale=1.
        controller(doc,N,node,name);nodes[name]=node;parts[parent].append(node)
    counts={}
    for src in list(root.children):
        atlas=src.alpha_property is not None
        groups=assign_faces(src,leaves if atlas else wood,units)
        counts[src.name]=sum(map(len,groups.values()))
        assert counts[src.name]==src.num_triangles
        for name,tris in groups.items():
            mesh=subset(doc,src,tris,name+('_Blossoms' if atlas else '_Wood'),positions[name])
            parts[name].append(mesh)
    for name,node in nodes.items():attach(node,parts[name])
    with path.open('wb') as f:NifFile.to_stream(doc,f)
    with path.open('rb') as f:check=NifFile.from_stream(f)
    controls=[b for b in check.blocks if isinstance(b,N.NiTransformController)]
    shapes=[b for b in check.blocks if isinstance(b,N.BSTriShape)]
    assert check.roots[0].collision_object is not None and check.roots[0].controller is None
    assert len(controls)==len(pivots) and sum(int(s.num_triangles) for s in shapes)==sum(counts.values())
    for c in controls:
        assert c.target.controller is c and int(c.flags)==72 and c.stop_time==PERIOD
        assert tuple(c.interpolator.transform.translation)==tuple(c.target.translation)
        assert len(c.interpolator.data.quaternion_keys)==STEPS+1
    assert all(s.alpha_property is not None for s in shapes if s.name.endswith('_Blossoms'))
    return dict(periodSeconds=PERIOD,samplesPerLoop=STEPS,animatedPivots=len(controls),drawShapes=len(shapes),
                trianglesByMaterial=counts,collisionOnFixedRoot=True,
                pivots={name:[round(q,3) for q in v] for name,v in positions.items()})
