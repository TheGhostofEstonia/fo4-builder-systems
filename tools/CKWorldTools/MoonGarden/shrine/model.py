"""Editable Blender model and native FO4 export of the garden clock fountain."""
import bpy
import bmesh
import io
import json
import math
import random
import struct
import sys
from pathlib import Path, PureWindowsPath
from mathutils import Vector
from math import sin, cos, pi, tau
from texture_workshop import nif_export, nif_collision
from fo4_weapon_workshop import publish
from fo4_effect_workshop import native

HERE=Path(__file__).resolve().parent
GAME=HERE.parents[3]
STAGE=HERE.parent/'stage'
DATA=STAGE/'Data'
DEST=DATA/'Meshes/MoonGarden/Shrine'
DEST.mkdir(exist_ok=True,parents=True)
sys.path.insert(0,str(GAME/'Tools/FalloutAnimationPipeline'))
sys.path.insert(0,str(HERE))
codec=native.dependencies(GAME)
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
scene=bpy.context.scene
lib=nif_export._library()
pack,unpack,units=nif_collision.preflight(lib)
scene.unit_settings.scale_length=1/units
rng=random.Random(51082)
materials={}
for path in sorted((HERE/'surfaces').glob('*_d.png')):
    name=path.stem[:-2]
    mat=bpy.data.materials.new(name)
    mat.use_nodes=True
    mat.fo4_weapon_bgsm='MoonGarden/Shrine/'+name+'.bgsm'
    nodes=mat.node_tree.nodes
    shader=nodes.get('Principled BSDF')
    tex=nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(path));tex.image.pack()
    mat.node_tree.links.new(tex.outputs['Color'],shader.inputs['Base Color'])
    bump=nodes.new('ShaderNodeTexImage');bump.image=bpy.data.images.load(str(path.with_name(name+'_n.png')))
    bump.image.colorspace_settings.name='Non-Color';bump.image.pack()
    normal=nodes.new('ShaderNodeNormalMap')
    mat.node_tree.links.new(bump.outputs['Color'],normal.inputs['Color'])
    mat.node_tree.links.new(normal.outputs['Normal'],shader.inputs['Normal'])
    metal=name in ('Gold','Bronze')
    shader.inputs['Metallic'].default_value=.84 if metal else .04
    shader.inputs['Roughness'].default_value={'Fur':.87,'Velour':.83,'Water':.14,'Onyx':.1,'Gold':.25,'Granite':.66,'Bronze':.39,'Garnet':.69}.get(name,.48)
    if name=='Garnet':shader.inputs['Specular IOR Level'].default_value=.21
    if name in ('Fur','Velour','Garnet'):
        shader.inputs['Sheen Weight'].default_value=.25 if name!='Garnet' else .085
    if name=='Crystal':
        mat.node_tree.links.new(tex.outputs['Color'],shader.inputs['Emission Color'])
        shader.inputs['Emission Strength'].default_value=2.3
    materials[name]=mat

def collection(name):
    c=bpy.data.collections.new(name);scene.collection.children.link(c);return c
font=collection('01  •  Stone shrine and offerings')
hour=collection('02  •  Hour hand')
minute=collection('03  •  Minute hand')
flow=collection('04  •  Fountain water')
architecture=collection('05  •  Open stone sanctuary')
target=font

def mesh(name,verts,faces,mat,smooth=True,uvs=None):
    me=bpy.data.meshes.new(name);me.from_pydata(verts,[],faces);me.update()
    layer=me.uv_layers.new(name='Surface')
    for face in me.polygons:
        face.use_smooth=smooth
        axis=max(range(3),key=lambda j:abs(face.normal[j]))
        for li in face.loop_indices:
            i=me.loops[li].vertex_index
            x,y,z=me.vertices[i].co
            layer.data[li].uv=uvs[i] if uvs else ((y if axis==0 else x)/36,(y if axis==2 else z)/36)
    obj=bpy.data.objects.new(name,me);target.objects.link(obj);me.materials.append(materials[mat]);return obj

