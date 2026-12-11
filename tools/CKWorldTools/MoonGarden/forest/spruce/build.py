"""Model and export two Norway spruces at metre scale; call with Blender -b."""
from pathlib import Path
from types import SimpleNamespace
import json
import math
import os
import random
import sys

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
GARDEN = HERE.parents[1]
TOOLS = HERE.parents[3]
STAGE = GARDEN/'stage/Data'
sys.path[:0]=[str(TOOLS/'BlenderOvergrowth'),
              str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons')]
from texture_workshop import nif_export, nif_collision
from verdant_wrap import game
sys.path.insert(0,str(HERE))
import branch_wind

UP = Vector((0,0,1))
UNIT = 70
def radial(angle):
    return Vector((math.cos(angle),math.sin(angle),0))


class Surface:
    def __init__(self):
        self.verts, self.faces, self.uv = [], [], []
        self.branch='Trunk'
        self.face_branches=[]

    def add(self, verts, faces, uv):
        offset=len(self.verts)
        self.verts.extend(verts)
        self.faces.extend(tuple(offset+i for i in f) for f in faces)
        self.face_branches.extend([self.branch]*len(faces))
        self.uv.extend(uv)

    def object(self, name, collection, material):
        mesh=bpy.data.meshes.new(name)
        mesh.from_pydata(self.verts, [], self.faces)
        mesh.update()
        tex=mesh.uv_layers.new(name='SurfaceUV')
        for face, coords in zip(mesh.polygons,self.uv):
            face.use_smooth=True
            for corner, coord in zip(face.loop_indices,coords):
                tex.data[corner].uv=coord
        obj=bpy.data.objects.new(name,mesh)
        collection.objects.link(obj)
        mesh.materials.append(material)
        return obj


def tube(surf, points, radii, sides, texsize=.58):
    along = 0
    vecs, fs, uv = [], [], []
    normal=Vector((.12,1,0))
    for k,(p,r) in enumerate(zip(points,radii)):
        direction=(points[min(k+1,len(points)-1)]-points[max(0,k-1)]).normalized()
        normal=(normal-normal.dot(direction)*direction).normalized()
        tangent=direction.cross(normal)
        start=along
        if k:
            along += (p-points[k-1]).length/texsize
        repeat=max(.16,math.tau*radii[0]/texsize)
        for i in range(sides):
            a=i*math.tau/sides
            vecs.append(p+r*(normal*math.cos(a)+tangent*math.sin(a)))
            if k:
                j=(i+1)%sides
                fs.append(((k-1)*sides+i,(k-1)*sides+j,k*sides+j,k*sides+i))
                lo,hi=i*repeat/sides,(i+1)*repeat/sides
                uv.append(((lo,start),(hi,start),(hi,along),(lo,along)))
    for k,ids in [(0,range(sides-1,-1,-1)), (len(points)-1,range(sides))]:
        fs.append(tuple(k*sides+j for j in ids))
        uv.append(tuple((.5+.47*math.cos(j*math.tau/sides),.5+.47*math.sin(j*math.tau/sides)) for j in ids))
    surf.add(vecs,fs,uv)


def spray(surf, root, axis, across, length, slot, rng, curl):
    axis=axis.normalized()
    side=(across-across.dot(axis)*axis).normalized()
    normal=side.cross(axis)
    if normal.z<0: normal=-normal
    mirror=rng.choice((-1,1))
    span=length*(.70 if slot==0 else .44)*rng.uniform(.83,1.15)
    anchor=.51 if slot==0 else .47
    verts=[]
    # A bent, shallowly twisted four-triangle strip holds the photographed shoot.
    for t in (0,.5,1):
        center=root+axis*length*t+UP*curl*t*t+normal*(.04*span*math.sin(math.pi*t))
        for u in (0,1):
            verts.append(center+side*(u-anchor)*span*mirror+normal*(u-anchor)*span*.09*t)
    fs=[(0,1,3,2),(2,3,5,4)]
    uv=[tuple(((slot+n%2)*.5,(n//2)/2) for n in f) for f in fs]
    surf.add(verts,fs,uv)


def cone(wood, root, rng):
    length=rng.uniform(.115,.155)
    tilt=radial(rng.random()*math.tau)*.07-UP
    points=[root+tilt*length*t for t in (0,.13,.35,.76,1)]
    tube(wood,points,[.005,.014,.024,.021,.006],8,.13)
    # The ascending spiral places actual overlapping bracts on each hanging cone.
    for n in range(51):
        t=.1+.80*n/51
        a=n*2.39996;out=radial(a);side=radial(a+math.pi/2)
        width=.008*(.4+.6*math.sin(math.pi*t))
        r=.012+.015*math.sin(math.pi*t)
        base=root+tilt*(length*t)+out*r
        verts=[base-side*width,base+side*width,base+side*.78*width+out*.005+tilt*.016,
               base+out*.008+tilt*.020,base-side*.78*width+out*.005+tilt*.016]
        wood.add(verts,[(0,1,2,3,4)],[((.4,.4),(.45,.4),(.45,.46),(.425,.48),(.4,.46))])


def tree(seed,height,radius,clearance):
    rng=random.Random(seed)
    youth=random.Random(seed+1)
    wood,needles,collision=Surface(),Surface(),Surface()
    lean=radial(rng.random()*math.tau)*rng.uniform(.15,.43)
    def center(z):
        return UP*z+lean*(z/height)**2+radial(1.7)*.055*math.sin(z/height*math.pi*2)
    def trunk_radius(z):
        return .25*(1-min(1,max(0,z/height)))**.8+.085*math.exp(-max(z,0)*5)+.011
    zs=[-.20, .04,.23,.55]+[height*i/19 for i in range(1,20)]
    tube(wood,[center(z) for z in zs],[trunk_radius(z) for z in zs],14)
    zs=[-.20,.15,.65,height*.42,height*.76,height]
    tube(collision,[center(z) for z in zs],[trunk_radius(z) for z in zs],9)
    for i in range(9):
        angle=i*math.tau/9+rng.uniform(-.17,.17); heading=radial(angle); side=radial(angle+1.57)
        root=[center(.34),heading*.26+UP*.18,heading*.49+side*.035+UP*.033,
              heading*rng.uniform(.67,.96)+side*.07-UP*.04]
        tube(wood,root,[.105,.13,.078,.018],7)
    whorls=round(height*1.52)
    report={'live_boughs':0,'dead_boughs':0,'sprays':0,'cones':0}
    forks={name:[] for name in branch_wind.TIERS}
    for row in range(whorls):
        z=.9+(height-.98)*row/whorls
        f=z/height
        count=rng.choice((4,5,5,6,6,7))
        phase=rng.random()*math.tau
        for i in range(count):
            az=phase+i*math.tau/count+rng.uniform(-.20,.20)
            out=radial(az); side=radial(az+math.pi/2)
            b0=center(z+rng.uniform(-.16,.16))
            live=z>clearance+rng.uniform(-.53,.53)
            if not live and rng.random()<.45:continue
            owner=branch_wind.tier(f) if live else 'Trunk'
            wood.branch=needles.branch=owner
            if live:forks[owner].append(b0)
            size=radius*(1-f)**.66*rng.uniform(.82,1.12)
            if not live:size*=rng.uniform(.24,.56)
            swing=rng.uniform(-.16,.16)*size
            rise=size*(.07+.37*f+rng.uniform(-.09,.09))
            sag=size*(.08+.22*(1-f))
            def at(t):
                return b0+out*(size*t)+side*(swing*t*t)+UP*(rise*t*t-sag*math.sin(math.pi*t))
            steps=6
            twig=[at(k/steps) for k in range(steps+1)]
            base_r=trunk_radius(z)*rng.uniform(.18,.37)
            tube(wood,twig,[.003+base_r*(1-k/steps)**.82 for k in range(steps+1)],6)
            report['live_boughs' if live else 'dead_boughs']+=1
            if not live:continue
            # Recent wood in the upper crown retains short upright side shoots
            # directly around the radial branch, before the hanging curtains form.
            if f>.48:
                for k in range(10):
                    tt=(k+.2)/11
                    turn=az+(1 if k%2 else -1)*youth.uniform(.38,1.08)
                    d=radial(turn)+UP*youth.uniform(.17,.61)
                    ell=(.23+.46*min(1.0,size))*(1-.4*tt)*youth.uniform(.80,1.16)
                    spray(needles,at(tt),d,radial(turn+math.pi/2),ell,0,youth,-.035)
                    report['sprays']+=1
            count_side=max(3,round(3+size*2.75))
            for k in range(count_side):
                t=.12+.83*k/max(1,count_side-1)
                for sign in (-1,1):
                    tt=min(.98,max(.06,t+rng.uniform(-.045,.045)))
                    start=at(tt)
                    fan=(out*rng.uniform(.26,.64)+side*sign*rng.uniform(.62,.95)).normalized()
                    arm=(.23+.36*(1-t))*size*rng.uniform(.65,1.09)
                    pitch=arm*(.18+.36*f)
                    mid=start+fan*arm*.53+UP*(pitch*.13-.055)
                    end=start+fan*arm+UP*pitch
                    if arm>.56:tube(wood,[start,mid,end],[.014,.008,.003],3)
                    # The supporting sideways twig and its younger outward brush.
                    length=max(.23,min(.90,arm*1.10))
                    spray(needles,start,fan+UP*rng.uniform(-.16,.14),fan.cross(UP)+UP*rng.uniform(-.29,.29),
                          length,0,rng,rng.uniform(.035,.12));report['sprays']+=1
                    # Pendulous branchlets hang in curtains below the older radial boughs.
                    pend=max(.29,min(1.10,arm*.92))*(1.15-.36*f)
                    for j,anchor in enumerate([mid,end]):
                        d=fan*.38+out*.30-UP*rng.uniform(.73,1.43)
                        across=side*.57+out*rng.uniform(-.65,.45)+UP*rng.uniform(-.17,.17)
                        spray(needles,anchor,d,across,pend*rng.uniform(.74,1.13),1,rng,.06);report['sprays']+=1
            spray(needles,at(.82),out+UP*(.26+.43*f),side,len(twig)*.041+.15,0,rng,.04)
            report['sprays']+=1
            if .47<f<.91 and rng.random()<.25:
                cone(wood,at(rng.uniform(.64,.94)),rng);report['cones']+=1
    # Short upward brushes physically meet the single leader.
    for k in range(11):
        h=height-.64+k*.052
        needles.branch=branch_wind.tier(h/height)
        out=radial(2.39996*k)
        spray(needles,center(h),out*.45+UP,out.cross(UP),.22+.10*(1-k/11),0,rng,.02)
        report['sprays']+=1
    for k in range(40):
        z=height*.64+height*.34*k/40
        needles.branch=branch_wind.tier(z/height)
        out=radial(2.39996*k+youth.uniform(-.45,.45));spread=1-z/height
        spray(needles,center(z),out+UP*.44,out.cross(UP),.24+.93*spread,0,youth,-.02)
        report['sprays']+=1
    pivots={name:sorted(points,key=lambda p:p.z)[len(points)//2] for name,points in forks.items()}
    return wood,needles,collision,report,pivots


def material(name, cutout):
    rel={}
    role='atlas' if cutout else 'base'
    base='MoonGarden/Forest/'+name
    for typ in 'dns':rel[role+'_'+typ]='Textures/'+base+'_'+typ
    where=STAGE/'Materials'/(base+'.bgsm')
    where.parent.mkdir(exist_ok=True,parents=True)
    payload=(game.foliage_bgsm if cutout else game.base_bgsm)(rel)
    if not where.is_file() or where.read_bytes()!=payload:where.write_bytes(payload)
    m=bpy.data.materials.new(name);m.use_nodes=True;m['Fallout material']='materials/'+base+'.bgsm'
    nodes=m.node_tree.nodes;links=m.node_tree.links;shader=nodes.get('Principled BSDF')
    for index,typ in enumerate('dns'):
        im=bpy.data.images.load(str(HERE/'art'/(name+'_'+typ+'.png')),check_existing=True)
        tex=nodes.new('ShaderNodeTexImage');tex.image=im;tex.location=(-620,200-275*index)
        if typ=='d':
            links.new(tex.outputs['Color'],shader.inputs['Base Color'])
            if cutout:
                threshold=nodes.new('ShaderNodeMath');threshold.operation='GREATER_THAN'
                threshold.inputs[1].default_value=.5
                links.new(tex.outputs['Alpha'],threshold.inputs[0]);links.new(threshold.outputs[0],shader.inputs['Alpha'])
        if typ=='n':
            im.colorspace_settings.name='Non-Color'
            vector=nodes.new('ShaderNodeNormalMap');vector.inputs['Strength'].default_value=.55
            links.new(tex.outputs['Color'],vector.inputs['Color']);links.new(vector.outputs['Normal'],shader.inputs['Normal'])
        if typ=='s':
            im.colorspace_settings.name='Non-Color'
            channel=nodes.new('ShaderNodeSeparateColor');links.new(tex.outputs['Color'],channel.inputs[0])
            links.new(channel.outputs[0],shader.inputs['Specular IOR Level'])
        im.pack()
    shader.inputs['Roughness'].default_value=.65 if cutout else .83
    return m,base


def publish(name,seed,h,r,clearance,offset):
    wood,needles,collision,report,pivots=tree(seed,h,r,clearance)
    collection=bpy.data.collections.new(name);bpy.context.scene.collection.children.link(collection)
    dst=STAGE/'Meshes/MoonGarden/Forest'/(name+'.nif')
    dst.parent.mkdir(exist_ok=True,parents=True)
    if '--wind-only' in sys.argv:
        objects=[surface.object(name+'.'+m.name,collection,m) for surface,(m,_) in zip((wood,needles),materials)]
        branch_wind.rig_source(name,collection,objects,(wood,needles),pivots,offset)
        bounds=branch_wind.write(dst,(wood,needles),pivots,UNIT)
        return dict(id=name+'Wind',mesh='MoonGarden\\Forest\\'+name+'Wind.nif',bounds=bounds)
    nif=lib.NifFile();nif.initialize('FO4',str(dst),'BSFadeNode',name)
    for surf,(mat,base),is_leaf in zip((wood,needles),materials,(False,True)):
        obj=surf.object(name+'.'+mat.name,collection,mat)
        for i,(vs,tri,uv,ns) in enumerate(nif_export._chunks(obj,UNIT)):
            prop=lib.BSTriShapeBuf();prop.hasFullPrecision=1;prop.hasVertices=prop.hasNormals=prop.hasUV=1
            shape=nif.createShapeFromData(mat.name+str(i),vs,tri,uv,ns,props=prop)
            sets=SimpleNamespace(alpha_mode='CLIP' if is_leaf else 'OPAQUE',two_sided=is_leaf)
            textures={role:'Textures\\'+base.replace('/','\\')+'_'+suffix+'.dds' for role,suffix in
                      [('diffuse','d'),('normal','n'),('smoothspec','s')]}
            nif_export._shader(shape,'materials\\'+base.replace('/','\\')+'.bgsm',textures,sets,0)
        obj.location.x=offset
    collision_tris=[(f[0],f[j],f[j+1]) for f in collision.faces for j in range(1,len(f)-1)]
    expect=nif_collision.add(nif,[([tuple(v*UNIT) for v in collision.verts],collision_tris)],lib)
    assert expect
    nif.save();check=lib.NifFile(str(dst));nif_collision.verify(check,expect,lib)
    assert len(check.shapes)==2 and sum(bool(s.has_alpha_property) for s in check.shapes)==1
    report['native_triangles']=sum(len(s.tris) for s in check.shapes)
    report['native_trunk_collision']=True
    vv=wood.verts+needles.verts
    b=[math.floor(min(v[i] for v in vv)*UNIT) for i in range(3)]+[math.ceil(max(v[i] for v in vv)*UNIT) for i in range(3)]
    report.update(id=name, bounds=b)
    print('SPRUCE',report,flush=True)
    return dict(id=name,mesh='MoonGarden\\Forest\\'+name+'.nif',bounds=b,
                height_m=round(b[5]/UNIT,2),radius_m=round(max(math.hypot(v.x,v.y) for v in vv),2)),report


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.unit_settings.system='METRIC'
bpy.context.preferences.filepaths.save_version=0
lib=nif_export._library()
materials=[material('PiceaBark',False),material('PiceaNeedles',True)]
results=[publish('NorwaySpruceA',3493,14.8,3.8,1.35,-4.0),publish('NorwaySpruceB',81813,12.1,3.20,2.52,4.0)]
if '--wind-only' in sys.argv:
    (HERE/'wind-models.json').write_text(json.dumps(results,indent=2))
    bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'SpruceWind.blend'))
else:
    (HERE/'models.json').write_text(json.dumps([r[0] for r in results],indent=2))
    (HERE/'native-readback.json').write_text(json.dumps([r[1] for r in results],indent=2))
    bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'NorwaySpruce.blend'))
