"""Original optical-instrument sidearm. Coordinates are local to the Fallout human weapon rig."""
import bpy
import bmesh
import math
from mathutils import Vector
from pathlib import Path
from math import sin,cos,pi

def build(coll,materials):
    def register(ob,name,finish,bone):
        ob.name=name
        for c in list(ob.users_collection):c.objects.unlink(ob)
        coll.objects.link(ob)
        ob.data.materials.append(materials[finish])
        if bone:ob['joint']=bone
        return ob
    def shellmesh(name,loops,finish,bone=None,smooth=True):
        n=len(loops[0]);verts=[p for row in loops for p in row]
        faces=[list(range(n-1,-1,-1))]
        for j in range(len(loops)-1):
            for i in range(n):
                b=j*n; k=(i+1)%n;faces.append((b+i,b+k,b+k+n,b+i+n))
        faces.append(list(range(len(verts)-n,len(verts))))
        mesh=bpy.data.meshes.new(name);mesh.from_pydata(verts,[],faces);mesh.update()
        bm=bmesh.new();bm.from_mesh(mesh);bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));bm.to_mesh(mesh);bm.free()
        uv=mesh.uv_layers.new(name='Surface')
        for f in mesh.polygons:
            f.use_smooth=smooth and len(f.vertices)==4
            axis=max(range(3),key=lambda i:abs(f.normal[i]))
            for li in f.loop_indices:
                p=mesh.vertices[mesh.loops[li].vertex_index].co
                uv.data[li].uv=((p.y*.095 if axis!=1 else p.x*.19),(p.z*.14 if axis!=2 else p.x*.19))
        return register(bpy.data.objects.new(name,mesh),name,finish,bone)
    def superq(a,power):
        return math.copysign(abs(a)**power,a)
    def casting(name,stations,finish,bone=None,exp=.40):
        return shellmesh(name,[[(w*superq(cos(t*pi/20),exp),y,z+h*superq(sin(t*pi/20),exp)) for t in range(40)] for y,w,z,h in stations],finish,bone)
    def cylinder(name,a,b,r,finish,bone=None,n=48):
        start,end=Vector(a),Vector(b)
        bpy.ops.mesh.primitive_cylinder_add(vertices=n,radius=r,depth=(end-start).length,location=(start+end)/2)
        ob=register(bpy.context.object,name,finish,bone);ob.rotation_euler=(end-start).to_track_quat('Z','Y').to_euler()
        for f in ob.data.polygons:f.use_smooth=len(f.vertices)==4
        return ob
    def strip(name,path,width,depth,finish,bone=None):
        # Swept ribbon with independent side walls and rounded section.
        loops=[]
        for i,(y,z) in enumerate(path):
            ay,az=path[max(0,i-1)];by,bz=path[min(len(path)-1,i+1)]
            d=math.hypot(by-ay,bz-az);ny,nz=-(bz-az)/d,(by-ay)/d
            loops.append([(width*superq(cos(j*pi/8),.54),y+depth*ny*superq(sin(j*pi/8),.54),z+depth*nz*superq(sin(j*pi/8),.54)) for j in range(16)])
        return shellmesh(name,loops,finish,bone)
    def lathe(name,profile,finish,bone=None,flutes=0):
        loops=[]
        for y,r in profile:
            ring=[]
            for j in range(128):
                a=j*pi/64;radius=r*(1-.027*(1+cos(flutes*a)) if flutes else 1)
                ring.append((radius*cos(a),y,2+radius*sin(a)))
            loops.append(ring)
        ob=shellmesh(name,loops,finish,bone)
        mesh=ob.data
        lo,hi=min(y for y,r in profile),max(y for y,r in profile)
        for f in mesh.polygons:
            ids=[mesh.loops[k].vertex_index%128 for k in f.loop_indices]
            for k,i in zip(f.loop_indices,ids):
                x,y,z=mesh.vertices[mesh.loops[k].vertex_index].co
                if len(ids)==4:
                    u=1 if i==0 and 127 in ids else i/128
                    mesh.uv_layers.active.data[k].uv=(u,(y-lo)/(hi-lo))
                else:mesh.uv_layers.active.data[k].uv=(.5+x*.20,.5+(z-2)*.20)
        return ob
    def screw(x,y,z,side):
        cylinder('Recess counterbore',(x,y,z),(x+.035*side,y,z),.215,'dark',n=32)
        # Two disjoint circular segments form a real recessed slot.
        for sign in (-1,1):
            rows=[]
            for dx,r in [(0,.179),(.052,.172),(.065,.155)]:
                rows.append([(x+side*(dx+.035),y+r*cos(a)*.94-sign*r*sin(a)*.34,z+r*cos(a)*.34+sign*r*sin(a)*.94) for a in [.13+j*(pi-.26)/21 for j in range(22)]])
            shellmesh('Slotted nickel fastener',rows,'steel')
    body=casting('Lagoon pressure shell',[(-4.3,.64,1.68,.78),(-4.18,1.00,1.83,1.04),(-3.48,1.60,2.01,1.48),(-2.2,1.83,2.10,1.77),(-.1,1.91,2.18,1.83),(3.65,1.91,2.20,1.72),(5.10,1.75,2.24,1.53),(6.75,1.59,2.25,1.35),(7.02,1.43,2.25,1.25)],'aqua')
    casting('Cast belly and cassette throat',[(-3.98,.65,.71,.22),(-3.1,1.51,.44,.47),(-1.5,1.59,.23,.55),(2.6,1.42,.27,.54),(4.5,1.20,.52,.52),(6.7,1.25,.84,.40)],'cream')
    casting('Service door reveal',[(-3.82,.83,2.0,.90),(-3.45,1.64,2.0,1.48),(-3.30,1.68,2.02,1.52)],'dark')
    # A recessed optical spool is visible through four open windows in the bridge.
    lathe('Optical sleeve',[(6.75,1.18),(6.87,1.27),(7.20,1.20),(7.24,.89),(11.8,.89),(12.05,1.16),(12.34,1.16)],'dark')
    for i in range(9):
        y=7.33+i*.46
        lathe('Condenser lamination',[(y,.89),(y+.04,1.07),(y+.11,1.07),(y+.15,.89)],'steel')
    for j in range(4):
        angle=pi*.25+j*pi/2
        rings=[]
        for y,r,w in [(6.60,1.32,.34),(7.0,1.61,.37),(8.2,1.66,.25),(11.05,1.46,.21),(12.0,1.32,.32),(12.18,1.24,.25)]:
            rings.append([((r+.13*cos(t*pi/8))*cos(angle)-w*sin(t*pi/8)*sin(angle),y,2+(r+.13*cos(t*pi/8))*sin(angle)+w*sin(t*pi/8)*cos(angle)) for t in range(16)])
        shellmesh('Enamel bridge rib',rings,'aqua')
    lathe('Knurled focusing collar',[(11.70,1.30),(11.78,1.53),(11.90,1.59),(12.77,1.59),(12.86,1.46),(12.96,1.43)],'steel',flutes=32)
    lathe('Front rolled retaining lip',[(12.84,1.40),(12.94,1.53),(13.12,1.55),(13.22,1.30),(14.12,1.22),(14.36,1.28),(14.48,1.20),(14.48,.93),(14.32,.86),(13.89,.77)],'steel')
    lathe('Deep optical well',[(13.91,.78),(14.32,.84),(14.34,.73),(14.03,.62)],'dark')
    lathe('Violet optical element',[(13.99,.64),(14.07,.62),(14.15,.42),(14.19,.06)],'lens')
    for side in (-1,1):
        for j in range(2):
            rows=[]
            for y,x,w in [(-2.6,1.72,.012),(-2.10,1.82,.062),(1.2,1.93,.085),(4.15,1.87,.074),(5.12,1.75,.025)]:
                z=1.10+.23*j+.04*y
                rows.append([(side*(x+.035*cos(a*pi/5)),y,z+w*sin(a*pi/5)) for a in range(10)])
            shellmesh('Nickel coachline',rows,'steel')
    # An asymmetric instrument pod and a flush, serviceable opposite cover.
    for side in (-1,1):
        y,z=2.78,2.26
        for name,xa,xb,r,mat in [('Instrument seat',1.72,1.98,1.35,'dark'),('Rolled instrument rim',1.96,2.09,1.29,'steel'),('Inner ivory gasket',2.08,2.13,1.20,'cream')]:
            cylinder(name,(side*xa,y,z),(side*xb,y,z),r,mat)
        dial=cylinder('Calibrated face',(side*2.12,y,z),(side*2.15,y,z),1.14,'index',n=72);dial['dial_side']=side
        cylinder('Needle spindle',(side*2.15,y,z),(side*2.23,y,z),.13,'steel')
        cylinder('Baked enamel needle',(2.19*side,y-.12,z-.11),(2.19*side,y+.59,z+.62),.045,'amber',n=12)
        for sy,sz in [(-2.45,2.65),(.25,3.26),(4.55,2.65)]:screw(side*(1.80 if sy<0 else 1.85),sy,sz,side)
    b='WeaponBolt'
    casting('Reciprocating optical carriage',[(-3.15,.73,3.75,.22),(-2.85,1.02,3.99,.49),(-1.45,1.22,4.15,.51),(2.6,1.02,4.13,.37),(4.6,.68,4.02,.27),(5.15,.37,3.92,.17)],'steel',b)
    casting('Inspection glass bed',[(-.78,.5,4.63,.036),(-.49,.61,4.68,.045),(1.89,.50,4.60,.045),(2.10,.40,4.57,.026)],'dark',b)
    for j in range(5):cylinder('Carriage index',( -.36,-.4+j*.41,4.73-j*.016),(.36,-.4+j*.41,4.73-j*.016),.058,'amber',b,16)
    for side in (-1,1):
        for j in range(6):
            y=-2.50+j*.23
            cylinder('Thumb scallop',(side*.87,y,4.50),(side*.99,y+.08,4.25),.095,'dark',b,16)
        strip_ob=casting('Split rear finder',[(-2.87,.13,4.68,.18),(-2.60,.21,4.86,.34),(-2.28,.19,4.77,.24)],'dark',b);strip_ob.location.x=side*.79
        cylinder('Finder inlay',(side*.78,-2.84,4.85),(side*.78,-2.89,4.85),.11,'cream',b)
    casting('Forward finder blade',[(6.01,.24,3.56,.12),(6.52,.23,3.80,.34),(6.84,.13,3.80,.32)],'dark')
    cylinder('Finder bead',(0,6.35,4.05),(0,6.79,4.05),.11,'amber')
    # Cast grip and palm shells follow separately drawn fore/aft contours.
    grip=[(-7.09,-2.83,1.32,1.75),(-6.83,-2.82,1.43,1.86),(-5.65,-2.65,1.43,1.72),(-3.75,-1.98,1.42,1.60),(-2.05,-1.28,1.33,1.46),(-.98,-.92,1.27,1.38),(-.35,-1.28,1.36,1.77),(.50,-1.37,1.44,1.93)]
    def grip_loops(stations):
        return [[(w*superq(cos(i*pi/20),.70),y+d*superq(sin(i*pi/20),.70),z) for i in range(40)] for z,y,w,d in stations]
    shellmesh('Grip backbone',grip_loops(grip),'dark')
    for side in (-1,1):
        rows=[]
        for z,y,w,d in grip[1:-1]:
            rows.append([(side*(w*.73+.47*superq(cos(i*pi/20),.57)),y+d*.88*superq(sin(i*pi/20),.64),z) for i in range(40)])
        panel=shellmesh('Pressed palm scale',rows,'checkered');panel['palm_side']=side
        for z,y in [(-5.65,-2.65),(-2.05,-1.28)]:screw(1.47*side,y,z,side)
    mag='WeaponMagazine'
    shellmesh('Sliding cassette',grip_loops([(-7.23,-2.84,1.12,1.45),(-6.87,-2.78,1.13,1.49),(-2.02,-1.42,.97,1.29)]),'steel',mag)
    shellmesh('Pressed cassette shoe',grip_loops([(-7.65,-2.90,1.19,1.60),(-7.55,-2.89,1.44,1.93),(-7.19,-2.86,1.49,1.97),(-7.05,-2.85,1.34,1.78)]),'steel',mag)
    strip('One-piece guard bow',[(-.9,-4.32),(.7,-4.21),(2.55,-4.16),(3.73,-3.93),(4.36,-3.32),(4.87,-2.19),(5.47,-.74),(5.78,.22)],.43,.17,'steel')
    strip('Curved release paddle',[(1.36,.27),(1.78,-.31),(1.87,-.84),(1.62,-1.56),(1.36,-1.90),(1.60,-2.01)],.30,.16,'amber','WeaponTrigger')
    return body

if __name__=='__main__':
    bpy.ops.wm.read_factory_settings(use_empty=True)
    coll=bpy.data.collections.new('Meridian 64');bpy.context.scene.collection.children.link(coll)
    clay=bpy.data.materials.new('Modelling clay')
    build(coll,{k:clay for k in ('dark','aqua','cream','index','amber','steel','checkered','lens')})
    out=Path(__file__).parent/'build';out.mkdir(exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out/'Meridian64-form.blend'))