def band(name,profile,mat,n=112,loc=(0,0,0),flute=0):
    verts=[];faces=[]
    for row,(radius,z) in enumerate(profile):
        for j in range(n):
            a=tau*j/n
            r=radius*(1+.018*cos(12*a)) if flute and row not in (0,len(profile)-1) else radius
            verts.append((loc[0]+r*cos(a),loc[1]+r*sin(a),loc[2]+z))
    for i in range(len(profile)-1):
        for j in range(n):
            a=i*n+j;b=i*n+(j+1)%n;faces.append((a,b,b+n,a+n))
    # Cap only the ends; for an annular part the two loops coincide explicitly.
    if profile[-1]!=profile[0]:
        faces.extend([tuple(reversed(range(n))),tuple(range((len(profile)-1)*n,len(profile)*n))])
    return mesh(name,verts,faces,mat)

def tube(name,points,radii,mat,n=10):
    vs=[];fs=[];uv=[]
    for k,p in enumerate(points):
        p=Vector(p)
        axis=Vector(points[min(k+1,len(points)-1)])-Vector(points[max(k-1,0)])
        axis.normalize();seed=Vector((0,0,1)) if abs(axis.z)<.88 else Vector((1,0,0))
        right=axis.cross(seed).normalized();up=axis.cross(right)
        for s in range(n):
            a=tau*s/n;v=p+radii[k]*(right*cos(a)+up*sin(a));vs.append(v);uv.append((s/n,k/(len(points)-1)))
            if k:
                i=(k-1)*n+s;j=(k-1)*n+(s+1)%n;fs.append((i,j,j+n,i+n))
    fs.extend([tuple(reversed(range(n))),tuple(range(len(vs)-n,len(vs)))])
    return mesh(name,vs,fs,mat,uvs=uv)

def ring(name,r,z,rad,mat,ctr=(0,0)):
    section=5 if r<6 else 8
    segments=max(20,min(112,round(r*2)))
    profile=[(r+rad*cos(tau*j/section),z+rad*sin(tau*j/section)) for j in range(section)]
    return band(name,profile+[profile[0]],mat,segments,(*ctr,0))

def ellipsoid(name,center,rad,mat,rot=(0,0,0),pile=False,segments=32,rings=20):
    # Slightly irregular silhouette on the sewn mohair pieces. Each has a continuous UV domain.
    from mathutils import Euler
    rotation=Euler(rot).to_matrix();verts=[];uv=[];fs=[]
    for j in range(rings+1):
        lat=-pi/2+pi*j/rings
        for s in range(segments+1):
            a=tau*s/segments
            noise=1+(.012*sin(a*7+lat*13)+.007*cos(a*14-lat*9))*cos(lat)**2 if pile else 1
            local=Vector((cos(lat)*cos(a)*rad[0],cos(lat)*sin(a)*rad[1],sin(lat)*rad[2]))
            verts.append(Vector(center)+rotation@(local*noise));uv.append((s/segments,j/rings))
            if s and j:
                i=j*(segments+1)+s;fs.append((i-segments-2,i-segments-1,i,i-1))
    obj=mesh(name,verts,fs,mat,uvs=uv)
    if pile:
        hairs=[];faces=[];coords=[]
        for i in range(round(4.5*max(rad)**2)):
            a=tau*rng.random();z=rng.uniform(-1,1);w=math.sqrt(1-z*z)
            unit=Vector((w*cos(a),w*sin(a),z))
            root=Vector(center)+rotation@Vector([v*r for v,r in zip(unit,rad)])
            normal=(rotation@Vector([v/r for v,r in zip(unit,rad)])).normalized()
            tangent=normal.cross(Vector((.73,.42,.18))).normalized()
            lift=.22+rng.random()*.22;lay=tangent*rng.uniform(-.24,.24)+Vector((.03,-.05,-.13))
            start=len(hairs);base=root+normal*.01;width=rng.uniform(.028,.057)
            hairs.extend((base+tangent*width,base-tangent*width,root+normal*lift+lay))
            faces.append((start,start+1,start+2));coords.extend(((a/tau,(z+1)/2),((a+.035)/tau,(z+1)/2),(a/tau,(z+1.02)/2)))
        mesh(name+' loose pile',hairs,faces,mat,uvs=coords)
    return obj

