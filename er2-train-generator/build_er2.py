"""Editable ER2 approximation in metres; reference-led exterior and walkable shell.

Run in background Blender to rebuild the delivery (main). It is also importable: once `mats`
maps each role to its ER2_ material, build_cars() regenerates the car meshes into a collection."""
import bpy,bmesh,math,json,sys,random
from pathlib import Path
from mathutils import Vector
ROOT=Path(__file__).resolve().parents[1]
mats={}

def load_materials():
    sys.path.append(r'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons')
    from texture_workshop import core
    catalog=json.loads((ROOT/'materials.json').read_text())
    for name,info in catalog.items():
        maps={key:bpy.data.images.load(info['preview'][role],check_existing=True) for key,role in [('color','diffuse'),('normal_dx','normal'),('smoothspec','smoothspec')]}
        for key,img in maps.items():
            if key!='color':img.colorspace_settings.name='Non-Color'
            img.pack()
        m=core.pbr_material(maps,name);m.name='ER2_'+name;m['er2_role']=name
        shader=next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
        if name in {'Steel'}:shader.inputs['Metallic'].default_value=.75
        if name=='Glass':
            texture=next(n for n in m.node_tree.nodes if n.type=='TEX_IMAGE' and n.image==maps['color'])
            m.node_tree.links.new(texture.outputs['Alpha'],shader.inputs['Alpha']);m.surface_render_method='DITHERED'
        mats[name]=m

class Geo:
    def __init__(self,name,coll,collision=True):
        self.name=name;self.coll=coll;self.v=[];self.f=[];self.mi=[];self.sm=[];self.materials=[];self.collision=collision
    def add(self,v,f,mat,smooth=False):
        off=len(self.v);self.v.extend(v)
        if mat not in self.materials:self.materials.append(mat)
        self.f.extend(tuple(off+i for i in face) for face in f);self.mi.extend([self.materials.index(mat)]*len(f));self.sm.extend([smooth]*len(f))
    def box(self,c,d,mat):
        x,y,z=c;a,b,h=[t/2 for t in d]
        self.add([(x+i*a,y+j*b,z+k*h) for i,j,k in [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]],[(0,3,2,1),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7),(4,5,6,7)],mat)
    def beam(self,a,b,w,h,mat):
        a,b=Vector(a),Vector(b);q=(b-a).to_track_quat('Z','Y');mid=(a+b)/2;d=(w/2,h/2,(b-a).length/2)
        v=[tuple(mid+q@Vector((i*d[0],j*d[1],k*d[2]))) for i,j,k in [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]]
        self.add(v,[(0,3,2,1),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7),(4,5,6,7)],mat)
    def cyl(self,a,b,r,mat,n=16,r2=None):
        a,b=Vector(a),Vector(b);q=(b-a).to_track_quat('Z','Y');r2=r if r2 is None else r2
        v=[tuple(p+q@Vector((rad*math.cos(2*math.pi*i/n),rad*math.sin(2*math.pi*i/n),0))) for p,rad in [(a,r),(b,r2)] for i in range(n)]
        self.add(v,[tuple(range(n-1,-1,-1)),tuple(range(n,2*n))]+[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)],mat,True)
    def finish(self):
        if not self.v:return
        me=bpy.data.meshes.new(self.name);me.from_pydata(self.v,[],self.f);me.update()
        for mat in self.materials:me.materials.append(mats[mat])
        for i,p in enumerate(me.polygons):p.material_index=self.mi[i];p.use_smooth=self.sm[i] and len(p.vertices)==4
        bm=bmesh.new();bm.from_mesh(me);bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));bm.to_mesh(me);bm.free();me.update()
        uv=me.uv_layers.new(name='UVMap')
        # Metre-based planar charts: each face has stable texel scale, no stretched unwrap.
        for p in me.polygons:
            axis=max(range(3),key=lambda a:abs(p.normal[a]));axes=[a for a in range(3) if a!=axis]
            for li in p.loop_indices:
                co=me.vertices[me.loops[li].vertex_index].co;uv.data[li].uv=(co[axes[0]]/1.8,co[axes[1]]/1.8)
        ob=bpy.data.objects.new(self.name,me);self.coll.objects.link(ob);ob['er2_collision']=self.collision
        return ob

def shell_strip(g,path,z0,z1,mat,t=.10):
    for a,b in zip(path,path[1:]):g.beam((a[0],a[1],(z0+z1)/2),(b[0],b[1],(z0+z1)/2),t,z1-z0,mat)

