"""FO4 capsule support data with real field-relative hkRelArray descriptors.

HKXPack's inherited hkRelArray codec uses the object base and count-minus-one.
It is unsuitable for native collision support arrays. This bounded codec owns
that layout directly; its descriptors match the installed game's capsules.
"""
import math
import struct

SHAPE_SIZE=0x1B0
FLOAT_MAX=struct.unpack('<f',bytes.fromhex('ffff7f7f'))[0]
ARRAYS=((0x30,0x70,8,16),(0x40,0xF0,8,16),(0x44,0x170,6,4),(0x48,0x190,24,1))
FACES=((0,4,6,2),(1,3,7,5),(0,1,5,4),(2,6,7,3),(0,2,3,1),(4,5,7,6))


def _vector(value):
    if len(value)!=3 or any(not math.isfinite(float(v)) or abs(v)>1e7 for v in value):raise ValueError('Invalid capsule endpoint')
    return [float(v) for v in value]


def encode(a,b,radius):
    """Native hknpCapsuleShape including complete convex support hull arrays."""
    a,b=_vector(a),_vector(b);radius=float(radius)
    if not math.isfinite(radius) or not 0<radius<=1e7:raise ValueError('Invalid capsule radius')
    # Vanilla capsules retain a small nondegenerate convex core around their
    # analytic segment (approximately one percent of radius), with eight support
    # vertices, six faces and two disabled SIMD padding planes.
    padding=max(radius*.0101,1e-7)
    low=[min(x,y)-padding for x,y in zip(a,b)];high=[max(x,y)+padding for x,y in zip(a,b)]
    vertices=[[high[axis] if i&(1<<axis) else low[axis] for axis in range(3)] for i in range(8)]
    planes=[(-1,0,0,low[0]),(1,0,0,-high[0]),(0,-1,0,low[1]),(0,1,0,-high[1]),(0,0,-1,low[2]),(0,0,1,-high[2]),(0,0,0,-FLOAT_MAX),(0,0,0,-FLOAT_MAX)]
    raw=bytearray(SHAPE_SIZE)
    struct.pack_into('<If',raw,0x10,0x010001C3,radius)
    for field,target,count,width in ARRAYS:struct.pack_into('<HH',raw,field,count,target-field)
    struct.pack_into('<4f',raw,0x50,*a,0);struct.pack_into('<4f',raw,0x60,*b,0)
    for i,vertex in enumerate(vertices):struct.pack_into('<3fI',raw,0x70+i*16,*vertex,0x3F000000|i)
    for i,plane in enumerate(planes):struct.pack_into('<4f',raw,0xF0+i*16,*plane)
    indices=[]
    for i,face in enumerate(FACES):
        # Native minHalfAngle=4 is the vanilla capsule box's right-angle code.
        struct.pack_into('<HBB',raw,0x170+i*4,len(indices),len(face),4);indices.extend(face)
    raw[0x190:0x190+24]=bytes(indices)
    decode(bytes(raw))
    return bytes(raw)