def text(label,pos,angle):
    curve=bpy.data.curves.new(label,'FONT');curve.body=label;curve.align_x='CENTER';curve.align_y='CENTER'
    curve.font=roman_font;curve.size=15;curve.extrude=.15;curve.bevel_depth=.12;curve.bevel_resolution=2;curve.resolution_u=4
    ob=bpy.data.objects.new('Inlaid numeral '+label,curve);target.objects.link(ob)
    ob.location=pos;ob.rotation_euler.z=angle
    bpy.context.view_layer.objects.active=ob;ob.select_set(True);bpy.ops.object.convert(target='MESH');ob.select_set(False)
    me=ob.data;me.materials.append(materials['Gold']);layer=me.uv_layers.new(name='Surface') if not me.uv_layers else me.uv_layers.active
    for loop in me.loops:
        v=me.vertices[loop.vertex_index].co;layer.data[loop.index].uv=(v.x*.09,v.y*.09)
    return ob

roman_font=bpy.data.fonts.load('C:/Windows/Fonts/constan.ttf')
band('Round hewn plinth',[(124,-3),(132,0),(135,3),(135,8),(131,11),(125,12)],'Granite')
band('Lower basal shadow line',[(119,10),(124,11),(124,13),(120,16)],'Basalt')
band('Scalloped stone drum',[(116,13),(120,16),(118,19),(107,23),(104,31),(103,36),(109,41),(117,45),(119,49)],'Granite',144,flute=1)
band('Flared basin and cut rim',[(116,44),(125,48),(129,53),(130,60),(128,65),(125,66),
                                (99,66),(96,64),(95,57),(87,48),(63,43),(16,42),(16,43),(115,44),(116,44)],'Granite')
band('Polished inscription channel',[(125,65.65),(124,66.4),(99,66.4),(98,65.6),(125,65.65)],'Basalt')
for r,z,rr,m in [(125,65.8,.51,'Gold'),(99,66.45,.56,'Gold'),(130,58,.65,'Bronze'),(121,49.5,.57,'Bronze'),(122,13,.44,'Bronze')]:
    ring('Turned fillet',r,z,rr,m)
for i,number in enumerate(('XII','I','II','III','IV','V','VI','VII','VIII','IX','X','XI')):
    a=tau*i/12
    text(number,(112*sin(a),112*cos(a),66.8),-a)
for i in range(60):
    a=tau*i/60;inner=99.4;outer=103.8 if i%5==0 else 101.9
    tube('Gilt minute mark',[(inner*sin(a),inner*cos(a),66.9),(outer*sin(a),outer*cos(a),66.9)],[.48 if i%5==0 else .22]*2,'Gold',6)
for i in range(12):
    a=tau*(i+.5)/12
    # Small gilded bronze bosses echoed around the exterior fascia.
    ellipsoid('Hammered fascia rivet',(129.8*sin(a),129.8*cos(a),56.4),(1.2,1.2,1.2),'Bronze',segments=12,rings=8)

# Central assembly has a bright, faceted lance under a shallow, rolled offering tray.
band('Spindle foot',[(9,43),(13,48),(13,58),(11,67),(8.2,70),(7,76),(6,79)],'Bronze',64)
band('Spindle collars',[(7.5,73.6),(9,74),(9,77),(7,78)],'Gold',64)
band('Faceted luminous spindle',[(3.7,77),(5.2,82),(3.3,96),(1.1,102)],'Crystal',8)
for i in range(4):
    a=i*pi/2;b=a+.4
    tube('Open bronze claw',[(7*cos(a),7*sin(a),76),(8*cos(b),8*sin(b),83),(9*cos(b),9*sin(b),89),(6*cos(a),6*sin(a),94),(5*cos(a),5*sin(a),100)],[1,.85,.67,.58,.5],'Gold')
band('Offering dish',[(3.5,99),(12,100),(22,100.8),(28,103),(29,105.5),(28.7,106.4),(27.5,106.7),
                       (26.8,105.9),(25,105),(17,104),(1,103.3)],'Bronze',96)
ring('Rolled gold dish edge',28.3,106.3,.50,'Gold')