def wall_edge(g,a,b,z0,z1,mat,t=.10):
    # Vertical rectangular wall with thickness perpendicular to the XY segment.
    a,b=Vector(a),Vector(b);v=(b-a).normalized();p=Vector((-v.y,v.x))*t/2
    xy=[a-p,b-p,b+p,a+p]
    g.add([(p.x,p.y,z) for z in (z0,z1) for p in xy],[(0,3,2,1),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7),(4,5,6,7)],mat)

def wall_path(g,path,z0,z1,mat,t=.10,dirs=(None,None)):
    # One continuous vertical wall along an XY polyline with mitred corners: no notches and no
    # duplicated faces where segments meet. dirs gives the direction an adjoining wall continues
    # beyond each end, so the end caps mitre into it.
    pts=[Vector(p) for p in path];segs=[(b-a).normalized() for a,b in zip(pts,pts[1:])]
    tans=[dirs[0] and Vector(dirs[0]).normalized()]+segs+[dirs[1] and Vector(dirs[1]).normalized()];v=[]
    for i,p in enumerate(pts):
        d0=tans[i] if tans[i] is not None else tans[i+1];d1=tans[i+1] if tans[i+1] is not None else tans[i]
        n1=Vector((-d1.y,d1.x));m=(Vector((-d0.y,d0.x))+n1).normalized();o=m*(t/2/m.dot(n1))
        v+=[(p.x-o.x,p.y-o.y,z0),(p.x+o.x,p.y+o.y,z0),(p.x+o.x,p.y+o.y,z1),(p.x-o.x,p.y-o.y,z1)]
    f=[(0,1,2,3),tuple(4*len(pts)-4+k for k in (0,3,2,1))]
    for i in range(len(pts)-1):
        a,b=4*i,4*i+4;f+=[(a,b,b+1,a+1),(a+3,a+2,b+2,b+3),(a+1,b+1,b+2,a+2),(a,a+3,b+3,b)]
    g.add(v,f,mat)

def prism(g,outline,offset,mat):
    # Convex planar outline extruded by an offset vector.
    n=len(outline);off=Vector(offset)
    g.add([tuple(p) for p in outline]+[tuple(Vector(p)+off) for p in outline],[tuple(range(n-1,-1,-1)),tuple(range(n,2*n))]+[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)],mat)

def transom(g,y,z0,t,mat='Cream'):
    # Arched panel closing a partition from z0 up into the curved roof shell (and side walls).
    n=24;arc=[(1.69*math.cos(math.pi*i/n),3.52+.545*math.sin(math.pi*i/n)) for i in range(n+1)]
    prism(g,[(x,y-t/2,z) for x,z in [(1.69,z0)]+arc+[(-1.69,z0)]],(0,t,0),mat)

def roof(g,y0,y1,nose=False):
    sections=[(y0,1.74,4.13),(y1,1.74,4.13)]
    if nose:sections=[(-9.64,1.28,3.94),(-9.35,1.52,4.07),(-8.85,1.72,4.13),(-8.6,1.74,4.13),(y1,1.74,4.13)]
    n=24;v=[]
    for thick in (0,.075):
        for y,w,top in sections:
            for i in range(n+1):
                ang=math.pi*i/n;v.append(((w-thick)*math.cos(ang),y,3.52+(top-3.52-thick)*math.sin(ang)))
    layer=len(sections)*(n+1);f=[]
    for j in range(len(sections)-1):
        for i in range(n):
            k=j*(n+1)+i;f.append((k,k+1,k+n+2,k+n+1));f.append((k+layer,k+n+1+layer,k+n+2+layer,k+1+layer))
        for i in (0,n):
            k=j*(n+1)+i;f.append((k,k+n+1,k+n+1+layer,k+layer))
    for j in (0,len(sections)-1):
        for i in range(n):
            k=j*(n+1)+i;f.append((k,k+layer,k+1+layer,k+1))
    g.add(v,f,'Roof',True)
    # Curved end caps close the space above the cab header and end walls. They sit just inside the
    # shell thickness and end ring, so none of their faces coincides with the roof's own.
    for (y,w,top),inward in ((sections[0],1),(sections[-1],-1)):
        arc=[((w-.07)*math.cos(math.pi*i/n),3.515+(top-3.585)*math.sin(math.pi*i/n)) for i in range(n+1)]
        ring=len(arc);vv=[(x,y+inward*dy,z) for dy in (.002,.066) for x,z in arc]
        ff=[tuple(range(ring-1,-1,-1)),tuple(range(ring,ring*2))]+[(i,(i+1)%ring,(i+1)%ring+ring,i+ring) for i in range(ring)]
        g.add(vv,ff,'Roof')

