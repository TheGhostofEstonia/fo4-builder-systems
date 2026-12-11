"""Original surfaces in metres. All petals, leaflets, involucral bracts and pedicels are geometry."""
import math
import random
from mathutils import Vector
from palette import CELL

TAU=math.tau
Z=Vector((0,0,1))
def radial(a):return Vector((math.cos(a),math.sin(a),0))
def ring(a,ex,ey):return ex*math.cos(a)+ey*math.sin(a)
def basis(axis):
    axis=axis.normalized()
    aux=Z if abs(axis.z)<.86 else Vector((1,0,0))
    ex=axis.cross(aux).normalized()
    return ex,axis.cross(ex)


class Plant:
    def __init__(self,seed):
        self.r=random.Random(seed)
        self.v=[];self.f=[];self.uv=[];self.blooms=[]

    def surface(self,col,vertices,faces,coords):
        offset=len(self.v);i=CELL[col]
        self.v.extend(vertices)
        for face in faces:
            self.f.append(tuple(offset+j for j in face))
            self.uv.append([((i%8+.043+coords[j][0]*.914)/8,
                             (3-i//8+.043+coords[j][1]*.914)/4) for j in face])

    def tube(self,pts,radii,col='stem',sides=5):
        vs=[];fs=[];uv=[]
        for k,pos in enumerate(pts):
            axis=(pts[min(k+1,len(pts)-1)]-pts[max(0,k-1)]).normalized()
            if k==0:ex,ey=basis(axis)
            else:ex=(ex-axis*ex.dot(axis)).normalized();ey=axis.cross(ex)
            for j in range(sides):
                vs.append(pos+ring(TAU*j/sides,ex,ey)*radii[k]);uv.append((j/(sides-1),k/(len(pts)-1)))
            if k:
                for j in range(sides):
                    a=(k-1)*sides+j;b=(k-1)*sides+(j+1)%sides
                    fs.append((a,b,b+sides,a+sides))
        self.surface(col,vs,fs,uv)

    def bulb(self,pos,axis,r,h,col,tiers=4,sides=10):
        plane=axis.normalized();ex,ey=basis(plane);vs=[pos-plane*h];uv=[(.5,0)];fs=[]
        for row in range(1,tiers+1):
            phi=math.pi*row/(tiers+1)-math.pi/2
            for j in range(sides):
                vs.append(pos+plane*math.sin(phi)*h+ring(TAU*j/sides,ex,ey)*(math.cos(phi)*r));uv.append((j/(sides-1),row/(tiers+1)))
                if row==1:fs.append((0,1+(j+1)%sides,1+j))
                else:
                    a=1+(row-2)*sides+j;b=1+(row-2)*sides+(j+1)%sides
                    fs.append((a,b,b+sides,a+sides))
        top=len(vs);vs.append(pos+plane*h);uv.append((.5,1))
        for j in range(sides):fs.append((top,top-sides+j,top-sides+(j+1)%sides))
        self.surface(col,vs,fs,uv)

    def blade(self,o,d,wide,length,width,profile,col,*,arch=0,fold=0,curl=0,scallop=0,crimp=0):
        d=d.normalized()
        wide=(wide-d*d.dot(wide)).normalized()
        if wide.length<.05:wide=basis(d)[0]
        normal=d.cross(wide).normalized()
        if normal.z<-.2:normal=-normal
        vs=[];uv=[];fs=[]
        for j,w in enumerate(profile):
            t=j/(len(profile)-1)
            spine=o+d*(length*t)+normal*length*(arch*math.sin(math.pi*t)+curl*t*t)
            for k,side in enumerate((-1,0,1)):
                asym=1+(scallop*(1 if (j+k)%2 else -.65)) if j not in (0,len(profile)-1) else 1
                lift=abs(side)*(fold*w*width+crimp*math.sin(j*2.7+side)*length*t)
                vs.append(spine+wide*(side*w*width*asym)+normal*lift);uv.append((k*.5,t))
            if j:
                for k in (0,1):
                    a=(j-1)*3+k;fs.append((a,a+3,a+4,a+1))
        self.surface(col,vs,fs,uv)

    def leaf(self,o,angle,L,W,typ='blade',slope=.28):
        side=radial(angle+math.pi/2);d=radial(angle)+Z*slope
        if typ=='rosette':profile=[.02,.16,.35,.60,.84,1,.96,.65,.14]
        elif typ=='primula':profile=[.10,.24,.68,.91,.98,1,.91,.68,.29,.035]
        elif typ in ('clover','leaflet'):profile=[.05,.51,.84,.99,.97,.72,.28,.05]
        elif typ=='sage':profile=[.09,.67,1,.91,.63,.3,.035]
        else:profile=[.08,.57,.91,1,.88,.53,.18,.025]
        self.blade(o,d,side,L,W,profile,typ,arch=.085,fold=.18,curl=-.13,
                   scallop=.10 if typ in ('blade','rosette','primula') else .025)

    def spoon(self,base,d,side,L,W,pigment,lift=.16,pleat=.015):
        """A continuous rounded, concave petal ruled by its midrib and ruffled margin."""
        d=d.normalized()
        side=(side-d*d.dot(side)).normalized()
        normal=d.cross(side).normalized()
        if normal.z<-.16:normal=-normal
        verts=[];uv=[];fs=[]
        for j,(t,w) in enumerate(((0,.075),(.24,.43),(.52,.83),(.78,1),(1,.81))):
            for k in range(7):
                u=k/3-1
                edge=1-.28*u*u*max(0,(t-.45)/.55)
                h=L*(lift*t*t+.075*u*u*t+pleat*math.cos(10*u+2*t)*t)
                verts.append(base+d*L*t*edge+side*W*w*u+normal*h)
                uv.append((k/6,t))
                if j and k:
                    c=j*7+k;fs.append((c-8,c-1,c,c-7))
        self.surface(pigment,verts,fs,uv)

    def palmate(self,o,a,l):
        stalk=o+(radial(a)+Z*.25)*l*.43
        self.tube([o,stalk],[.0014,.0008],sides=4)
        for j in (-2,-1,0,1,2):
            angle=a+j*.38
            self.blade(stalk,radial(angle)+Z*.18,radial(angle+1.57),l*(1-.12*abs(j)),l*.105,
                       [.08,.32,.72,.32,.9,.45,.65,.03],'blade',arch=.09,fold=.2,scallop=.17)

    def compound(self,o,a,l,trefoil=False):
        end=o+(radial(a)+Z*.18)*l
        self.tube([o,end],[l*.048,l*.025],sides=4)
        for j in (-1,0,1):self.leaf(end,a+j*1.03,l*(1.17-.10*abs(j)),l*.34,'leaflet' if trefoil else 'clover',.19+abs(j)*.16)
        if trefoil:
            for j in (-1,1):self.leaf(o.lerp(end,.27),a+j*1.35,l*.66,l*.21,'leaflet',.3)

    def feather(self,o,a,l,poppy=False):
        d=(radial(a)+Z*.25).normalized();side=radial(a+1.57)
        self.tube([o,o+d*l],[.0019 if poppy else .0012,.00035],sides=3)
        count=5 if poppy else 8
        for j in range(count):
            t=(j+.6)/(count+.5);width=l*(.1+.2*math.sin(math.pi*t))*(1-.24*t)
            for sign in (-1,1):
                base=o+d*l*t
                pin=(d*.5+side*sign).normalized()
                if poppy:
                    self.blade(base,pin,Z*.33+d,width,.012,[.12,.65,1,.31,.52,.025],'summer',arch=.062)
                else:
                    self.blade(base,pin,d,width,.0025,[.25,1,.61,.025],'fern')
                    for q in (0.25,.48,.71):
                        for k in (-1,1):
                            self.blade(base+pin*width*q,(pin*.55+d*k).normalized(),d,width*(.29-.12*q),.0014,[.18,1,.06],'fern')

    def disc(self,p,n,r,white,common=False):
        n=n.normalized();ex,ey=basis(n);a0=self.r.random()*TAU
        self.bulb(p-n*r*.13,n,r*.47,r*.20,'bract')
        count=27 if common else 22
        for j in range(count):
            a=a0+TAU*j/count;d=ring(a,ex,ey);w=ring(a+math.pi/2,ex,ey)
            self.blade(p+d*r*.30,d+n*self.r.uniform(-.13,.14),w,r*self.r.uniform(.76,.88),r*(.061 if common else .088),
                       [.16,.59,.9,1,.86,.48],white,arch=.14,fold=.10,curl=self.r.uniform(-.24,.19))
        self.bulb(p+n*r*.075,n,r*.40,r*.23,'pollen',4,15)
        for k in range(32):
            t=math.sqrt((k+.4)/32);d=ring(k*2.39996,ex,ey)
            at=p+d*t*r*.363+n*r*(.083+.22*math.sqrt(1-t*t))
            self.bulb(at,n,r*.040,r*.038,'honey' if k%4 else 'ochreanther',1,4)

    def poppy(self,p,n,r):
        n=n.normalized();ex,ey=basis(n);a0=self.r.random()*TAU
        for j in range(4):
            a=a0+j*TAU/4;d=ring(a,ex,ey);w=ring(a+1.57,ex,ey);vs=[];uv=[];fs=[]
            for row,wide in enumerate((.09,.34,.58,.79,.92,.99,1,.94)):
                t=row/7
                for k in range(15):
                    u=k/7-1;bend=u*r*wide*.96
                    position=p+d*r*t*(1-.42*u*u*t)+w*bend+n*r*(.15+.30*t*t+.23*u*u*t+.035*t*math.sin(13*u+1.1*j)+.019*math.cos(10*t+4*u))
                    vs.append(position);uv.append(((u+1)/2,t))
                    if row and k:
                        z=row*15+k;fs.append((z-16,z-1,z,z-15))
            self.surface('poppy',vs,fs,uv)
        for j in range(19):
            a=a0+j*TAU/19;d=ring(a,ex,ey);at=p+d*r*.30+n*r*.31
            self.tube([p+d*r*.14,at],[r*.017,r*.014],'anther',3)
            self.bulb(at,n,r*.041,r*.07,'anther',2,5)
        self.bulb(p+n*r*.24,n,r*.15,r*.17,'capsule')
        for j in range(8):
            d=ring(j*TAU/8,ex,ey);self.tube([p+n*r*.384,p+n*r*.345+d*r*.127],[r*.017,r*.01],'anther',3)

    def trumpet(self,p,n,r,L,col,throat,divisions=5,rounded=False):
        n=n.normalized();ex,ey=basis(n);vs=[];uv=[];fs=[];count=(4 if rounded else 2)*divisions
        for q,(t,w) in enumerate(((0,.18),(.37,.23),(.72,.58),(1,1))):
            for j in range(count):
                a=TAU*j/count
                wave=(1-math.cos(a*divisions))*.5
                lobed=1-(.24 if rounded else .45)*wave if q==3 else 1
                v=p+n*L*(t-((.043 if rounded else .20)*wave if q==3 else 0))+ring(a,ex,ey)*w*r*lobed
                vs.append(v);uv.append((j/(count-1),t))
                if q:
                    h=(q-1)*count+j;g=(q-1)*count+(j+1)%count;fs.append((h,g,g+count,h+count))
        self.surface(col,vs,fs,uv)
        if throat:self.bulb(p+n*L*.55,n,r*.26,L*.07,throat,2,6)

    def centaurea(self,p,n,r,blue):
        n=n.normalized();ex,ey=basis(n);col='cobalt' if blue else 'knap'
        self.bulb(p-n*r*.26,n,r*.53,r*.54,'bract' if blue else 'scales',4,12)
        for j in range(28):
            t=(j+.5)/28;d=ring(j*2.39996,ex,ey);w=ring(j*2.39996+1.57,ex,ey)
            at=p-n*r*(.73-.78*t)+d*r*(.30+.19*math.sin(math.pi*t))
            self.blade(at,n+d*.30,w,r*.30,r*.13,[.57,1,.83,.3,.04],'paper' if blue else 'scales',arch=.12,scallop=.1)
        for j in range(21 if blue else 38):
            t=math.sqrt((j+.2)/(21 if blue else 38));d=ring(j*2.39996,ex,ey)
            outer=t>.7 and blue;axis=(n*(.48 if outer else 1)+d*(.89 if outer else .26*t)).normalized()
            self.trumpet(p+d*t*r*.43,axis,r*(.27 if outer else .091),r*(.94 if outer else .62),col if outer or not blue else 'violet',None)
            if not blue:
                at=p+d*t*r*.43+axis*r*.47
                self.tube([at,at+axis*r*.29],[r*.023,r*.012],'pink',3)

    def peas(self,p,n,r,shade='ochre'):
        n=n.normalized();ex,ey=basis(n)
        self.blade(p,n+Z*.61,ex,r*.98,r*.55,[.15,.66,.95,1,.69,.34],shade,arch=-.14,fold=.33)
        for sign in (-1,1):
            self.blade(p,n+ex*sign*.42-Z*.24,ey,r*.78,r*.27,[.18,.74,1,.72,.17],shade,arch=.13,fold=.34)
        self.blade(p,n-Z*.34,ex,r*.69,r*.24,[.15,.7,1,.61,.07],'cream' if shade=='ochre' else 'pink',arch=-.24,fold=.48)

    def clover(self,p,n,r):
        n=n.normalized();ex,ey=basis(n)
        self.bulb(p+n*r*.20,n,r*.58,r*.61,'claret')
        for j in range(73):
            t=(j+.5)/73;h=(2*t-1)*.965
            d=ring(j*2.39996,ex,ey)
            at=p+n*r*(.23+.74*h)+d*r*.56*math.sqrt(1-h*h)
            axis=(n*(.17+.77*t)+d*(1.16-.62*t)).normalized()
            side=n.cross(d)
            self.blade(at,axis,side,r*.53,r*.166,[.16,.41,.69,1,.91,.4,.06],
                       'claret' if j%3 else 'pink',arch=.15,fold=.42,curl=-.15)
            pt=at+axis*r*.17
            self.blade(pt,(axis-side*.15).normalized(),side,r*.28,r*.091,[.10,.66,1,.61,.09],'pink',arch=-.18)

    def butter(self,p,n,r):
        n=n.normalized();ex,ey=basis(n)
        for j in range(5):
            a=j*TAU/5;d=ring(a,ex,ey);w=ring(a+1.57,ex,ey)
            self.spoon(p,d+n*.20,w,r,r*.47,'wax',lift=.31)
        self.bulb(p+n*r*.12,n,r*.25,r*.16,'capsule')
        for j in range(13):
            d=ring(j*TAU/13,ex,ey);self.bulb(p+d*r*.25+n*r*.16,n,r*.044,r*.067,'ochreanther',2,4)

    def yarrow(self,p,n,r):
        n=n.normalized();ex,ey=basis(n)
        for j in range(10):
            d=ring(j*2.39996,ex,ey);distance=r*math.sqrt((j+.3)/10)
            at=p+d*distance+n*(r*(.6-.13*distance/r));mid=p.lerp(at,.46)-n*r*.09
            self.tube([p,mid,at],[.0011,.00085,.0005],sides=3)
            for q in range(3 if j%3 else 2):
                ray=ring(q*2.39996+j,ex,ey)
                center=at+ray*.004
                for k in range(5):
                    radialpet=ring(k*TAU/5+.42*q,ex,ey)
                    self.blade(center,radialpet+n*.12,n.cross(radialpet),.0032,.00172,[.2,.96,.7],'white',arch=.05,fold=.14)
                self.bulb(center+n*.0006,n,.0013,.0009,'cream',1,5)