# The soft toy is seated with forward-facing paw pads and embroidered facial seams.
before_bear=set(font.objects)
ellipsoid('Mohair pear body',(-7,1,115.5),(7.7,5.7,10.7),'Fur',(-.08,0,-.12),True)
ellipsoid('Head gusset',(-7,-.85,129),(8.2,6.6,7.3),'Fur',(-.09,-.05,-.09),True)
for side in (-1,1):
    ellipsoid('Cup ear',(-7+side*6.2,.0,135.2),(3.5,2.1,3.8),'Fur',(0,side*.35,0),True)
    ellipsoid('Folded ear lining',(-7+side*6.5,-1.69,135.3),(2.05,.60,2.45),'Velour',(0,side*.30,0))
    ellipsoid('Drooping arm',(-7+side*7.0,-.4,116.8),(3.05,3.23,7.6),'Fur',(-.32,side*.21,side*.12),True)
    ellipsoid('Hind paw',(-7+side*5.7,-4.2,109.0),(4.33,5.49,4.0),'Fur',(-.3,side*.25,-side*.22),True)
    ellipsoid('Suede sole',(-7+side*6.0,-8.32,109.0),(3.03,1.38,2.61),'Velour',(-.37,side*.18,-side*.22))
    for toe in range(3):
        x=-7+side*6.0+(toe-1)*1.03
        tube('Paw stitch',[(x,-9.20,110.15),(x+.11,-9.66,110.96),(x+.18,-9.34,111.44)],[.07,.095,.06],'Fur',6)
    ellipsoid('Glass eye',(-7+side*3.48,-6.14,130.3),(.91,.67,.94),'Onyx',segments=20,rings=12)
ellipsoid('Clipped muzzle',(-7,-6.11,126.85),(4.07,2.43,2.85),'Velour',(-.08,0,0),True)
ellipsoid('Embroidered nose',(-7,-8.26,128.05),(1.82,.73,1.05),'Onyx')
for s in (-1,1):
    tube('Smile seam',[(-7,-8.48,127.6),(-7,-8.53,126.3),(-7+s*.72,-8.40,125.85),(-7+s*1.52,-8.01,126.12)],[.11,.115,.1,.07],'Onyx',7)
for ob in set(font.objects)-before_bear:ob.location.z-=2.2

# A cut hybrid tea rose with a spiralling, high-centred bud and open reflexed guards.
def point(t):
    return Vector((21-10*t+1.4*sin(t*4),-12+15*t-2.0*sin(t*pi),104.5+35*t))
tvals=[j/20 for j in range(21)]
tube('Curved rose cane',[point(t) for t in tvals],[.57-.14*t for t in tvals],'Foliage',12)
for t in (.16,.35,.55,.72):
    p=point(t);s=-1 if t<.50 else 1
    tube('Hooked prickle',[p,p+Vector((s*.7,.1,-.28)),p+Vector((s*1.28,.25,-.87))],[.31,.28,.015],'Bronze',7)
def leaflet(base,direction,width):
    vec=Vector(direction);unit=vec.normalized()
    across=unit.cross(Vector((.18,-.78,.57))).normalized()
    raised=across.cross(unit).normalized()
    verts=[];uvs=[];faces=[];mid=[]
    for j in range(25):
        t=j/24
        center=base+t*vec+raised*(sin(pi*t)*1.1)
        mid.append(center+raised*.12)
        serr=1 if j%2==0 else .925
        for k in range(5):
            u=k/2-1;w=width*max(.009,sin(pi*t)**.82)*serr
            verts.append(center+u*w*across+raised*((1-abs(u))*.25-.16*abs(u))*sin(pi*t))
            uvs.append(((u+1)/2,t))
            if j and k:
                i=j*5+k;faces.append((i-6,i-5,i,i-1))
    mesh('Serrated rose leaflet',verts,faces,'Foliage',uvs=uvs)
    tube('Leaflet midrib',mid,[.082*(1-j/26)+.014 for j in range(25)],'Foliage',6)
for t,dirn in [(.29,(-9,-2,7)),(.52,(8,2,7)),(.72,(-5,5,4))]:
    b=point(t);d=Vector(dirn)
    tube('Compound leaf petiole',[b,b+d*.45,b+d*.76],[.26,.15,.07],'Foliage')
    for u,h in [(.37,-1),(.48,1),(.78,0)]:
        leaflet(b+d*u,d*.56+Vector((h*4,h*-2,1.2)),1.65 if h else 2.0)