def pane(g,a,b,z0,z1,broken=False):
    # Thin solids prevent a coplanar two-sided construction; broken ones leave real openings.
    if not broken:wall_edge(g,a,b,z0,z1,'Glass',.008);return
    a,b=Vector(a),Vector(b)
    for points in [[a,a+(b-a)*.32,a+(b-a)*.16],[b-(b-a)*.24,b,b-(b-a)*.08]]:
        v=[(points[0].x,points[0].y,z0),(points[1].x,points[1].y,z0),(points[2].x,points[2].y,z0+.23)]
        # Jagged shard solid, attached to lower frame.
        n=(b-a).normalized();n=Vector((-n.y,n.x))*.004
        g.add([(x+sg*n.x,y+sg*n.y,z) for sg in (-1,1) for x,y,z in v],[(0,2,1),(3,4,5),(0,1,4,3),(1,2,5,4),(2,0,3,5)],'Glass')

def text_mesh(coll,body,location,size,rotation,name):
    cu=bpy.data.curves.new(name,'FONT');cu.body=body;cu.size=size;cu.align_x='CENTER';cu.extrude=.001;cu.resolution_u=3
    font=Path('C:/Windows/Fonts/arialbd.ttf')
    if font.exists():cu.font=bpy.data.fonts.load(str(font),check_existing=True)
    ob=bpy.data.objects.new(name,cu);coll.objects.link(ob);ob.location=location;ob.rotation_euler=rotation;cu.materials.append(mats['Cream'])
    bpy.ops.object.select_all(action='DESELECT');ob.select_set(True);bpy.context.view_layer.objects.active=ob;bpy.ops.object.convert(target='MESH')
    bm=bmesh.new();bm.from_mesh(ob.data);bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=.000001);bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));bm.to_mesh(ob.data);bm.free();ob.data.update()
    ob['er2_collision']=False
    uv=ob.data.uv_layers.new(name='UVMap')
    for p in ob.data.polygons:
        for li in p.loop_indices:
            co=ob.data.vertices[ob.data.loops[li].vertex_index].co;uv.data[li].uv=(co.x,co.y)
    return ob

def bogie(coll,center,label,base):
    g=Geo(label+'_BogieFrame',coll);w=Geo(label+'_Wheelsets',coll);d=Geo(label+'_Suspension',coll,False)
    # Per side, bottom to top: equaliser beam under the axle boxes, axle box centred on the axle,
    # coil springs on its wings carrying the side frame. The frame clears wheels and sole bar.
    for side in (-1,1):
        x=side*1.03;ax=side*1.0725
        g.box((x,center,1.01),(.15,base+.95,.22),'Black')
        for y in (center-base/2,center+base/2):
            g.box((ax,y,.525),(.265,.36,.30),'Rust');d.cyl((side*1.195,y,.525),(side*1.27,y,.525),.12,'Steel')
            for sy in (-.30,.30):g.box((ax,y+sy,.66),(.24,.28,.04),'Rust')
            for sy in (-.32,.32):
                # Visible coil springs: 2.5 turns per spring, low-poly round wire, seat to frame.
                pts=[(ax+.095*math.cos(k/32*5*math.pi),y+sy+.095*math.sin(k/32*5*math.pi),.68+k/32*.22) for k in range(33)]
                for a,b in zip(pts,pts[1:]):d.cyl(a,b,.024,'Rust',6)
        d.beam((side*1.0,center-base/2-.2,.35),(side*1.0,center+base/2+.2,.35),.055,.055,'Rust')
        for y in (center-.6,center+.6):d.cyl((side*1.0,y,.33),(side*1.0,y,.91),.06,'Black',12)
    for y in (center-base/2,center+base/2):
        w.cyl((-1.20,y,.525),(1.20,y,.525),.085,'Steel',16)
        for side in (-1,1):
            # Back-to-back faces ~1.44m, running circles ~1.52m.
            x=side*.82
            w.cyl((x-side*.09,y,.525),(x+side*.09,y,.525),.505,'Steel',32)
            w.cyl((x-side*.105,y,.525),(x-side*.08,y,.525),.535,'Steel',32)
            w.cyl((x+side*.09,y,.525),(x+side*.115,y,.525),.37,'Black',24)
            w.cyl((x+side*.115,y,.525),(x+side*.18,y,.525),.14,'Rust',16)
            # Brake shoe bearing on the tread, hung from a brake beam clear of the wheel.
            d.box((side*.82,y+.552,.52),(.16,.10,.25),'Rust')
        d.cyl((-.82,y+.58,.45),(.82,y+.58,.45),.035,'Rust',8)
    g.box((0,center,1.06),(2.18,.36,.25),'Black')
    g.cyl((0,center,1.0),(0,center,1.30),.31,'Black',16)
    d.cyl((-.45,center-.3,.65),(-.45,center+.38,.65),.14,'Black',12)
    for x in (-.48,.48):g.box((x,center-.50,.75),(.44,.66,.42),'Black')
    return [q.finish() for q in (g,w,d)]

