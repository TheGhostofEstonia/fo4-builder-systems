"""Author FO4 x64 animation/physical skeletons and articulated capsule ragdolls.

Havok class defaults come from the installed game's molerat, not a redistributed
SDK. Geometry, masses, joint frames/limits, skeletons and both mappers are rebuilt
from the author's rig and physics specification. No game files are changed.
"""
from pathlib import Path
from copy import deepcopy
import json
import math
import re
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from installation import digest, write

VERSION = 1
HAVOK_SCALE = 69.99125
MAX_JSON = 4 * 1024 * 1024
IDENTITY = [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]
IDENTITY_POSE = dict(translation=[0., 0., 0.], rotation=[0., 0., 0., 1.], scale=[1., 1., 1.])


def _load(path):
    path = Path(path)
    if not 0 < path.stat().st_size <= MAX_JSON:
        raise ValueError('Missing/oversized rig JSON')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate JSON key: ' + key)
            result[key] = value
        return result
    return json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))


def _num(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError('Physics value outside supported range')
    return float(value)


def _vector(value, size, low=-100000., high=100000.):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        raise ValueError('Wrong vector width')
    return [_num(v, low, high) for v in value]


def profile(value):
    value = _load(value) if isinstance(value, (str, Path)) else deepcopy(value)
    bones, parents, poses = value['bones'], value['parents'], value['reference_pose']
    if not isinstance(bones, list) or not 2 <= len(bones) <= 512 or any(not isinstance(b,str) for b in bones) or len(set(bones)) != len(bones):
        raise ValueError('A rig needs 2..512 unique bones')
    if any(not isinstance(n, str) or not n or len(n.encode('utf-8')) > 128 or any(ord(c) < 32 for c in n) for n in bones):
        raise ValueError('Invalid bone name')
    if len({n.casefold() for n in bones}) != len(bones):
        raise ValueError('Bone names must also be unique without case')
    if len(parents) != len(bones) or len(poses) != len(bones):
        raise ValueError('Rig arrays disagree')
    for i, (parent, pose) in enumerate(zip(parents, poses)):
        if type(parent) is not int or not (-1 if i == 0 else 0) <= parent < i:
            raise ValueError('Bones must form one parent-first hierarchy')
        pose['translation'] = _vector(pose['translation'], 3)
        pose['rotation'] = _vector(pose['rotation'], 4, -1.001, 1.001)
        if abs(sum(c*c for c in pose['rotation']) - 1) > .001:
            raise ValueError('Bone rotation must be a unit quaternion')
        pose['scale'] = _vector(pose['scale'], 3, .999, 1.001)
    return value


def _p(obj, name):
    result = obj.find('hkparam[@name="' + name + '"]')
    if result is None:
        raise ValueError('Havok template lacks ' + str(obj.get('class')) + '.' + name)
    return result


def _set(obj, name, value):
    _p(obj, name).text = str(value).replace('e-', 'E-').replace('e+', 'E+') if isinstance(value,float) else str(value)


def _array(obj, name, values):
    param = _p(obj, name)
    param[:] = []
    param.set('numelements', str(len(values)))
    if values and isinstance(values[0], ET.Element):
        param.text = None
        param.extend(values)
    else:
        param.text = '\n'.join(map(str, values)) if values else None


def _vec(values):
    return '(' + ' '.join(repr(float(v)).replace('e','E') for v in values) + ')'


def _rot(q):
    x,y,z,w = q
    return [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
            [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
            [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]


def _mv(r, v):
    return [sum(r[i][j]*v[j] for j in range(3)) for i in range(3)]


def _transpose(r):
    return [list(x) for x in zip(*r)]


def _mul(a, b):
    return [[sum(a[i][k]*b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _quat(r):
    # Stable matrix-to-quaternion, x/y/z/w order used by Havok.
    t = sum(r[i][i] for i in range(3))
    if t > 0:
        s = math.sqrt(t+1)*2
        return [(r[2][1]-r[1][2])/s, (r[0][2]-r[2][0])/s, (r[1][0]-r[0][1])/s, s/4]
    i = max(range(3), key=lambda j:r[j][j]);j=(i+1)%3;k=(i+2)%3
    s=math.sqrt(max(0,1+r[i][i]-r[j][j]-r[k][k]))*2
    q=[0.,0.,0.,0.];q[i]=s/4;q[j]=(r[j][i]+r[i][j])/s;q[k]=(r[k][i]+r[i][k])/s;q[3]=(r[k][j]-r[j][k])/s
    return q


def world_poses(value):
    value=profile(value);result=[]
    for parent,pose in zip(value['parents'],value['reference_pose']):
        r,t=_rot(pose['rotation']),pose['translation']
        if parent>=0:
            pr,pt=result[parent];t=[a+b for a,b in zip(_mv(pr,t),pt)];r=_mul(pr,r)
        result.append((r,t))
    return result


def _relative(a,b):
    ar,at=a;br,bt=b;inverse=_transpose(ar)
    return _mul(inverse,br),_mv(inverse,[b-a for a,b in zip(at,bt)])


def _qs(r,t,scale=1):
    return _vec([x*scale for x in t]+[0])+_vec(_quat(r))+_vec([1,1,1,0])


def _transform(r,t,scale=1):
    # hkTransform stores column vectors, followed by its translation vector.
    return ''.join(_vec(list(c)+[0]) for c in zip(*r))+_vec([x*scale for x in t]+[0])


def _floats(text):
    return [float(x) for x in re.findall(r'[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?', text or '')]


def _tools():
    from behavior_pipeline import tools_config
    result=tools_config()
    return result


def _java(tools, operation, source):
    source=Path(source)
    result=subprocess.run([str(tools['java']),'-jar',str(tools['jar']),operation,str(source)],
                          cwd=source.parent,capture_output=True,timeout=90,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    write(source.with_name(source.stem+'.'+operation+'.log'),result.stdout+b'\n'+result.stderr)
    target=source.with_suffix('.xml' if operation=='unpack' else '.hkx')
    if result.returncode or not target.is_file() or target.stat().st_size>64*1024*1024:
        raise RuntimeError('Native rig '+operation+' failed: '+str(source))
    return target


def _template(output, donor):
    if donor != 'molerat':
        raise ValueError('The installed native capsule templates currently support the molerat donor')
    from creature_registration import _asset
    tools=_tools();output=Path(output);output.mkdir(parents=True,exist_ok=True)
    source=output/'donor-skeleton.hkx';write(source,_asset('Actors/'+donor+'/CharacterAssets/Skeleton.hkx'))
    xml=_java(tools,'unpack',source)
    return ET.parse(xml).getroot(),tools


def default_spec(value, donor='molerat'):
    """Editable capsule setup; preserves the molerat behavior's physical bone order."""
    value=profile(value);names=value['bones'];world=world_poses(value)
    if donor!='molerat':raise ValueError('No native defaults for this donor')
    body_names=['Pelvis','Back_LLeg1','Back_RLeg1','Spine1','Tail1','Back_LLeg2','Back_RLeg2','Spine3','Tail2',
                'Back_LLegAnkle','Back_RLegAnkle','Front_LLeg1','Neck','Front_RLeg1','Tail3','Front_LLeg2','Head',
                'Front_RLeg2','Front_LLegAnkle','Front_RLegAnkle']
    parents=[None,'Pelvis','Pelvis','Pelvis','Pelvis','Back_LLeg1','Back_RLeg1','Spine1','Tail1','Back_LLeg2',
             'Back_RLeg2','Spine3','Spine3','Spine3','Tail2','Front_LLeg1','Neck','Front_RLeg1','Front_LLeg2','Front_RLeg2']
    ends={'Pelvis':'Hips','Spine1':'Spine3','Spine3':'Chest','Neck':'Head','Head':'Nose','Tail3':('Tail8' if 'Tail8' in names else 'Tail3')}
    bodies=[]
    # Native filter: low byte is layer; the next byte uses Havok skeletal parts
    # (HEAD=1, BODY=2, TAIL=17), not BPTD's independent Part Type enumeration.
    # Preserve the working donor's filter tags in the compatible workflow.
    parts=[2,8,14,2,17,9,15,2,17,10,16,5,0,11,17,6,1,0,7,13]
    for name,parent,part in zip(body_names,parents,parts):
        if name not in names:raise ValueError('Default physics needs semantic bone: '+name)
        children=[names[j] for j,p in enumerate(value['parents']) if p==names.index(name)]
        end=ends.get(name,children[0] if children else name)
        length=math.dist(world[names.index(name)][1],world[names.index(end)][1])
        radius=12 if name=='Pelvis' else 10 if name.startswith('Spine') else 8 if name=='Head' else 6 if name=='Neck' else 2.5 if name.startswith('Tail') else max(2,min(4.5,length*.23))
        mass=9 if name=='Pelvis' else 6 if name.startswith('Spine') else 4 if name=='Head' else 1 if name.startswith('Tail') else 1.5
        joint=dict(type='hinge',twist=[-.9,.9]) if name.endswith('Leg2') else dict(type='ragdoll',twist=[-.35,.35],cone=.65,plane=[-.5,.5])
        bodies.append(dict(bone=name,parent=parent,end=end,radius=radius,mass=mass,joint=joint,body_part=part))
    points=[v[1] for v in world];lo=[min(p[i] for p in points) for i in range(3)];hi=[max(p[i] for p in points) for i in range(3)]
    radius=max(8,min(25,(hi[0]-lo[0])*.55));height=max(2*radius+1,hi[2]+5)
    return dict(kind='creature_physics',version=VERSION,bodies=bodies,controller=dict(radius=radius,height=height,center=[0,0,height/2]))


def generic_spec(value, bodies=None, head=None, mass=40.):
    """Draft capsules for new anatomy; dimensions/limits need author review.

    No donor bone names are required. Automatic selection uses the largest
    branch below Root, avoiding a ground-level Root collider and tiny detail
    bones. An explicit selection must contain one connected physical tree.
    """
    rig=profile(value);names=rig['bones'];parents=rig['parents'];world=world_poses(rig)
    points=[pose[1] for pose in world]
    span=max(max(p[i] for p in points)-min(p[i] for p in points) for i in range(3))
    span=max(span,1.)
    children={i:[j for j,p in enumerate(parents) if p==i] for i in range(len(names))}
    def descendants(index):
        result={index}
        for child in children[index]:result.update(descendants(child))
        return result
    if head is not None and (not isinstance(head,str) or head not in names):
        raise ValueError('Head must name an actual rig bone')
    if bodies is None:
        branch=max(children[0],key=lambda index:len(descendants(index)))
        branch_indices=descendants(branch)
        branch_points=[points[i] for i in branch_indices]
        span=max(1.,max(max(p[i] for p in branch_points)-min(p[i] for p in branch_points) for i in range(3)))
        threshold=span*.025
        chosen=[i for i in sorted(branch_indices) if i==branch or
                math.dist(points[i],points[parents[i]])>=threshold or names[i]==head]
        if head is not None and names.index(head) not in branch_indices:
            raise ValueError('The head is outside the main body branch; choose physical bones explicitly')
    else:
        if not isinstance(bodies,(list,tuple)) or not bodies or any(not isinstance(n,str) or n not in names for n in bodies):
            raise ValueError('Choose actual physical bone names')
        if len(set(bodies))!=len(bodies):raise ValueError('Duplicate physical bone selection')
        chosen=[names.index(name) for name in bodies]
        if chosen!=sorted(chosen):raise ValueError('Select physical bones in rig parent-first order')
        selected_points=[points[i] for i in set(chosen)|{child for i in chosen for child in children[i]}]
        span=max(1.,max(max(p[i] for p in selected_points)-min(p[i] for p in selected_points) for i in range(3)))
    if not 1<=len(chosen)<=128:
        raise ValueError('Choose 1..128 major physical bones; reduce the automatic selection if needed')
    if head is not None and names.index(head) not in chosen:
        raise ValueError('The head must be selected as a physical body')
    if head is not None and head==names[chosen[0]]:
        raise ValueError('Select a head distinct from the main physical body')
    mass=_num(mass,len(chosen)*.01,100000)
    chosen_set=set(chosen);rows=[];volumes=[]
    for i in chosen:
        ancestor=parents[i]
        while ancestor>=0 and ancestor not in chosen_set:ancestor=parents[ancestor]
        if rows and ancestor<0:
            raise ValueError('Physical selection needs one common selected ancestor')
        available=children[i]
        end=max(available,key=lambda child:math.dist(points[i],points[child])) if available else i
        length=math.dist(points[i],points[end])
        radius=max(.01,min(span*.12,max(span*.015,length*.23)))
        if not rows:radius=max(radius,span*.08)
        rows.append(dict(bone=names[i],parent=names[ancestor] if ancestor>=0 else None,
                         end=names[end],radius=radius,mass=1.,
                         joint=dict(type='ragdoll',twist=[-.35,.35],cone=.65,plane=[-.5,.5]),
                         body_part=1 if names[i]==head else 2))
        volumes.append(radius*radius*(length+4*radius/3))
    remaining=mass-.01*len(rows);total=sum(volumes)
    for row,volume in zip(rows,volumes):row['mass']=.01+remaining*volume/total
    used=[points[names.index(row['bone'])] for row in rows]+[points[names.index(row['end'])] for row in rows]
    lo=[min(p[i] for p in used) for i in range(3)];hi=[max(p[i] for p in used) for i in range(3)]
    radius=max(.1,span*.08,(hi[0]-lo[0])*.55)
    height=max(2*radius+.01,hi[2]+span*.05)
    controller=dict(radius=radius,height=height,center=[(lo[0]+hi[0])/2,(lo[1]+hi[1])/2,height/2])
    return physics_spec(dict(kind='creature_physics',version=VERSION,bodies=rows,controller=controller),rig)


def physics_spec(value, rig):
    value=_load(value) if isinstance(value,(str,Path)) else deepcopy(value)
    if not isinstance(value,dict) or set(value)!={'kind','version','bodies','controller'} or value['kind']!='creature_physics' or type(value['version']) is not int or value['version']!=VERSION:
        raise ValueError('Expected version 1 creature_physics')
    bodies=value['bodies'];known=set(rig['bones']);seen=set()
    if not isinstance(bodies,list) or not 1<=len(bodies)<=128:raise ValueError('A ragdoll needs 1..128 capsule bodies')
    for i,body in enumerate(bodies):
        if not isinstance(body,dict) or not {'bone','parent','end','radius','mass','joint'}<=set(body) or set(body)-{'bone','parent','end','radius','mass','joint','body_part'}:raise ValueError('Unsupported ragdoll body fields')
        if type(body.get('body_part',0)) is not int or not 0<=body.get('body_part',0)<=31:raise ValueError('Body part must be 0..31')
        name=body['bone'];parent=body['parent']
        if name not in known or name in seen or body['end'] not in known:raise ValueError('Unknown/duplicate physical bone')
        if (i==0 and parent is not None) or (i>0 and parent not in seen):raise ValueError('Physical bodies need one parent-first tree')
        if parent is not None:
            ancestor=rig['parents'][rig['bones'].index(name)]
            while ancestor>=0 and rig['bones'][ancestor]!=parent:ancestor=rig['parents'][ancestor]
            if ancestor<0:raise ValueError('A physical parent must be an ancestor in the animation rig')
        seen.add(name);body['radius']=_num(body['radius'],.01,10000);body['mass']=_num(body['mass'],.01,100000)
        joint=body['joint']
        if not isinstance(joint,dict) or joint.get('type') not in ('hinge','ragdoll'):raise ValueError('Only powered ragdoll and limited hinge joints are supported')
        required={'type','twist'} if joint['type']=='hinge' else {'type','twist','cone','plane'}
        if not required<=set(joint) or set(joint)-required-({'axis'} if joint['type']=='hinge' else set()):raise ValueError('Unsupported joint fields')
        if 'axis' in joint:
            joint['axis']=_vector(joint['axis'],3,-1,1)
            if abs(sum(v*v for v in joint['axis'])-1)>.0001:raise ValueError('Hinge axis must be a unit vector in child-bone space')
        joint['twist']=_vector(joint['twist'],2,-math.pi,math.pi)
        if joint['twist'][0]>0 or joint['twist'][1]<0:raise ValueError('Joint limits must contain its rest pose')
        if joint['type']=='ragdoll':
            joint['cone']=_num(joint['cone'],0,math.pi);joint['plane']=_vector(joint['plane'],2,-math.pi/2,math.pi/2)
            if joint['plane'][0]>0 or joint['plane'][1]<0:raise ValueError('Plane limits must contain rest pose')
    controller=value['controller']
    if not isinstance(controller,dict) or set(controller)!={'radius','height','center'}:raise ValueError('Unsupported controller fields')
    controller['radius']=_num(controller['radius'],.1,10000);controller['height']=_num(controller['height'],.2,20000)
    controller['center']=_vector(controller['center'],3)
    if controller['height']<2*controller['radius']:raise ValueError('Controller height must be at least its diameter')
    return value


def validate_spec(rig, value, donor='molerat'):
    if donor!='molerat':raise ValueError('Native class defaults currently require molerat')
    return physics_spec(value,profile(rig))


def _skeleton(template, names, parents, poses, label):
    result=deepcopy(template);_set(result,'name',label)
    _array(result,'parentIndices',[65535 if p<0 else p for p in parents])
    bone_template=list(_p(template,'bones'))[0];bone_rows=[]
    for i,name in enumerate(names):
        item=deepcopy(bone_template);_set(item,'name',name);_set(item,'lockTranslation','false' if i==0 else 'true');bone_rows.append(item)
    _array(result,'bones',bone_rows);_array(result,'referencePose',poses)
    for n in ('referenceFloats','floatSlots','localFrames','partitions'):_array(result,n,[])
    return result


def _capsule(template,a,b,radius):
    result=deepcopy(template)
    _set(result,'convexRadius',radius);_set(result,'a',_vec(a+[0]));_set(result,'b',_vec(b+[0]));_set(result,'properties','null');_set(result,'userData',0)
    # Reserve complete native support arrays. HKXPack's hkRelArray codec is
    # incorrect (object-relative target and count+1); havok_capsule replaces all
    # four arrays with authored native bytes after packing, before publication.
    _array(result,'vertices',[_vec([0,0,0,0])]*8)
    _array(result,'planes',[_vec([0,0,0,0])]*8)
    face=list(_p(template,'faces'))[0]
    faces=[]
    for i in range(6):
        row=deepcopy(face);_set(row,'firstIndex',i*4);_set(row,'numIndices',4);_set(row,'minHalfAngle',4);faces.append(row)
    _array(result,'faces',faces);_array(result,'indices',[0]*24)
    return result


def _constraint(template,joint,relative,scale):
    result=deepcopy(template);_set(result,'userData',0)
    atom=result.find('.//hkobject[@class="hkpSetLocalTransformsConstraintAtom"]')
    frame=IDENTITY
    if joint['type']=='hinge':
        # Havok's hinge rotates around constraint-frame X. Bone X follows the
        # shin, so its ordinary knee hinge needs child-local Z instead. Build
        # matching orthonormal frames in both bodies around the authored axis.
        axis=joint.get('axis',[0.,0.,1.])
        helper=min(IDENTITY,key=lambda v:abs(sum(a*b for a,b in zip(axis,v))))
        dot=sum(a*b for a,b in zip(axis,helper));y=[b-dot*a for a,b in zip(axis,helper)]
        norm=math.sqrt(sum(v*v for v in y));y=[v/norm for v in y]
        z=[axis[1]*y[2]-axis[2]*y[1],axis[2]*y[0]-axis[0]*y[2],axis[0]*y[1]-axis[1]*y[0]]
        frame=_transpose([axis,y,z])
    rr,rt=relative
    _set(atom,'transformA',_transform(frame,[0,0,0]));_set(atom,'transformB',_transform(_mul(rr,frame),rt,scale))
    if joint['type']=='ragdoll':
        for cls,limits in [('hkpTwistLimitConstraintAtom',joint['twist'])]:
            obj=result.find('.//hkobject[@class="'+cls+'"]');_set(obj,'minAngle',limits[0]);_set(obj,'maxAngle',limits[1])
        atoms=_p(result,'atoms')[0]
        cone=_p(atoms,'coneLimit')[0];_set(cone,'minAngle',-100);_set(cone,'maxAngle',joint['cone'])
        plane=_p(atoms,'planesLimit')[0];_set(plane,'minAngle',joint['plane'][0]);_set(plane,'maxAngle',joint['plane'][1])
        motor=result.find('.//hkobject[@class="hkpRagdollMotorConstraintAtom"]')
        for p in motor:
            if p.get('name','').startswith('motors'):p.text='null'
        if motor.find('hkparam[@name="isEnabled"]') is not None:_set(motor,'isEnabled','false')
        if motor.find('hkparam[@name="target_bRca"]') is not None:_set(motor,'target_bRca',''.join(_vec(c+[0]) for c in IDENTITY))
    else:
        limit=result.find('.//hkobject[@class="hkpAngLimitConstraintAtom"]');_set(limit,'minAngle',joint['twist'][0]);_set(limit,'maxAngle',joint['twist'][1])
        motor=result.find('.//hkobject[@class="hkpAngMotorConstraintAtom"]')
        if motor is not None:
            for p in motor:
                if p.get('name')=='motor':p.text='null'
                elif p.get('name')=='isEnabled':p.text='false'
                elif p.get('name')=='targetAngle':p.text='0'
    return result


def _objects(root):
    return {obj.get('name'):obj for obj in root.find('hksection')}


def _build_tree(template,rig,spec,scale,standalone=False):
    source=_objects(template);root=ET.Element('hkpackfile',classversion='11',contentsversion='hk_2014.1.0-r1');section=ET.SubElement(root,'hksection',name='__data__')
    def add(obj):
        obj.set('name','#'+str(1000+len(section)));section.append(obj);return obj.get('name')
    tmpl=lambda cls:next(o for o in source.values() if o.get('class')==cls)
    old_rd=tmpl('hknpRagdollData');world=world_poses(rig);by_name=dict(zip(rig['bones'],world));bodies=spec['bodies'];body_names=[b['bone'] for b in bodies]
    parents=[body_names.index(b['parent']) if b['parent'] is not None else -1 for b in bodies]
    poses=[_qs(*(_relative(by_name[b['parent']],by_name[b['bone']]) if b['parent'] else by_name[b['bone']]),scale) for b in bodies]
    # Standalone physical NIF payload starts directly at hknpRagdollData.
    container=deepcopy(tmpl('hkRootLevelContainer')) if not standalone else None
    if container is not None:add(container)
    anim=deepcopy(tmpl('hkaAnimationContainer')) if not standalone else None
    if anim is not None:add(anim)
    rd=deepcopy(old_rd);rd_id=add(rd)
    rag=_skeleton(tmpl('hkaSkeleton'),['Ragdoll_'+n for n in body_names],parents,poses,'Ragdoll_'+rig['bones'][0]);rag_id=add(rag)
    animation=None
    if not standalone:
        animation=_skeleton(tmpl('hkaSkeleton'),rig['bones'],rig['parents'],[_qs(_rot(p['rotation']),p['translation'],scale) for p in rig['reference_pose']],rig['bones'][0]);animation_id=add(animation)
        # Preserve authored translation policy for the animation skeleton.
        locks=rig.get('lock_translation',[False]+[True]*(len(rig['bones'])-1))
        if len(locks)!=len(rig['bones']):raise ValueError('Translation-lock array differs from rig')
        for row,lock in zip(_p(animation,'bones'),locks):_set(row,'lockTranslation',str(bool(lock)).lower())
        _array(anim,'skeletons',[animation_id,rag_id])
        for name in ('animations','bindings','attachments','skins'):_array(anim,name,[])
    material_template=list(_p(old_rd,'materials'))[0];props_template=list(_p(old_rd,'motionProperties'))[0];motion_template=list(_p(old_rd,'motionCinfos'))[0];body_template=list(_p(old_rd,'bodyCinfos'))[0];constraint_template=list(_p(old_rd,'constraintCinfos'))[0]
    materials=[];props=[];motions=[];body_rows=[];constraint_rows=[];shape_refs=[]
    for i,body in enumerate(bodies):
        r,t=by_name[body['bone']];_,end=_relative((r,t),by_name[body['end']]);a=[0.,0.,0.];b=[v*scale for v in end];radius=body['radius']*scale
        shape=_capsule(tmpl('hknpCapsuleShape'),a,b,radius);shape_id=add(shape);shape_refs.append(shape_id)
        material=deepcopy(material_template);materials.append(material)
        prop=deepcopy(props_template);props.append(prop)
        motion=deepcopy(motion_template);_set(motion,'motionPropertiesId',i);_set(motion,'inverseMass',1/body['mass']);_set(motion,'massFactor',1)
        length=math.dist(a,b);moment=max(1e-10,body['mass']*(3*radius*radius+length*length)/12)
        # Isotropic conservative inertia avoids a hidden principal-axis rotation.
        _set(motion,'inverseInertiaLocal',_vec([1/moment]*3+[1]));center=[t[j]*scale+_mv(r,[(a[k]+b[k])/2 for k in range(3)])[j] for j in range(3)]
        _set(motion,'centerOfMassWorld',_vec(center+[0]));_set(motion,'orientation',_vec(_quat(r)));_set(motion,'linearVelocity',_vec([0]*4));_set(motion,'angularVelocity',_vec([0]*4));motions.append(motion)
        item=deepcopy(body_template)
        for n,v in [('shape',shape_id),('motionId',i),('materialId',i),('name','Ragdoll_'+body['bone']),('userData',0),('position',_vec([v*scale for v in t]+[1])),('orientation',_vec(_quat(r)))]:_set(item,n,v)
        # FO4 uses a layer byte followed by Havok skeletal filter tags. These
        # are not the BPTD record's Part Type values or its group ordinals.
        _set(item,'collisionFilterInfo',8 | (body.get('body_part',0)<<8))
        _set(item,'flags',65664 if standalone else 0);body_rows.append(item)
        if i:
            joint=body['joint'];cls='hkpRagdollConstraintData' if joint['type']=='ragdoll' else 'hkpLimitedHingeConstraintData'
            obj=_constraint(tmpl(cls),joint,_relative(by_name[body['parent']],(r,t)),scale);ref=add(obj)
            c=deepcopy(constraint_template);_set(c,'constraintData',ref);_set(c,'bodyA',i);_set(c,'bodyB',parents[i]);constraint_rows.append(c)
    for n,rows in [('materials',materials),('motionProperties',props),('motionCinfos',motions),('bodyCinfos',body_rows),('constraintCinfos',constraint_rows),('referencedObjects',shape_refs),('boneToBodyMap',list(range(len(bodies))))]:_array(rd,n,rows)
    _set(rd,'skeleton',rag_id);_set(rd,'name','Authored creature capsule ragdoll')
    if not standalone:
        scene=deepcopy(tmpl('hknpPhysicsSceneData'));scene_id=add(scene);_array(scene,'systemDatas',[rd_id]);_set(scene,'worldCinfo','null')
        mapper_template=tmpl('hkaSkeletonMapper');mappers=[]
        for forward in (True,False):
            mapper=deepcopy(mapper_template);mapping=_p(mapper,'mapping')[0];_set(mapping,'skeletonA',animation_id if forward else rag_id);_set(mapping,'skeletonB',rag_id if forward else animation_id)
            row_template=list(_p(mapping,'simpleMappings'))[0];rows=[]
            for i,body in enumerate(bodies):
                a=rig['bones'].index(body['bone']);row=deepcopy(row_template);_set(row,'boneA',a if forward else i);_set(row,'boneB',i if forward else a);_set(row,'aFromBTransform',_qs(IDENTITY,[0,0,0]));rows.append(row)
            _array(mapping,'simpleMappings',rows)
            for n in ('partitionMap','simpleMappingPartitionRanges','chainMappingPartitionRanges','chainMappings'):_array(mapping,n,[])
            _array(mapping,'unmappedBones',[] if forward else [i for i,n in enumerate(rig['bones']) if n not in body_names]);_set(mapping,'keepUnmappedLocal','true');mappers.append(add(mapper))
        variants=[];vt=list(_p(container,'namedVariants'))[0]
        for name,cls,ref in [('Merged Animation Container','hkaAnimationContainer',anim.get('name')),('Physics Scene Data','hknpPhysicsSceneData',scene_id),('Physics Ragdoll','hknpRagdollData',rd_id),('SkeletonMapper','hkaSkeletonMapper',mappers[0]),('SkeletonMapper','hkaSkeletonMapper',mappers[1])]:
            row=deepcopy(vt);_set(row,'name',name);_set(row,'className',cls);_set(row,'variant',ref);variants.append(row)
        _array(container,'namedVariants',variants)
        # Existing FO4 animation readers select the first hkaSkeleton object.
        # Keep the animation skeleton ahead of the physical subset, as vanilla.
        section.remove(animation);section.insert(2,animation)
    return root


def _controller_tree(template,spec):
    root=deepcopy(template);objs=_objects(root);ps=next(o for o in objs.values() if o.get('class')=='hknpPhysicsSystemData')
    controller=spec['controller'];radius=controller['radius']/HAVOK_SCALE;half=(controller['height']/2-controller['radius'])/HAVOK_SCALE;center=[v/HAVOK_SCALE for v in controller['center']]
    rows=list(_p(ps,'bodyCinfos'))
    source=rows[0];source_shape=objs[_p(source,'shape').text]
    sr=_rot(_floats(_p(source,'orientation').text));st=_floats(_p(source,'position').text)[:3]
    source_clearance=max(0,min(st[2]+_mv(sr,_floats(_p(source_shape,n).text)[:3])[2] for n in ('a','b'))-float(_p(source_shape,'convexRadius').text))
    for i,row in enumerate(rows):
        body_radius=radius*(1.02 if i==0 else 1)
        shape=objs[_p(row,'shape').text];new=_capsule(shape,[center[0],center[1],center[2]-half],[center[0],center[1],center[2]+half],body_radius)
        # A wider bumper with unchanged endpoints otherwise extends below the
        # ground. Preserve the vanilla positive clearance by lifting that body;
        # the authored main controller and capsule segment remain unchanged.
        lift=max(0,source_clearance-(center[2]-half-body_radius)) if i==0 else 0
        shape[:]=list(new);_set(row,'position',_vec([0,0,lift,1]));_set(row,'orientation',_vec([0,0,0,1]));_set(row,'userData',0)
    return root


def _semantic_equal(left,right):
    """Compare complete authored/native object graphs, normalizing IDs/floats."""
    def canonical(root):
        objects=list(root.find('hksection'));ids={o.get('name'):str(i) for i,o in enumerate(objects)}
        def item(o):
            txt=' '.join((o.text or '').split())
            txt=re.sub(r'#\d+',lambda m:ids.get(m[0],m[0]),txt)
            attrs=tuple(sorted((k,v) for k,v in o.attrib.items() if k!='name' or o.tag!='hkobject'))
            skip={'vertices','planes','faces','indices'} if o.get('class')=='hknpCapsuleShape' else set()
            # Actual native support arrays are checked by havok_capsule's
            # independent field-relative decoder, not HKXPack's broken reader.
            return o.tag,attrs,txt,tuple(item(c) for c in o if c.get('name') not in skip)
        return [item(o) for o in objects]
    def same(a,b):
        if a[:2]!=b[:2] or len(a[3])!=len(b[3]):return False
        if a[2]!=b[2]:
            av,bv=_floats(a[2]),_floats(b[2]);strip=lambda s:re.sub(r'[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?','',s)
            if not av or len(av)!=len(bv) or strip(a[2])!=strip(b[2]) or any(not math.isfinite(x) or not math.isfinite(y) or abs(x-y)>max(.0001,abs(x)*.00001) for x,y in zip(av,bv)):return False
        return all(same(x,y) for x,y in zip(a[3],b[3]))
    before,after=canonical(left),canonical(right)
    return len(before)==len(after) and all(same(a,b) for a,b in zip(before,after))


def _pack_checked(root,path,tools):
    path=Path(path);ET.indent(root);write(path,ET.tostring(root,encoding='utf-8',xml_declaration=True));binary=_java(tools,'pack',path)
    # HKXPack queues pointers inside embedded struct arrays after their parent's
    # owning pointers. Its reader consumes global fixups in XML traversal order
    # and otherwise silently reports valid body/joint pointers as null. Reorder
    # those existing fixups to the authored member traversal, moving no payload.
    from validate_hkx import load_reader
    raw=bytearray(binary.read_bytes())
    if raw[64:80].startswith(b'__classnames__'):
        # HKXPack omits optional v11 extra-header padding for standalone roots.
        # Normalize to FO4's customary 0x50 section table for existing readers.
        raw[64:64]=struct.pack('<4I',20,0,0,0);struct.pack_into('<H',raw,62,16)
        for i in range(3):
            field=80+i*64+20;struct.pack_into('<I',raw,field,struct.unpack_from('<I',raw,field)[0]+16)
    sections=load_reader()._parse_hkx_sections(raw)
    data=sections['__data__']
    classes=load_reader()._parse_virtual_fixups(raw,data,sections['__classnames__']['offset'])
    original=list(root.find('hksection'))
    if len(classes)!=len(original):raise ValueError('Packer changed native object count')
    targets={obj.get('name'):offset for obj,(offset,cls) in zip(original,classes)}
    rows=[]
    for offset in range(data['data2'],data['data3']-11,12):
        row=struct.unpack_from('<III',raw,offset)
        if row[0]!=0xffffffff:rows.append(row)
    ordered=[]
    for param in root.iter('hkparam'):
        text=(param.text or '').strip()
        if not re.fullmatch(r'#[0-9]+(?:\s+#[0-9]+)*',text):continue
        for ref in text.split():
            if ref not in targets:raise ValueError('Unresolved authored Havok reference')
            matches=[row for row in rows if row[1]==2 and row[2]==targets[ref]]
            if not matches:raise ValueError('Packer omitted an authored pointer')
            row=min(matches,key=lambda row:row[0]);rows.remove(row);ordered.append(row)
    if rows:raise ValueError('Packer introduced an unexplained pointer')
    packed=b''.join(struct.pack('<III',*row) for row in ordered)
    begin,end=data['data2'],data['data3'];raw[begin:end]=packed+b'\xff'*(end-begin-len(packed))
    import havok_capsule
    capsules=[(_floats(_p(o,'a').text)[:3],_floats(_p(o,'b').text)[:3],float(_p(o,'convexRadius').text)) for o in original if o.get('class')=='hknpCapsuleShape']
    raw=havok_capsule.patch(bytes(raw),capsules);havok_capsule.audit(raw,capsules)
    write(binary,raw)
    readback=path.parent/'readback';readback.mkdir(exist_ok=True);copy=readback/binary.name;write(copy,binary.read_bytes());decoded=ET.parse(_java(tools,'unpack',copy)).getroot()
    if not _semantic_equal(root,decoded):
        raise ValueError('Native Havok semantic roundtrip changed authored data: '+str(path))
    return binary,decoded


def _nif_parts(raw):
    """Strict FO4 block-table codec; no guessed offsets or physics-DLL casts."""
    offset=raw.find(b'\n')+1
    if offset<1 or raw[:offset]!=b'Gamebryo File Format, Version 20.2.0.7\n':raise ValueError('Unsupported NIF header')
    def take(n):
        nonlocal offset
        if n<0 or offset+n>len(raw):raise ValueError('Truncated NIF')
        out=raw[offset:offset+n];offset+=n;return out
    def u32():return struct.unpack('<I',take(4))[0]
    if u32()!=0x14020007 or take(1)!=b'\1' or u32()!=12:raise ValueError('Unsupported NIF version')
    count_offset=offset;count=u32()
    if not 1<=count<=100000 or u32()!=130:raise ValueError('Unsupported FO4 block count/version')
    for _ in range(4):take(take(1)[0])
    prefix=raw[:offset];nt=struct.unpack('<H',take(2))[0]
    if nt>4096:raise ValueError('Too many NIF block types')
    types=[]
    for _ in range(nt):
        n=u32()
        if n>256:raise ValueError('Oversized NIF type')
        types.append(take(n).decode('ascii'))
    indices=list(struct.unpack('<'+str(count)+'H',take(count*2)));sizes=list(struct.unpack('<'+str(count)+'I',take(count*4)))
    ns=u32();max_len=u32()
    if ns>100000 or max_len>1024*1024:raise ValueError('Oversized NIF string table')
    strings=[]
    for _ in range(ns):
        n=u32()
        if n>max_len:raise ValueError('NIF string exceeds declared maximum')
        strings.append(take(n))
    groups=u32()
    if groups:raise ValueError('Grouped NIF is outside skeleton authoring format')
    blocks=[]
    for kind,size in zip(indices,sizes):
        if kind>=len(types):raise ValueError('NIF block type index out of range')
        blocks.append((types[kind],take(size)))
    footer=raw[offset:]
    if footer!=struct.pack('<II',1,0):raise ValueError('Expected one NIF root at block zero')
    return prefix,count_offset,strings,blocks,footer


def _nif_write(parts,strings,blocks):
    prefix,count_offset,_,_,footer=parts;prefix=bytearray(prefix);struct.pack_into('<I',prefix,count_offset,len(blocks));types=list(dict.fromkeys(t for t,b in blocks))
    raw=bytes(prefix)+struct.pack('<H',len(types))
    raw+=b''.join(struct.pack('<I',len(t))+t.encode('ascii') for t in types)
    raw+=struct.pack('<'+str(len(blocks))+'H',*(types.index(t) for t,b in blocks))+struct.pack('<'+str(len(blocks))+'I',*(len(b) for t,b in blocks))
    raw+=struct.pack('<II',len(strings),max(map(len,strings),default=0))+b''.join(struct.pack('<I',len(s))+s for s in strings)+struct.pack('<I',0)
    return raw+b''.join(b for t,b in blocks)+footer


def _nif_node(name,pose,children,collision=-1,extras=()):
    r=_rot(pose['rotation']);values=pose['translation']+[v for row in r for v in row]+[1.]
    return struct.pack('<II',name,len(extras))+struct.pack('<'+str(len(extras))+'I',*extras)+struct.pack('<iI',-1,14)+struct.pack('<13f',*values)+struct.pack('<iI',collision,len(children))+struct.pack('<'+str(len(children))+'I',*children)


def _build_nif(original,rig,spec,ragdoll,controller):
    parts=_nif_parts(original);oldstrings=parts[2];oldblocks=parts[3];strings=[]
    def string(s):
        s=s.encode('utf-8')
        if s not in strings:strings.append(s)
        return strings.index(s)
    bones=rig['bones'];bodies=spec['bodies'];n=len(bones);nb=len(bodies)
    root_name=string('Skeleton.nif');bsx=string('BSX');bound=string('BBX');lod=string('BSBoneLOD');boneids={name:4+i for i,name in enumerate(bones)}
    for name in bones:string(name)
    bumpername=string('CharacterBumper');controllername=string('CharacterController')
    collision_start=4+n;rag_id=collision_start+nb;bumper_id=rag_id+1;controller_id=rag_id+2;ctrlps_id=rag_id+3;bumper_col=rag_id+4;controller_col=rag_id+5
    blocks=[('NiNode',_nif_node(root_name,IDENTITY_POSE,[4,bumper_id,controller_id],extras=[1,2,3])),('BSXFlags',struct.pack('<II',bsx,198))]
    # Skeleton bounds must contain the collision radii, not just joint pivots.
    # The conservative padding also leaves room for flesh beyond unweighted tips.
    world=world_poses(rig);points=[p for r,p in world];padding=max(spec['controller']['radius'],*(b['radius'] for b in bodies))
    center=spec['controller']['center'];extent=[spec['controller']['radius']]*2+[spec['controller']['height']/2]
    lo=[min(min(v[i] for v in points)-padding,center[i]-extent[i]) for i in range(3)]
    hi=[max(max(v[i] for v in points)+padding,center[i]+extent[i]) for i in range(3)]
    from havok_capsule import body_capsules
    for body in body_capsules(controller):
        shape=body['shape'];rotation=_rot(body['rotation']);position=body['position'];radius=shape['radius']*1.0101
        for endpoint in (shape['a'],shape['b']):
            world=[(a+b)*HAVOK_SCALE for a,b in zip(_mv(rotation,endpoint),position)]
            lo=[min(a,b-radius*HAVOK_SCALE) for a,b in zip(lo,world)]
            hi=[max(a,b+radius*HAVOK_SCALE) for a,b in zip(hi,world)]
    blocks.append(('BSBound',struct.pack('<I6f',bound,*[(a+b)/2 for a,b in zip(lo,hi)],*[(b-a)/2 for a,b in zip(lo,hi)])))
    blocks.append(('BSBoneLODExtraData',struct.pack('<IIII',lod,1,2000,string(bones[0]))))
    bodymap={b['bone']:i for i,b in enumerate(bodies)}
    for i,name in enumerate(bones):
        children=[4+j for j,p in enumerate(rig['parents']) if p==i]
        blocks.append(('NiNode',_nif_node(string(name),rig['reference_pose'][i],children,collision_start+bodymap[name] if name in bodymap else -1)))
    for i,b in enumerate(bodies):blocks.append(('bhkNPCollisionObject',struct.pack('<IHII',boneids[b['bone']],128,rag_id,i)))
    blocks.append(('bhkRagdollSystem',struct.pack('<I',len(ragdoll))+ragdoll))
    blocks.extend([('NiNode',_nif_node(bumpername,IDENTITY_POSE,[],bumper_col)),('NiNode',_nif_node(controllername,IDENTITY_POSE,[],controller_col)),('bhkPhysicsSystem',struct.pack('<I',len(controller))+controller),('bhkNPCollisionObject',struct.pack('<IHII',bumper_id,128,ctrlps_id,0)),('bhkNPCollisionObject',struct.pack('<IHII',controller_id,128,ctrlps_id,1))])
    return _nif_write(parts,strings,blocks)


def build(profile_path,spec_path,output,donor='molerat'):
    """Build an immutable native skeleton bundle in a fresh, non-Data folder."""
    from pipeline import game_directory
    output=Path(output).resolve();profile_path=Path(profile_path).resolve();spec_path=Path(spec_path).resolve()
    if output.is_relative_to((game_directory()/'Data').resolve()) or profile_path.is_relative_to(output) or spec_path.is_relative_to(output):raise ValueError('Native rig output must be separate from game Data and all inputs')
    if output.exists() and any(output.iterdir()):raise FileExistsError('Choose a fresh native rig output folder')
    rig=profile(profile_path);spec=physics_spec(spec_path,rig)
    backend=Path(__file__).resolve();dependencies=[backend,backend.with_name('havok_capsule.py'),backend.with_name('validate_hkx.py'),backend.with_name('installation.py'),backend.with_name('behavior_pipeline.py'),backend.with_name('config.json')]
    input_hashes={str(p):digest(p) for p in [profile_path,spec_path,*dependencies]}
    output.mkdir(parents=True,exist_ok=True);work=output/'.native-rig-work';template,tools=_template(work,donor)
    skeleton,decoded=_pack_checked(_build_tree(template,rig,spec,1),work/'Skeleton.xml',tools)
    physical,physical_tree=_pack_checked(_build_tree(template,rig,spec,1/HAVOK_SCALE,True),work/'PhysicalRagdoll.xml',tools)
    from creature_registration import _asset
    original=_asset('Actors/'+donor+'/CharacterAssets/Skeleton.nif');parts=_nif_parts(original)
    controllers=[b for t,b in parts[3] if t=='bhkPhysicsSystem']
    if len(controllers)!=1:raise ValueError('Donor must expose one native controller system')
    controller=work/'ControllerTemplate.hkx';write(controller,controllers[0][4:]);controller_tree=ET.parse(_java(tools,'unpack',controller)).getroot()
    control,_=_pack_checked(_controller_tree(controller_tree,spec),work/'CharacterController.xml',tools)
    write(output/'Skeleton.hkx',skeleton.read_bytes());write(output/'Skeleton.nif',_build_nif(original,rig,spec,physical.read_bytes(),control.read_bytes()))
    if any(digest(p)!=v for p,v in input_hashes.items()):raise ValueError('Rig inputs changed while building')
    receipt=dict(kind='native_creature_rig',version=VERSION,donor=donor,profile=str(profile_path),spec=str(spec_path),inputs=input_hashes,
                 files={name:digest(output/name) for name in ('Skeleton.hkx','Skeleton.nif')},bone_count=len(rig['bones']),body_count=len(spec['bodies']),constraint_count=len(spec['bodies'])-1,
                 physical_order=[b['bone'] for b in spec['bodies']],controller=spec['controller'],gameplay_verified=False,
                 capabilities='New animation hierarchy/rest pose and authored capsule ragdoll tree; existing behavior graphs impose separate semantic bone/index requirements',
                 tools={k:{'path':str(tools[k]),'sha256':digest(tools[k])} for k in ('java','jar','reader')},
                 templates={name:__import__('hashlib').sha256(_asset('Actors/'+donor+'/CharacterAssets/Skeleton.'+name)).hexdigest() for name in ('nif','hkx')},
                 readback_xml=str(work/'readback/Skeleton.xml'))
    path=output/'native-rig.json';write(path,json.dumps(receipt,indent=2).encode());result=audit(path)
    if not result['ok']:raise ValueError('; '.join(result['errors']))
    receipt['audit']=result;write(path,json.dumps(receipt,indent=2).encode());return receipt


def audit(receipt):
    """Audit current binary skeleton/physical payloads, links, counts and rig identity."""
    path=Path(receipt).resolve();result=dict(ok=False,errors=[],gameplay_verified=False);temporary=None
    try:
        value=_load(path)
        if value.get('kind')!='native_creature_rig' or value.get('version')!=VERSION:raise ValueError('Unsupported native rig receipt')
        rig=profile(value['profile']);spec=physics_spec(value['spec'],rig)
        required=[str(Path(value[k]).resolve()) for k in ('profile','spec')]+[str(Path(__file__).resolve())]
        if any(name not in value['inputs'] for name in required):raise ValueError('Native rig receipt omits a required input identity')
        for filename,sha in value['inputs'].items():
            if digest(filename)!=sha:raise ValueError('Native rig source changed: '+filename)
        for tool in value['tools'].values():
            if digest(tool['path'])!=tool['sha256']:raise ValueError('Native rig compiler/reader changed')
        for name in ('Skeleton.hkx','Skeleton.nif'):
            if digest(path.parent/name)!=value['files'][name]:raise ValueError('Native rig output changed: '+name)
        from validate_hkx import load_reader
        from dataclasses import asdict
        from creature_registration import _pose_equal
        reader=load_reader();skeleton=reader.load_fo4_skeleton(str(path.parent/'Skeleton.hkx'))
        if skeleton is None or skeleton.bones!=rig['bones'] or skeleton.parents!=rig['parents'] or not _pose_equal(asdict(skeleton)['reference_pose'],rig['reference_pose']):raise ValueError('Current native animation skeleton disagrees with authored rig')
        parts=_nif_parts((path.parent/'Skeleton.nif').read_bytes());strings=parts[2];blocks=parts[3];nodes={}
        for i,(kind,raw) in enumerate(blocks):
            if kind!='NiNode':continue
            name_id,extras=struct.unpack_from('<II',raw);offset=16+extras*4
            if name_id>=len(strings) or len(raw)<offset+60:raise ValueError('Invalid native skeleton node')
            name=strings[name_id].decode('utf-8');values=struct.unpack_from('<13f',raw,offset);collision,count=struct.unpack_from('<iI',raw,offset+52)
            if len(raw)!=offset+60+count*4:raise ValueError('Node child array is truncated')
            children=list(struct.unpack_from('<'+str(count)+'I',raw,offset+60));nodes[name]=(i,values,collision,children)
        for i,name in enumerate(rig['bones']):
            node=nodes.get(name)
            if node is None:raise ValueError('Physical NIF is missing an animation bone')
            pose=rig['reference_pose'][i];expected=pose['translation']+[v for row in _rot(pose['rotation']) for v in row]+[1]
            if max(abs(a-b) for a,b in zip(expected,node[1]))>.001:raise ValueError('Physical NIF rest pose disagrees: '+name)
            parent=rig['parents'][i]
            if parent>=0 and node[0] not in nodes[rig['bones'][parent]][3]:raise ValueError('Physical NIF hierarchy disagrees')
        physics=[(i,t,b) for i,(t,b) in enumerate(blocks) if t in ('bhkRagdollSystem','bhkPhysicsSystem')]
        if [t for _,t,_ in physics]!=['bhkRagdollSystem','bhkPhysicsSystem']:raise ValueError('Native NIF ragdoll/controller systems are missing')
        for i,b in enumerate(spec['bodies']):
            node=nodes[b['bone']];collision=node[2]
            if not 0<=collision<len(blocks) or blocks[collision][0]!='bhkNPCollisionObject':raise ValueError('Physical bone has no native collision object')
            target,flags,data,body=struct.unpack('<IHII',blocks[collision][1])
            if (target,flags,data,body)!=(node[0],128,physics[0][0],i):raise ValueError('Native ragdoll body mapping disagrees')
        # Independently decode the actual binary arrays via HKXPack, never the
        # builder's input XML or a stored success flag.
        temporary=tempfile.TemporaryDirectory(prefix='fap-native-rig-audit-');work=Path(temporary.name);tools=_tools();template,_=_template(work,value['donor'])
        from creature_registration import _asset
        for name,sha in value['templates'].items():
            if __import__('hashlib').sha256(_asset('Actors/'+value['donor']+'/CharacterAssets/Skeleton.'+name)).hexdigest()!=sha:raise ValueError('Native class template changed')
        original_parts=_nif_parts(_asset('Actors/'+value['donor']+'/CharacterAssets/Skeleton.nif'))
        if (path.parent/'Skeleton.nif').read_bytes()!=_build_nif(_asset('Actors/'+value['donor']+'/CharacterAssets/Skeleton.nif'),rig,spec,physics[0][2][4:],physics[1][2][4:]):raise ValueError('Native NIF nodes, controllers, bounds or collision assignments differ from authored rig')
        controller_template=next(raw for cls,raw in original_parts[3] if cls=='bhkPhysicsSystem')
        ctl=work/'ControllerTemplate.hkx';write(ctl,controller_template[4:]);controller_tree=ET.parse(_java(tools,'unpack',ctl)).getroot()
        for label,raw,scale in [('Skeleton',(path.parent/'Skeleton.hkx').read_bytes(),1),('Ragdoll',physics[0][2][4:],1/HAVOK_SCALE),('Controller',physics[1][2][4:],1/HAVOK_SCALE)]:
            source=work/(label+'.hkx');write(source,raw);tree=ET.parse(_java(tools,'unpack',source)).getroot();objs=_objects(tree)
            expected_tree=_controller_tree(controller_tree,spec) if label=='Controller' else _build_tree(template,rig,spec,scale,label=='Ragdoll')
            import havok_capsule
            expected_capsules=[(_floats(_p(o,'a').text)[:3],_floats(_p(o,'b').text)[:3],float(_p(o,'convexRadius').text)) for o in expected_tree.find('hksection') if o.get('class')=='hknpCapsuleShape']
            havok_capsule.audit(raw,expected_capsules)
            if not _semantic_equal(expected_tree,tree):raise ValueError('Current native '+label+' differs from authored skeleton, geometry, masses, joint frames/limits or mappings')
            if label=='Controller':
                ps=tree.find('.//hkobject[@class="hknpPhysicsSystemData"]')
                if ps is None or len(_p(ps,'bodyCinfos'))!=2:raise ValueError('Controller capsule system is invalid')
                for row in _p(ps,'bodyCinfos'):
                    shape=objs[_p(row,'shape').text]
                    if shape.get('class')!='hknpCapsuleShape' or float(_p(shape,'convexRadius').text)<=0:raise ValueError('Controller lacks a positive capsule')
                continue
            rd=tree.find('.//hkobject[@class="hknpRagdollData"]')
            if rd is None or len(_p(rd,'bodyCinfos'))!=len(spec['bodies']) or len(_p(rd,'constraintCinfos'))!=len(spec['bodies'])-1:raise ValueError('Native ragdoll is incomplete')
            bodies=list(_p(rd,'bodyCinfos'));motions=list(_p(rd,'motionCinfos'));world=world_poses(rig);by_name=dict(zip(rig['bones'],world))
            for i,(body,authored) in enumerate(zip(bodies,spec['bodies'])):
                if _p(body,'name').text!='Ragdoll_'+authored['bone'] or int(_p(body,'motionId').text)!=i:raise ValueError('Body order or motion identity changed')
                shape=objs[_p(body,'shape').text]
                if shape.get('class')!='hknpCapsuleShape' or abs(float(_p(shape,'convexRadius').text)-authored['radius']*scale)>.001:raise ValueError('Native capsule dimensions changed')
                if abs(float(_p(motions[i],'inverseMass').text)-1/authored['mass'])>.0001:raise ValueError('Native body mass changed')
                expected=[v*scale for v in by_name[authored['bone']][1]]
                if max(abs(a-b) for a,b in zip(_floats(_p(body,'position').text)[:3],expected))>.001:raise ValueError('Native body position disagrees')
                if i:
                    c=list(_p(rd,'constraintCinfos'))[i-1];parent=next(j for j,b in enumerate(spec['bodies']) if b['bone']==authored['parent'])
                    if int(_p(c,'bodyA').text)!=i or int(_p(c,'bodyB').text)!=parent:raise ValueError('Ragdoll constraint does not connect authored tree')
            if label=='Skeleton':
                mappers=tree.findall('.//hksection/hkobject[@class="hkaSkeletonMapper"]')
                if len(mappers)!=2:raise ValueError('Native skeleton needs both ragdoll mappers')
                for forward,mapper in zip((True,False),mappers):
                    rows=list(_p(_p(mapper,'mapping')[0],'simpleMappings'))
                    if len(rows)!=len(spec['bodies']):raise ValueError('Ragdoll mapper is incomplete')
                    for i,(row,body) in enumerate(zip(rows,spec['bodies'])):
                        index=rig['bones'].index(body['bone'])
                        if (int(_p(row,'boneA').text),int(_p(row,'boneB').text))!=((index,i) if forward else (i,index)):raise ValueError('Ragdoll mapper uses wrong bone indices')
        result.update(ok=True,bone_count=len(rig['bones']),body_count=len(spec['bodies']),constraint_count=len(spec['bodies'])-1,physical_order=[b['bone'] for b in spec['bodies']],controller=spec['controller'],files=dict(value['files']),donor=value['donor'],profile=value['profile'],spec=value['spec'])
    except (ValueError,OSError,RuntimeError,KeyError,TypeError,StopIteration,struct.error,ET.ParseError,subprocess.SubprocessError) as error:result['errors'].append(str(error))
    finally:
        if temporary is not None:temporary.cleanup()
    return result


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('defaults');p.add_argument('profile');p.add_argument('output')
    p=sub.add_parser('build');p.add_argument('profile');p.add_argument('spec');p.add_argument('output')
    p=sub.add_parser('audit');p.add_argument('receipt')
    args=parser.parse_args()
    if args.command=='defaults':
        if Path(args.output).exists():raise FileExistsError(args.output)
        value=default_spec(args.profile);write(args.output,json.dumps(value,indent=2).encode())
    elif args.command=='build':value=build(args.profile,args.spec,args.output)
    else:value=audit(args.receipt)
    print(json.dumps(value,indent=2))