base=point(1)
# Local rose axis faces the approaching viewer rather than the zenith.
axis=Vector((.12,-.60,.79)).normalized();rx=Vector((1,0,0));ry=axis.cross(rx).normalized();rx=ry.cross(axis)
def flower(x,y,z): return base+rx*x+ry*y+axis*z
for s in range(5):
    a=tau*s/5;tip=flower(4.5*cos(a),4.5*sin(a),.8)
    verts=[flower(0,0,1.9),flower(2.6*cos(a-.30),2.6*sin(a-.30),1.2),tip,flower(2.6*cos(a+.30),2.6*sin(a+.30),1.2)]
    mesh('Calyx lance',verts,[(0,1,2,3)],'Foliage',uvs=[(.5,0),(0,.5),(.5,1),(1,.5)])
ellipsoid('Rose hip',base+axis*.67,(1.9,1.7,1.9),'Foliage')
whorls=[7,7,6,6,5,3,2]
petals=[(k,i,count) for k,count in enumerate(whorls) for i in range(count)]
for j,(k,i,count) in enumerate(petals):
    layer=k/(len(whorls)-1);a=i*tau/count+k*2.15+rng.uniform(-.05,.05)
    spread=5.65*(1-layer)**.79+.90
    width=(pi/count)*1.48;phase=rng.uniform(-1,1)
    verts=[];uvs=[];faces=[]
    for h in range(9):
        t=h/8
        for k in range(13):
            u=k/6-1
            te=t*(1-.18*abs(u)**3)
            angle=a+u*width*(.28+.72*sin(pi*(.01+.75*t))**.64)+.52*(1-te)+.12*u*te
            # Cupped young petals enclose the bud. Reflexed older guards peel back.
            radius=(.76+.22*layer)*(1-te)+spread*(.20*te+.80*te**1.62)
            radius+= .11*sin(phase+u*4)*te**5+.24*u*te
            z=.9+te*(4.7+2.65*layer)+1.30*sin(te*pi)-te**5*(.24*u*u+.19*sin(phase+u*4))-.63*(1-layer)*te**3
            verts.append(flower(radius*cos(angle),radius*sin(angle),z));uvs.append(((u+1)/2,t))
            if h and k:
                i=h*13+k;faces.append((i-14,i-13,i,i-1))
    mesh('Velvet corolla petal %02d'%(j+1),verts,faces,'Garnet',uvs=uvs)

# Skeletonized lance hands, modelled about world origin to give scripts one common pivot.
for target,length,z,wide,title in [(hour,77,68.3,3.0,'Hour'),(minute,98,70.2,1.9,'Minute')]:
    for side in (-1,1):
        coords=[(side*1.15,-16,z),(side*wide*1.35,-10,z),(side*.84,-5,z),(side*.86,9,z),
                (side*wide*.65,length*.41,z),(side*wide*1.8,length*.63,z),(side*.64,length*.86,z),(0,length,z)]
        tube(title+' gilt lance',coords,[.61,.71,.62,.85,.72,.69,.52,.18],'Gold',9)
    tube(title+' blued shaft',[(0,-10,z),(0,12,z),(0,length*.7,z),(0,length,z)],[.74,1.15,.62,.16],'Bronze',10)
    band(title+' bearing',[(4,z-.37),(5,z),(4.2,z+.7)],'Gold',48)

target=flow
band('Quiet water in the basin',[(.1,59.86),(96.7,59.86),(96.5,60.0),(.1,60.0)],'Water',128)
# Spun nozzles discharge eight continuous parabolic spouts into the basin.
target=font
for j in range(8):
    a=tau*(j+.5)/8
    pos=(10*cos(a),10*sin(a),66)
    tube('Spout lip',[pos,(14*cos(a),14*sin(a),71.2),(15*cos(a),15*sin(a),72.1)],[1.7,1.5,1.6],'Bronze',12)
target=flow
for j in range(8):
    a=tau*(j+.5)/8
    pts=[]
    for k in range(31):
        t=k/30
        rad=15+55*t
        pts.append((rad*cos(a),rad*sin(a),72+32*t-45*t*t))
    tube('Clear water arc',pts,[.78-.36*t/30 for t in range(31)],'Water',9)
    for r in (1.7,3.5,5.3):
        ring('Concentric splash rings',r,60.26,.15,'Water',(70*cos(a),70*sin(a)))