def make_car(kind,parent):
    name='ER2_'+kind;coll=bpy.data.collections.new(name);parent.children.link(coll)
    body=Geo(name+'_Shell',coll);trim=Geo(name+'_RibsAndFrames',coll,False);glass=Geo(name+'_Glazing',coll,False)
    floor=Geo(name+'_FloorAndUnderframe',coll);interior=Geo(name+'_PassengerInterior',coll);detail=Geo(name+'_InteriorFittings',coll,False)
    under=Geo(name+'_UnderfloorEquipment',coll,False);roofg=Geo(name+'_Roof',coll);gear=Geo(name+'_RoofEquipment',coll,False)
    doors=Geo(name+'_VestibulesAndDoors',coll);collision=Geo(name+'_AccessSteps',coll)
    head=kind=='Head';start=-8.6 if head else -9.6;end=9.6
    nose=[(-1.69,-8.6),(-1.58,-9.15),(-1.25,-9.60),(1.25,-9.60),(1.58,-9.15),(1.69,-8.6)]
    def nose_outline(lim):
        # Cab nose wall centreline, clipped to the floor half-width.
        yl=-8.6-.55*(1.69-lim)/.11;return [(-lim,-8.6),(-lim,yl)]+nose[1:-1]+[(lim,yl),(lim,-8.6)]
    # Floor slab, wooden deck on top of it (stacked, not interpenetrating, so end and edge faces never
    # coincide), sole bars tucked under the slab. The cab end follows the nose instead of jutting out.
    for z0,z1,lim,mat in [(1.195,1.365,1.65,'Black'),(1.365,1.4025,1.645,'Wood')]:
        floor.box((0,(start+end)/2,(z0+z1)/2),(2*lim,end-start,z1-z0),mat)
        if head:prism(floor,[(x,y,z0) for x,y in nose_outline(lim)],(0,0,z1-z0),mat)
    sole0=-9.45 if head else -9.6
    for x in (-1.2,1.2):floor.box((x,(sole0+end)/2,1.0525),(.18,end-sole0,.285),'Rust')
    # Cross members bear on the slab and end inside the sole bars, clear of the bogie frames.
    for y in (-9,-4,0,4,9):floor.box((0,y,1.0675),(2.40,.18,.265),'Black')
    roof(roofg,start,end,head)
    for side in (-1,1):
        x=side*1.69
        # 1.22m vestibule openings at both ends, 10 separate passenger window bays.
        intervals=[(start,-7.25),(-6.03,6.25),(7.47,end)]
        for a,b in intervals:
            body.box((x,(a+b)/2,1.805),(.10,b-a,.90),'Green')
            body.box((x,(a+b)/2,3.37),(.10,b-a,.30),'Green')
            # Cabin lining is physically behind outer metal, not coplanar; it meets the deck.
            interior.box((side*1.625,(a+b)/2,1.82),(.025,b-a,.84),'Cream')
            for z in (1.58,1.77,1.96,2.15):trim.box((side*1.755,(a+b)/2,z),(.025,b-a,.025),'FadedGreen')
            trim.box((side*1.756,(a+b)/2,2.24),(.025,b-a,.045),'Cream')
        windows=[(-5.88+i*1.20,-4.88+i*1.20) for i in range(10)]
        windows += [(start+.20,-7.40),(7.65,9.30)]
        previous=start
        for idx,(a,b) in enumerate(sorted(windows)):
            if b<=a:continue
            # Side pillars only in wall sections, never across doorway; they overlap the wall
            # boxes above and below so no slit opens along the window line.
            if a>previous:
                for lo,hi in intervals:
                    aa,bb=max(previous,lo),min(a,hi)
                    if bb>aa:body.box((x,(aa+bb)/2,2.7375),(.11,bb-aa,.975),'Green')
            previous=b
            for y in (a,b):trim.box((side*1.748,y,2.74),(.035,.047,.99),'Rubber')
            for z in (2.265,3.215):trim.box((side*1.748,(a+b)/2,z),(.037,b-a,.043),'Rubber')
            trim.box((side*1.771,(a+b)/2,2.99),(.022,b-a,.026),'Steel')
            # Pane edges are seated in the pillars and wall boxes around the opening.
            pane(glass,(side*1.713,a-.01),(side*1.713,b+.01),2.245,3.23,broken=(idx+side)%4==0)
        if previous<end:body.box((x,(previous+end)/2,2.7375),(.11,end-previous,.975),'Green')
        for a,b in [(-7.25,-6.03),(6.25,7.47)]:
            y=(a+b)/2
            for yy in (a,b):doors.box((x,yy,2.36),(.16,.06,2.05),'FadedGreen')
            doors.box((x,y,3.39),(.18,b-a,.13),'FadedGreen')
            # Exterior sliding leaves retracted beside the opening (clear width >=1.10m). They hang
            # from a top track and run in bottom guides, clear of the ribs and window rails.
            lx=side*1.8125
            doors.box((side*1.79,y,3.395),(.11,b-a+1.24,.07),'Steel')
            for sign,yy in [(-1,a-.30),(1,b+.30)]:
                doors.box((side*1.79,yy+sign*.0125,1.385),(.11,.615,.05),'Steel')
                doors.box((lx,yy,1.88),(.055,.56,1.0),'FadedGreen')
                doors.box((lx,yy,3.18),(.055,.56,.38),'FadedGreen')
                for edge in (-.26,.26):doors.box((lx,yy+edge,2.68),(.057,.038,.63),'FadedGreen')
                pane(glass,(lx,yy-.25),(lx,yy+.25),2.37,3.01,broken=sign==side)
                trim.cyl((side*1.855,yy,1.96),(side*1.855,yy,2.18),.018,'Steel',8)
            for k in range(4):
                collision.box((side*(1.68+.23*k),y,1.29-.30*k),(.25,1.15,.055),'Steel')
            for yy in (y-.52,y+.52):collision.beam((side*1.60,yy,1.20),(side*2.40,yy,.33),.06,.07,'Rust')
            # Grab rails on the doorway edges: bracketed to the door posts, standing on the top step
            # and meeting the door track.
            for yy,s in ((a,1),(b,-1)):
                trim.cyl((side*1.79,yy+s*.055,1.31),(side*1.79,yy+s*.055,3.37),.024,'Steel',8)
                for z in (1.9,2.9):trim.box((side*1.775,yy+s*.04,z),(.05,.04,.03),'Steel')
            # Vestibule bulkheads with 0.94m central passage, closed up to the curved ceiling.
            by=b+.53 if y<0 else a-.53
            if side==1:
                for sx in (-1,1):
                    doors.box((sx*1.08,by,2.38),(1.20,.065,2.0),'Cream')
                    detail.box((sx*1.08,by-.04,2.73),(.65,.025,.47),'Black')
                doors.box((0,by,3.35),(.96,.07,.13),'Cream')
                transom(doors,by,3.37,.06)
    # 3+2 transverse benches, six rows per side and a continuous central aisle.
    for row,y in enumerate([-4.9,-3.2,-1.5,.2,1.9,3.6,5.25]):
        for side in (-1,1):
            width=1.04 if side<0 else .87;cx=side*(1.56-width/2)
            if row==4 and side==1:continue # stripped bench with mounting frame below
            for slat in range(5):
                interior.box((cx,y-.28+slat*.12,1.85),(width,.102,.05),'Wood')
                interior.box((cx,y+.34,2.02+slat*.11),(width,.055,.088),'Wood')
            # Leg frames reach the seat rails; backrest posts stand on the floor.
            for dx in (-width*.38,width*.38):
                detail.box((cx+dx,y,1.62),(.035,.62,.44),'Rust')
                detail.box((cx+dx,y+.35,1.995),(.032,.04,1.19),'Rust')
            for yy in (y-.28,y+.28):detail.box((cx,yy,1.81),(width-.01,.035,.04),'Steel')
    # Luggage racks (rails end in the bulkheads, brackets reach the wall), floor-to-ceiling grab
    # poles beside the aisle, ceiling lights mounted on the ceiling and broken lamp diffusers.
    for side in (-1,1):
        for z in (3.22,3.30):detail.cyl((side*1.22,-5.5,z),(side*1.22,5.72,z),.019,'Steel',8)
        for y in [-5.5+i*.43 for i in range(27)]:detail.cyl((side*1.21,y,3.25),(side*1.66,y,3.25),.014,'Steel',6)
        for y in (-5.3,0,5.3):detail.cyl((side*.49,y,1.39),(side*.49,y,4.05),.024,'Steel',10)
    for y in (-4.7,-1.8,1.1,4.0):
        detail.box((0,y,4.02),(.36,.62,.08),'Cream');detail.box((0,y,3.975),(.28,.51,.018),'Lamp')
    # Rear gangway is a genuinely open passage. Trailer/motor also open at front.
    for sy in ([1] if head else [-1,1]):
        y=sy*9.62
        for side in (-1,1):body.box((side*1.1175,y,2.44),(1.235,.10,2.19),'Green')
        body.box((0,y,3.49),(1.0,.10,.13),'Green')
        doors.box((0,sy*9.85,1.39),(1.00,.60,.07),'Steel')
        for yy in [sy*(9.67+.075*i) for i in range(7)]:
            for side in (-1,1):trim.box((side*.55,yy,2.40),(.09,.045,2.05),'Rubber')
            trim.box((0,yy,3.43),(1.16,.047,.10),'Rubber')
        # Side panels of bellows allow passage without a full-width collision plug.
        for side in (-1,1):doors.box((side*.55,sy*9.90,2.40),(.045,.50,2.04),'Rubber')
    # Underframe equipment is clear of the wheelsets and vestibule staircases; the reservoirs hang
    # from the centre cross member.
    for x,y,dy in [(-.75,-3.9,1.6),(.75,-2.3,1.8),(-.75,1.95,1.9),(.75,2.2,1.5),(-.75,4.0,.9)]:
        under.box((x,y,.82),(1.0,dy,.58),'Black')
        for k in range(7):under.box((x+(-.505 if x<0 else .505),y-dy*.4+k*dy*.13,.89),(.016,.045,.23),'Rust')
    for x in (-.48,.48):under.cyl((x,-.7,.72),(x,.7,.72),.22,'Rust',16)
    for s in (-1,1):
        y=s*9.8
        under.box((0,y,.90),(.20,.7,.20),'Steel');under.box((.055,y+s*.28,.90),(.37,.27,.30),'Rust')
        # Draft gear ties the coupler shank to the underside of the floor; the brake hose hangs from it.
        under.box((0,s*9.415,1.095),(.40,.35,.21),'Black')
        under.cyl((.32,s*9.50,1.20),(.38,s*9.98,.60),.04,'Rubber',8)
    for y in [-7.8,-4.6,-1.5,1.6,4.7,7.7]:
        for side in (-1,1):
            gear.box((side*.85,y,4.05),(.35,.40,.12),'Roof')
            for k in range(4):gear.box((side*.85,y-.13+k*.09,4.12),(.37,.025,.045),'Black')
    if kind=='Motor':
        gear.box((0,-3.0,4.23),(1.90,1.65,.12),'Black')
        for x in (-.66,.66):
            for y in (-3.55,-2.45):
                # Pedestal from the roof up to the base frame; a core joins the insulator sheds.
                gear.box((x,y,4.115),(.20,.20,.13),'Black')
                gear.cyl((x,y,4.27),(x,y,4.57),.05,'Cream',12)
                for k in range(5):gear.cyl((x,y,4.28+k*.06),(x,y,4.31+k*.06),.12,'Cream',12)
            gear.beam((x,-3.55,4.55),(x,-2.45,4.55),.075,.075,'Black')
            # Distinct arm thicknesses keep the overlapping joints free of coincident faces.
            arms=[((x,-3.0,4.57),(x,-4.05,5.30)),((x,-3.0,4.57),(x,-1.95,5.30)),((x,-4.05,5.30),(x,-3.0,6.02)),((x,-1.95,5.30),(x,-3.0,6.02))]
            for (a,b),t in zip(arms,(.055,.057,.059,.061)):gear.beam(a,b,t,.055,'Rust')
        gear.box((0,-3.0,6.05),(2.0,.11,.065),'Steel')
        gear.cyl((-.66,-4.05,5.30),(.66,-4.05,5.30),.045,'Black',10)
        gear.cyl((-.66,-1.95,5.30),(.66,-1.95,5.30),.045,'Black',10)
        # Roof line runs from the pantograph base to the last insulator; insulators stand on the roof.
        gear.cyl((.48,-2.4,4.25),(.48,6.0,4.25),.024,'Rust',8)
        for y in (0,3,6):
            gear.cyl((.48,y,4.09),(.48,y,4.37),.035,'Cream',10)
            for k in range(4):gear.cyl((.48,y,4.18+k*.055),(.48,y,4.21+k*.055),.08,'Cream',10)
    if head:
        # Nose walls and bands are continuous mitred strips that also mitre into the side walls.
        sides=((0,-1),(0,1))
        wall_path(body,nose,1.355,2.31,'Green',dirs=sides);wall_path(body,nose,3.22,3.55,'Green',dirs=sides)
        # Red warning band, faded cream lower stripe.
        for z0,z1,mat in [(1.73,1.97,'Red'),(1.46,1.56,'Cream'),(2.26,2.32,'Cream')]:wall_path(trim,nose,z0,z1,mat,.115,sides)
        for p in nose:body.box((p[0],p[1],2.77),(.075,.075,.95),'FadedGreen')
        for a,b in zip(nose,nose[1:]):pane(glass,a,b,2.30,3.20,True)
        body.box((0,-9.61,2.77),(.065,.11,.97),'Green')
        for x in (-.66,.66):
            # Windscreen rubbers sit on the nose wall; the wipers pivot on the lower rubber.
            for z in (2.32,3.21):trim.box((x,-9.661,z),(1.22,.026,.03),'Rubber')
            trim.beam((x-.2,-9.682,2.33),(x+.27,-9.682,2.87),.019,.018,'Steel')
            under.cyl((x*1.65,-9.63,2.08),(x*1.65,-9.82,2.08),.115,'Black',20)
            under.cyl((x*1.65,-9.82,2.08),(x*1.65,-9.83,2.08),.088,'Lamp',20)
        # Roof headlight ring with an empty dark lens cavity on the derelict cab.
        gear.cyl((0,-9.35,3.77),(0,-9.72,3.77),.245,'Roof',32)
        gear.cyl((0,-9.716,3.77),(0,-9.726,3.77),.19,'Black',32)
        gear.cyl((0,-9.725,3.77),(0,-9.733,3.77),.13,'Lamp',24)
        for x in (-1.12,1.12):gear.box((x,-9.46,3.48),(.19,.27,.075),'Black')
        # Slatted steel pilot, not a solid bumper curtain, with an opening for the coupler and hose.
        for x in (-1.0,-.5,.5,1.0):trim.beam((x,-9.63,1.37),(x,-9.98,.42),.07,.065,'Rust')
        for z in (.45,.62,.79,.96,1.13):
            yy=-9.98+(z-.42)*.37
            if z in (.45,1.13):trim.box((0,yy,z),(2.72,.045,.045),'Roof')
            else:
                for sx in (-1,1):trim.box((sx*.905,yy,z),(.91,.045,.045),'Roof')
        # Cab rear partition, open central door, dashboard and driver's chair.
        for side in (-1,1):doors.box((side*1.06,-7.65,2.40),(1.18,.08,2.0),'Cream')
        doors.box((0,-7.65,3.36),(.94,.08,.12),'Cream')
        transom(doors,-7.65,3.39,.07)
        interior.box((0,-9.02,1.84),(2.40,.48,.88),'Green')
        detail.box((0,-9.04,2.30),(2.44,.55,.07),'Black')
        for x in (-.86,-.57,-.28,.19,.55):detail.cyl((x,-9.06,2.33),(x,-9.06,2.35),.065,'Cream',16)
        detail.cyl((-.73,-8.92,2.33),(-.73,-8.92,2.62),.025,'Steel',8)
        detail.cyl((-.87,-8.92,2.62),(-.59,-8.92,2.62),.028,'Black',8)
        interior.box((-.7,-8.2,1.83),(.52,.46,.09),'Rubber');interior.box((-.7,-7.98,2.10),(.50,.08,.47),'Rubber')
        detail.cyl((-.7,-8.2,1.39),(-.7,-8.2,1.80),.06,'Steel',12)
        # Lettering sits on the nose wall face; the builder's plate is below the red band.
        text_mesh(coll,'ЭР2-867',(0,-9.6508,2.02),.19,(math.pi/2,0,0),name+'_Number')
        text_mesh(coll,'RVR',(0,-9.6508,1.60),.13,(math.pi/2,0,0),name+'_BuilderPlate')
    # Discrete rust repairs and scars supplement the tiling material, without covering apertures.
    for side in (-1,1):
        for i in range(19):
            y=random.uniform(-5.8,5.9);z=random.uniform(1.51,2.10)
            trim.box((side*1.745,y,z),(.012,random.uniform(.07,.27),random.uniform(.025,.08)),'Rust')
    objects=[g.finish() for g in [body,trim,glass,floor,interior,detail,under,roofg,gear,doors,collision]]
    for y,label in [(-6.65,'Front'),(6.65,'Rear')]:objects+=bogie(coll,y,name+'_'+label,2.6 if kind=='Motor' else 2.4)
    coll['car_type']=kind;coll['coupler_pitch_m']=20.30;coll['gauge_m']=1.52
    return coll