def decode(raw):
    """Reject missing/out-of-object arrays before any native collision use."""
    if not 0x70<=len(raw)<=65536:raise ValueError('Truncated/oversized native capsule')
    if struct.unpack_from('<I',raw,0x10)[0]!=0x010001C3:raise ValueError('Unsupported capsule shape flags')
    radius=struct.unpack_from('<f',raw,0x14)[0]
    if not math.isfinite(radius) or radius<=0:raise ValueError('Capsule radius must be finite and positive')
    a=list(struct.unpack_from('<3f',raw,0x50));b=list(struct.unpack_from('<3f',raw,0x60))
    _vector(a);_vector(b);ranges=[];descriptors=[]
    for field,expected,count,width in ARRAYS:
        n,relative=struct.unpack_from('<HH',raw,field);target=field+relative
        if n!=count or target<0x70 or target+n*width>len(raw):raise ValueError('Native capsule hkRelArray count/target exceeds its object')
        ranges.append((target,target+n*width));descriptors.append(dict(field=field,count=n,target=target,width=width))
    if any(max(a,c)<min(b,d) for i,(a,b) in enumerate(ranges) for c,d in ranges[i+1:]):raise ValueError('Native capsule support arrays overlap')
    verts=[]
    for i in range(8):
        x,y,z,w=struct.unpack_from('<3fI',raw,descriptors[0]['target']+16*i)
        if w!=0x3F000000|i or not all(math.isfinite(v) for v in (x,y,z)):raise ValueError('Native capsule support vertex/index encoding is invalid')
        verts.append([x,y,z])
    planes=[list(struct.unpack_from('<4f',raw,descriptors[1]['target']+16*i)) for i in range(8)]
    faces=[];indices=list(raw[descriptors[3]['target']:descriptors[3]['target']+24])
    if any(i>=8 for i in indices):raise ValueError('Native capsule face vertex index is out of bounds')
    for i in range(6):
        first,count,angle=struct.unpack_from('<HBB',raw,descriptors[2]['target']+4*i)
        if count!=4 or first+count>24:raise ValueError('Native capsule face index range is invalid')
        face=indices[first:first+count];normal=planes[i][:3];distance=planes[i][3]
        if any(not math.isfinite(v) for v in planes[i]) or abs(sum(v*v for v in normal)-1)>.001:raise ValueError('Native capsule hull plane is not normalized')
        tolerance=max(2e-5,max(abs(v) for vertex in verts for v in vertex)*2e-5)
        signed=lambda p:sum(x*y for x,y in zip(normal,p))+distance
        if any(signed(v)>tolerance for v in verts) or any(abs(signed(verts[j]))>tolerance for j in face):raise ValueError('Native capsule hull face/plane does not bound its vertices')
        edge1=[verts[face[1]][j]-verts[face[0]][j] for j in range(3)];edge2=[verts[face[2]][j]-verts[face[0]][j] for j in range(3)]
        cross=[edge1[1]*edge2[2]-edge1[2]*edge2[1],edge1[2]*edge2[0]-edge1[0]*edge2[2],edge1[0]*edge2[1]-edge1[1]*edge2[0]]
        if sum(x*y for x,y in zip(cross,normal))<=0:raise ValueError('Native capsule face winding is inward or degenerate')
        if signed(a)>tolerance or signed(b)>tolerance:raise ValueError('Capsule segment lies outside its convex core')
        faces.append(dict(first=first,count=count,min_half_angle=angle))
    if any(p[:3]!=[0,0,0] or p[3]>-1e30 for p in planes[6:]):raise ValueError('Native capsule SIMD padding planes are active')
    return dict(radius=radius,a=a,b=b,descriptors=descriptors,vertices=verts,planes=planes,faces=faces,indices=indices)


def packfile(raw):
    """Read bounded v11 sections and virtual object identities, including 0x40 headers."""
    if len(raw)<256 or len(raw)>128*1024*1024 or raw[:8]!=bytes.fromhex('57e0e05710c0c010') or struct.unpack_from('<I',raw,12)[0]!=11 or raw[16:18]!=b'\x08\x01' or raw[40:56].split(b'\0')[0]!=b'hk_2014.1.0-r1':raise ValueError('Unsupported native Havok packfile')
    if struct.unpack_from('<I',raw,20)[0]!=3:raise ValueError('Expected three Havok sections')
    table=64+struct.unpack_from('<H',raw,62)[0]
    if table not in (64,80):raise ValueError('Unsupported Havok section table')
    sections={}
    for i in range(3):
        offset=table+i*64
        if offset+64>len(raw):raise ValueError('Truncated Havok section table')
        name=raw[offset:offset+16].split(b'\0')[0].decode('ascii');start=struct.unpack_from('<I',raw,offset+20)[0]
        bounds=struct.unpack_from('<6I',raw,offset+24)
        if list(bounds)!=sorted(bounds) or start+max(bounds)>len(raw):raise ValueError('Havok section bounds escape file')
        sections[name]=(start,bounds)
    ds,db=sections['__data__'];cs,cb=sections['__classnames__'];objects=[]
    for offset in range(ds+db[2],ds+db[3]-11,12):
        rel,section,name=struct.unpack_from('<III',raw,offset)
        if rel==0xffffffff:continue
        if section!=0 or rel>=db[0] or name>=cb[0]:raise ValueError('Havok virtual fixup escapes section')
        begin=cs+name;end=raw.find(b'\0',begin,cs+cb[0])
        if end<0:raise ValueError('Unterminated Havok class name')
        objects.append((rel,raw[begin:end].decode('ascii')))
    if len({rel for rel,cls in objects})!=len(objects):raise ValueError('Duplicate Havok object offset')
    return sections,objects