target=architecture
import sanctuary
sanctuary.build(mesh,tube,band,ellipsoid)

def batch(source):
    runtime=collection('Runtime batches')
    deps=bpy.context.evaluated_depsgraph_get()
    groups={}
    for o in source.objects:groups.setdefault(o.active_material,[]).append(o)
    for mat,objects in groups.items():
        bm=bmesh.new()
        for obj in objects:
            ev=obj.evaluated_get(deps);me=ev.to_mesh()
            try:me.transform(ev.matrix_world);bm.from_mesh(me)
            finally:ev.to_mesh_clear()
        out=bpy.data.meshes.new(mat.name);bm.to_mesh(out);bm.free()
        ob=bpy.data.objects.new(mat.name,out);runtime.objects.link(ob);out.materials.append(mat)
    bpy.context.view_layer.update()
    return runtime

def add_collision(path):
    # Static convex envelope follows the stone profile. The glass, hands and offerings stay clear.
    obj=lib.NifFile(str(path))
    levels=[(134,0),(134,9),(120,18),(117,44),(129,54),(127,65)]
    # Concave hourglass undercut is purely visual. Keep the simulation hull convex.
    levels=[levels[0],levels[1],levels[-2],levels[-1]]
    n=24;verts=[(r*cos(tau*i/n)/units,r*sin(tau*i/n)/units,z/units) for r,z in levels for i in range(n)]
    faces=[list(range(n-1,-1,-1)),list(range(n*(len(levels)-1),len(verts)))]
    for j in range(len(levels)-1):
        for i in range(n):faces.append([j*n+i,j*n+(i+1)%n,(j+1)*n+(i+1)%n,(j+1)*n+i])
    payload=pack.pack_convex_polytope(verts,faces,physics=unpack.PhysicsProps(is_dynamic=False,collision_filter_info=1))
    co=obj.rootNode.add_collision(None,flags=0,collision_type=lib.PynBufferTypes.bhkNPCollisionObjectBufType,body_id=0)
    lib.bhkPhysicsSystem.New(obj,data=payload,parent=co)
    lib.BSXFlags.New(obj,flags=2,parent=obj.rootNode);obj.save()

manifest={}
for col,title in [(font,'Font'),(hour,'Hour'),(minute,'Minute'),(flow,'FountainWater'),(architecture,'Sanctuary')]:
    runtime=batch(col);path=DEST/(title+'.nif')
    bounds,draws=publish.build_art(bpy.context,runtime,path,STAGE)
    if col==font:add_collision(path)
    if col==architecture:sanctuary.collision(lib,nif_collision,path)
    if col==flow:
        import water
        water.animate(codec,path)
    reloaded=codec.from_stream(io.BytesIO(path.read_bytes()))
    shapes=[s for s in reloaded.blocks if type(s).__name__=='BSTriShape']
    assert len(shapes)==draws
    for s in shapes:
        assert (DATA/PureWindowsPath(str(s.shader_property.name))).is_file(),s.shader_property.name
    assert any(type(b).__name__=='bhkPhysicsSystem' for b in reloaded.blocks) if col in (font,architecture) else True
    manifest[title]=dict(file=str(path.relative_to(DATA)),bounds=struct.unpack('<6h',bounds),draws=draws,
                         triangles=sum(s.num_triangles for s in shapes),parts=len(col.objects))
    for ob in list(runtime.objects):
        me=ob.data;bpy.data.objects.remove(ob,do_unlink=True);bpy.data.meshes.remove(me)
    bpy.data.collections.remove(runtime)

if __name__=='__main__':
    (HERE/'delivery.json').write_text(json.dumps(manifest,indent=2))
    # Editable preview expresses an example time; raw NIF hands retain their noon orientation.
    for col,a in [(hour,pi*2/12*2),(minute,pi*2/60*48)]:
        empty=bpy.data.objects.new(col.name+' pivot',None);col.objects.link(empty)
        for ob in list(col.objects):
            if ob!=empty:ob.parent=empty
        empty.rotation_euler.z=-a
    import studio
    studio.configure(scene,HERE)
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'ClockFountain.blend'),compress=True)
    print(json.dumps(manifest,indent=2))