def build_cars(parent,kinds=('Head','Motor','Trailer')):
    # Seeded here so any caller reproduces the delivered rust scars (cars are built in this order).
    random.seed(867)
    return {kind:make_car(kind,parent) for kind in kinds}

def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene;scene.unit_settings.system='METRIC';scene.unit_settings.scale_length=1
    load_materials()
    cars=build_cars(scene.collection)
    scene.world=bpy.data.worlds.new('Overcast studio');scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.42,.49,.58,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=.5
    scene.render.engine='CYCLES';scene.cycles.samples=32;scene.cycles.use_denoising=True;scene.render.threads_mode='FIXED';scene.render.threads=6
    scene.render.resolution_x=1600;scene.render.resolution_y=1000;scene.render.resolution_percentage=100
    scene.view_settings.view_transform='AgX'
    sources=ROOT/'Sources';sources.mkdir(exist_ok=True);exports=ROOT/'FBX';exports.mkdir(exist_ok=True);previews=ROOT/'Previews';previews.mkdir(exist_ok=True)
    manifest={'units':'metres','gauge_m':1.52,'body_length_m':19.2,'body_width_m':3.48,'bogie_centres_m':13.3,'motor_bogie_wheelbase_m':2.6,'cab_style':'rounded early ER2','scope':'Enterable static train; no driving or door animation','cars':{}}
    for kind,coll in cars.items():
        for c in cars.values():c.hide_viewport=False;c.hide_render=c!=coll
        bpy.ops.object.select_all(action='DESELECT')
        for ob in coll.objects:ob.select_set(True)
        bpy.context.view_layer.objects.active=next(o for o in coll.objects if o.type=='MESH')
        # Save each car in isolation. Library write includes only this car scene and dependencies.
        carscene=bpy.data.scenes.new('ER2_'+kind);carscene.collection.children.link(coll);carscene.unit_settings.system='METRIC';carscene.unit_settings.scale_length=1
        bpy.data.libraries.write(str(sources/('ER2_'+kind+'.blend')),{carscene},fake_user=True)
        bpy.data.scenes.remove(carscene)
        bpy.ops.export_scene.fbx(filepath=str(exports/('ER2_'+kind+'.fbx')),use_selection=True,object_types={'MESH'},apply_unit_scale=True,apply_scale_options='FBX_SCALE_UNITS',axis_forward='-Z',axis_up='Y',bake_anim=False,path_mode='COPY',embed_textures=True,use_mesh_modifiers=True)
        tris=0
        for ob in coll.objects:ob.data.calc_loop_triangles();tris+=len(ob.data.loop_triangles)
        manifest['cars'][kind]={'meshes':len(coll.objects),'triangles':tris,'source':'Sources/ER2_'+kind+'.blend','fbx':'FBX/ER2_'+kind+'.fbx'}
        print('CAR_SAVED',kind,len(coll.objects),tris,flush=True)
    for c in cars.values():c.hide_render=False
    assembly=bpy.data.collections.new('ER2_FourCar_Consist');scene.collection.children.link(assembly)
    for index,(kind,y,rot) in enumerate([('Head',0,0),('Motor',20.30,0),('Motor',40.60,math.pi),('Head',60.90,math.pi)]):
        for src in cars[kind].objects:
            ob=src.copy();assembly.objects.link(ob);ob.name=f'Car{index+1:02d}_'+src.name
            ob.rotation_euler.z+=rot;ob.location=Vector((-src.location.x,-src.location.y,src.location.z)) if rot else src.location.copy();ob.location.y+=y
            ob['er2_car']=index+1
    for coll in cars.values():bpy.data.collections.remove(coll)
    bpy.data.orphans_purge(do_recursive=True)
    scene['ER2_description']='Post-apocalyptic ER2, four-car Head-Motor-Motor-Head consist, enterable vestibules and gangways.'
    scene['ER2_static']=True
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                area.spaces.active.region_3d.view_distance=70;area.spaces.active.region_3d.view_location=(0,22,2)
                area.spaces.active.region_3d.view_rotation=Vector((-34,53,-20)).to_track_quat('-Z','Y')
                area.spaces.active.clip_end=500;area.spaces.active.shading.type='MATERIAL'
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'ER2_PostApocalyptic.blend'))
    (ROOT/'manifest.json').write_text(json.dumps(manifest,indent=2))
    print('ER2_BUILD_COMPLETE',flush=True)

if __name__=='__main__':
    main()