def patch(raw,authored):
    """Replace reserved capsule objects without shifting payloads or fixups."""
    sections,objects=packfile(raw);ds,db=sections['__data__'];caps=[(rel,cls) for rel,cls in objects if cls=='hknpCapsuleShape']
    if len(caps)!=len(authored):raise ValueError('Native capsule count differs from authored setup')
    raw=bytearray(raw);ordered=sorted(rel for rel,cls in objects)+[db[0]]
    for (rel,cls),(a,b,radius) in zip(caps,authored):
        end=next(v for v in ordered if v>rel);blob=encode(a,b,radius)
        if end-rel<len(blob):raise ValueError('Packer did not reserve complete native capsule support data')
        # Capsules must have no external payload pointers; their own arrays are
        # field-relative and wholly contained in this reserved object extent.
        for begin,finish,width in ((db[0],db[1],8),(db[1],db[2],12)):
            for offset in range(ds+begin,ds+finish-width+1,width):
                source=struct.unpack_from('<I',raw,offset)[0]
                if rel<=source<end:raise ValueError('Unexpected external capsule fixup')
        raw[ds+rel:ds+end]=blob+bytes(end-rel-len(blob))
    return bytes(raw)


def audit(raw,authored=None):
    sections,objects=packfile(raw);ds,db=sections['__data__'];ordered=sorted(rel for rel,cls in objects)+[db[0]];result=[]
    for rel,cls in objects:
        if cls!='hknpCapsuleShape':continue
        end=next(v for v in ordered if v>rel);decoded=decode(raw[ds+rel:ds+end]);decoded['offset']=rel;result.append(decoded)
    if authored is not None:
        if len(result)!=len(authored):raise ValueError('Native capsule count differs from authored setup')
        for decoded,(a,b,radius) in zip(result,authored):
            expected=decode(encode(a,b,radius))
            for field in ('a','b','radius','vertices','planes','faces','indices','descriptors'):
                if decoded[field]!=expected[field]:raise ValueError('Native capsule support geometry differs from authored data')
    return result


def body_capsules(raw):
    """Read actual body transforms and capsule pointers from a native system."""
    sections,objects=packfile(raw);ds,db=sections['__data__'];local={};global_={}
    for offset in range(ds+db[0],ds+db[1]-7,8):
        source,target=struct.unpack_from('<II',raw,offset)
        if source!=0xffffffff:local[source]=target
    for offset in range(ds+db[1],ds+db[2]-11,12):
        source,section,target=struct.unpack_from('<III',raw,offset)
        if source!=0xffffffff:
            if section!=2:raise ValueError('Physics pointer leaves the native data section')
            global_[source]=target
    systems=[rel for rel,cls in objects if cls in ('hknpPhysicsSystemData','hknpRagdollData')]
    if len(systems)!=1:raise ValueError('Expected one native physics system')
    system=systems[0];count=struct.unpack_from('<I',raw,ds+system+0x48)[0];array=local.get(system+0x40)
    if not 1<=count<=128 or array is None or array+count*0x60>db[0]:raise ValueError('Native body array is out of bounds')
    shapes={c['offset']:c for c in audit(raw)};result=[]
    for i in range(count):
        body=array+i*0x60;shape=shapes.get(global_.get(body))
        if shape is None:raise ValueError('Native body does not reference a checked capsule')
        position=list(struct.unpack_from('<3f',raw,ds+body+0x30));rotation=list(struct.unpack_from('<4f',raw,ds+body+0x40))
        if any(not math.isfinite(v) for v in position+rotation) or abs(sum(v*v for v in rotation)-1)>.001:raise ValueError('Native body transform is invalid')
        result.append(dict(index=i,position=position,rotation=rotation,shape=shape))
    return result
