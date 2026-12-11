"""Centimetre-scale botanical meshes. Each flower, leaf blade and supporting stem is geometry."""
import math
import random
from mathutils import Vector
from math import sin,cos,pi,tau

up=Vector((0,0,1))
def vec(x=0,y=0,z=0):return Vector((x,y,z))
def polar(a):return vec(cos(a),sin(a))
def frame(axis):
    a=axis.normalized();r=a.cross(up if abs(a.z)<.87 else vec(0,1,0)).normalized()
    return r,a.cross(r).normalized()

class Plant:
    def __init__(self,seed):
        self.rng=random.Random(seed)
        self.verts=[];self.faces=[];self.uvs=[];self.organs={}
    def add(self,organ,tile,verts,faces,uv):
        off=len(self.verts);self.verts.extend(verts);self.faces.extend([tuple(off+j for j in f) for f in faces])
        self.organs.setdefault(organ,[]).extend(range(off,off+len(verts)))
        # 12px gutter around each 512px tile prevents filtering into other organs.
        self.uvs.extend([((tile%4+.025+.95*u)/4,(3-tile//4+.025+.95*v)/4) for u,v in uv])
    def grid(self,organ,tile,rows,n,m,uv=None,top=False):
        faces=[(j*m+i,j*m+i+1,(j+1)*m+i+1,(j+1)*m+i) for j in range(n-1) for i in range(m-1)]
        if top:faces=[face[::-1] for face in faces]
        if uv is None:uv=[(i/(m-1),j/(n-1)) for j in range(n) for i in range(m)]
        self.add(organ,tile,rows,faces,uv)
    def stem(self,pts,radii,tile=5,sides=5,organ='Stalks'):
        pts=[Vector(p) for p in pts];vs=[];first=None
        for j,(p,rad) in enumerate(zip(pts,radii)):
            axis=(pts[min(j+1,len(pts)-1)]-pts[max(j-1,0)]).normalized()
            if first is None:first=frame(axis)[0]
            lateral=(first-axis*first.dot(axis)).normalized()
            if lateral.length_squared<.1:lateral=frame(axis)[0]
            first=lateral;other=axis.cross(lateral)
            for i in range(sides+1):
                a=tau*i/sides;vs.append(p+rad*(cos(a)*lateral+sin(a)*other))
        self.grid(organ,tile,vs,len(pts),sides+1)
    def bud(self,c,axis,length,radius,tile,sides=7,organ='Buds and anthers'):
        u=axis.normalized();r,s=frame(u);vs=[]
        if radius<.39:
            count=min(5,sides)
            vs=[c-u*(length*.5),c+u*(length*.5)]
            uv=[(.5,.02),(.5,.98)]
            for i in range(count):
                a=tau*i/count;vs.append(c+(r*cos(a)+s*sin(a))*radius)
                uv.append((.5+.45*cos(a),.48+.38*sin(a)))
            faces=[f for i in range(count) for f in [(0,2+(i+1)%count,2+i),(1,2+i,2+(i+1)%count)]]
            self.add(organ,tile,vs,faces,uv)
            return
        for t,rr in ((-.48,.08),(-.21,.84),(.13,1),(.41,.6),(.50,.07)):
            for i in range(sides+1):
                a=tau*i/sides;vs.append(c+u*(length*t)+(r*cos(a)+s*sin(a))*radius*rr)
        self.grid(organ,tile,vs,5,sides+1)
    def blade(self,base,a,L,w,zrise,arch,tile=0,style='oval',n=9,twist=0):
        axis=polar(a);right=polar(a+pi/2);vs=[]
        for j in range(n+1):
            t=j/n
            if style=='strap':width=(.57+.56*sin(t*pi))*max(.022,(1-t)**.60)
            elif style=='lance':width=max(.02,sin(pi*t)**.86)*(1.12-.25*t)
            elif style=='lobed':width=max(.015,sin(pi*t)**.84)*(.52+.48*(.5+.5*cos(tau*j/3))**.45)
            elif style=='rugose':width=max(.023,sin(pi*t**1.25)**.57)*(.91+.09*cos(j*pi))
            else:width=max(.015,sin(pi*t)**.69)
            center=base+axis*L*t+right*twist*sin(t*pi*.8)+up*(zrise*t+arch*sin(pi*t))
            for k in range(5):
                u=k/2-1;v=center+right*(u*w*width)+up*(width*w*(.12*(1-abs(u))-.17*u*u+.06*u*sin(4*t)))
                vs.append(v)
        self.grid('Leaf blades',tile,vs,n+1,5,top=True)
        return base+axis*L+up*zrise
    def cordate(self,base,a,length,width):
        f=polar(a);r=polar(a+pi/2);vs=[];uv=[]
        for j in range(6):
            t=j/5
            for k in range(25):
                ang=tau*k/24
                x=sin(ang)**3
                y=(13*cos(ang)-5*cos(2*ang)-2*cos(3*ang)-cos(4*ang))/17
                # The petiole enters the basal sinus while the heart-shaped blade dips away.
                v=base+f*(length*(.23-.67*t*y))+r*(x*width*t*(.96+.04*cos(ang*24)))+up*(.6+t*(1.9*y-.38*x*x))
                vs.append(v);uv.append((.5+.46*x*t,.51-.45*t*y))
        self.grid('Heart-shaped leaves',4,vs,6,25,uv)
    def flower(self,c,face,diam,petals,tile,style='round',stamens=1,phase=None):
        axis=face.normalized();u,v=frame(axis);phase=self.rng.uniform(-1,1) if phase is None else phase
        for j in range(petals):
            a=tau*j/petals+phase;ray=u*cos(a)+v*sin(a);across=axis.cross(ray)
            spread=.54 if petals==5 else .41;L=diam*.5
            if style=='star':spread=.195
            if style=='anemone':spread=.46
            if style=='violet':
                L*=1.24 if j==0 else .87 if j in (2,3) else 1.01
                spread=.54 if j==0 else .48
            vs=[];nt=4 if diam<2 else 6;nw=3 if diam<2 else 5
            for k in range(nt):
                t=k/(nt-1)
                for h in range(nw):
                    w=2*h/(nw-1)-1
                    if style=='star':wid=max(.022,sin(pi*t)**.82)
                    else:wid=(.04+.96*sin(t*pi*.71)**.79)
                    # Lobed primrose corollas and overlapping rounded sepals have different rims.
                    if style=='primrose':cap=.23*abs(w)**2+.11*max(0,1-abs(w)*2)
                    else:cap=.30*abs(w)**2
                    toe=t*(1-cap*t*t)
                    lift=L*(.21*sin(pi*toe)-.055*toe + .08*w*w*t)
                    vs.append(c+ray*(L*toe)+across*(w*L*spread*wid)+axis*lift)
            self.grid('Petals and tepals',tile,vs,nt,nw,top=True)
        if stamens:
            self.bud(c+axis*(diam*.045),axis,diam*.13,diam*.10,14,7)
        if stamens>1:
            for i in range(stamens):
                a=tau*i/stamens;end=c+(u*cos(a)+v*sin(a))*(diam*.14)+axis*(diam*.10)
                self.bud(end,axis,diam*.091,diam*.03,14,5)
    def bell(self,base,axis,length,radius,tile,fox=False):
        axis=axis.normalized();r,s=frame(axis);vs=[];uv=[]
        n=20 if fox else 18;lobes=5 if fox else 6
        for j,(t,w) in enumerate(((0,.24),(.16,.51),(.50,.88),(.82,1),(1,1.08),(1.05,1.19))):
            for k in range(n+1):
                a=tau*k/n;z=t;rr=w;tooth=.5+.5*cos(lobes*a)
                if j>=4:
                    z+=.21*tooth if j==4 else .18*tooth
                    rr+=tooth*(.07 if fox else .17)
                    if not fox and j==5:z-=.12*tooth
                    if fox:z+=.20*max(0,cos(a))
                around=r*cos(a)+s*sin(a)*(.92 if fox else 1)
                vs.append(base+axis*(length*z)+around*(radius*rr))
                uv.append((k/n,min(t/1.05,1)))
        self.grid('Tubular corollas',tile,vs,6,n+1,uv)
        self.bud(base+axis*(length*.05),axis,length*.33,radius*.48,15,7,'Sepals')
        # Dark interior around pollen-bearing stamens remains visible from the mouth.
        for i in range(3 if fox else 2):
            a=tau*i/3+.60;end=base+axis*(length*.78)+(r*cos(a)+s*sin(a))*radius*.32
            self.bud(end,axis,length*.13,radius*.10,14,5)
    def simple(self,c,diam,tile):
        # Tiny individual open florets stay readable as five-lobed silhouettes at distance.
        verts=[c+up*.06];uv=[(.5,.12)]
        phase=self.rng.random()*tau
        for i in range(10):
            a=phase+tau*i/10;r=diam*(.5 if i%2==0 else .24)
            verts.append(c+polar(a)*r+up*(.06 if i%2==0 else -.04))
            uv.append((.5+.46*cos(a),.58+.39*sin(a)))
        faces=[(0,i+1,(i+1)%10+1) for i in range(10)]
        self.add('Small florets',tile,verts,faces,uv)
    def bases(self,count,rad):
        for k in range(count):
            a=k*2.39996+.22*self.rng.random()
            yield polar(a)*(rad*math.sqrt(k/max(count-1,1))*.94),self.rng.uniform(.82,1.12),a

def bluebell(p):
    for b,f,a in p.bases(7,22):
        for i in range(4):p.blade(b,a+i*1.61,18*f,1.04,9*f,11*f,1,'strap',8,2)
        toward=polar(a+.7);h=vec(0,0,33*f);bend=toward*7
        spine=[b+up*(t*h.z)+bend*(t**3)+up*(2*sin(pi*t)) for t in (0,.25,.5,.75,1)]
        p.stem(spine,[.42,.39,.33,.24,.14])
        for i in range(8):
            t=.50+i*.061
            origin=b+up*(h.z*t+2*sin(pi*t))+bend*t**3
            d=polar(a+.7+p.rng.uniform(-.37,.37));end=origin+d*(2.5+.6*sin(i))+up*(.48-i*.10)
            p.stem([origin,end+up*.72,end],[.18,.13,.10],sides=4)
            if i>=6:p.bud(end-up*.75,-up,2.1, .61,9);continue
            p.bell(end,(d*.25-up).normalized(),2.23*f,.64*f,9)

def primrose(p):
    for b,f,a in p.bases(4,13):
        for i in range(8):p.blade(b,a+2.40*i,12*f,p.rng.uniform(1.7,2.5),2*f,4.2*f,3,'rugose',16,.7)
        for i in range(6):
            ang=a+i*2.4;reach=polar(ang)*p.rng.uniform(2,7)
            top=b+reach+up*p.rng.uniform(8.5,15)*f
            p.stem([b,b+reach*.56+up*6,top],[.21,.18,.13],sides=5)
            p.flower(top,up+polar(ang)*.5,3.8*f,5,7,'primrose')

def violet(p):
    for b,f,a in p.bases(6,14):
        for i in range(5):
            ang=a+2.4*i;org=b+polar(ang)*3+up*p.rng.uniform(3,5)
            p.stem([b,org],[.13,.1],sides=4);p.cordate(org,ang,6.1*f,2.6*f)
        for i in range(3):
            ang=a+i*2.4;face=(polar(ang)+up*.57).normalized();tip=b+polar(ang)*3.1+up*(8+2.9*i)*f
            p.stem([b,tip-face*1.1+up*.8,tip],[.16,.11,.08],sides=4)
            p.bud(tip-face*.73,face,1.3,.24,8,7,'Sepals')
            p.flower(tip,face,2.35*f,5,8,'violet',1,phase=-pi/2)

def anemone(p):
    for b,f,a in p.bases(8,19):
        rad=polar(a)*2.5;h=p.rng.uniform(14,24)*f;wh=b+up*h*.67+rad*.45;tip=b+rad+up*h
        p.stem([b,wh,tip],[.20,.17,.11],15)
        for j in range(3):
            ang=a+tau*j/3;st=wh+polar(ang)*2.1
            p.stem([wh,st],[.13,.08],15,4)
            for d in (-.58,0,.58):p.blade(st,ang+d,4.4 if d else 6.1,1.09,-1.7,.93,0,'lobed',12)
        p.flower(tip,up+polar(a+.4)*.68,4.0*f,7 if p.rng.random()<.54 else 6,6,'anemone',11)

def garlic(p):
    for b,f,a in p.bases(6,19):
        for i in range(3):
            az=a+2.4*i;foot=b+polar(az)*2+up*(3.25*f)
            p.stem([b,foot],[.37,.28]);p.blade(foot,az,19*f,2.7*f,3.5*f,7.2*f,0,'lance',10,1)
        h=p.rng.uniform(26,37)*f;top=b+polar(a)*2.4+up*h
        p.stem([b,top],[.43,.30],sides=6)
        for i in range(13):
            az=i*2.39996+a;k=math.sqrt((i+.6)/13)
            offset=polar(az)*(5.4*k)+up*(.9+3.1*(1-k))
            tip=top+offset;p.stem([top,tip],[.102,.065],sides=3)
            p.flower(tip,up+polar(az)*k*1.15,1.62,6,6,'star',1)
        p.blade(top,a,3.3,.50,-1.2,.30,15,'lance',6)

def forget(p):
    for b,f,a in p.bases(7,18):
        for branch in range(2):
            ang=a+branch*1.9;h=p.rng.uniform(19,31)*f;dirn=polar(ang);top=b+dirn*5+up*h
            p.stem([b,b+dirn*1.7+up*h*.43,top],[.24,.19,.12])
            for j in range(5):
                t=.15+j*.15;st=b+(top-b)*t
                p.blade(st,ang+j*2.4,4.8-t*2,.68,2.1,.42,0,'lance',6)
            for i in range(8):
                t=i/8;pt=top+dirn*(t*4.6)+up*(1.2*sin(pi*t)-1.4*t*t)
                if i:p.stem([last,pt],[.105,.075],sides=3)
                last=pt
                if i>=6:p.bud(pt+up*.3,up,.72,.28,8,6);continue
                side=polar(ang+(1 if i%2 else -1)*1.0)*.62
                p.stem([pt,pt+side+up*.48],[.075,.055],sides=3)
                p.flower(pt+side+up*.48,up+dirn*.32,1.12,5,10,stamens=1)

def iris(p):
    for b,f,a in p.bases(3,15):
        for i in range(8):
            # Leaves pair in a flattened fan with sharply folded, overlapping sword blades.
            side=1 if i%2 else -1;ang=a+(0 if side>0 else pi)+p.rng.uniform(-.19,.19)
            p.blade(b+polar(ang)*.6,ang,p.rng.uniform(9,24)*f,1.66*f,
                    p.rng.uniform(47,76)*f,p.rng.uniform(7,19),1,'strap',12,1.5)
        top=b+polar(a)*3.5+up*p.rng.uniform(73,98)*f;p.stem([b,top],[.74,.51],sides=7)
        for j in range(2):
            ang=a+j*2.0;flower=top+polar(ang)*j*9-up*j*12
            if j:p.stem([top-up*25,flower],[.47,.31])
            p.bud(flower-up*1.1,up,3.5,.87,15,7)
            for k in range(3):
                az=ang+k*tau/3;r=polar(az);cross=polar(az+pi/2);vs=[]
                for h in range(10):
                    t=h/9;width=.08+1.68*sin(pi*t*.8)**.85
                    for l in range(7):
                        u=l/3-1;toe=t*(1-.12*u*u)
                        v=flower+r*(6.2*sin(toe*pi*.62))+cross*u*width+up*(2.5*sin(pi*toe)-3.4*toe**2-.35*u*u)
                        vs.append(v)
                p.grid('Reflexed yellow falls',11,vs,10,7,top=True)
                p.blade(flower,az+pi/3,1.9,1.01,5.4,1.30,11,'lance',8)
                p.blade(flower+up*.67,az,3.75,.86,1.56,1.05,11,'lance',8)
            p.blade(flower-up*3,ang,4.4,.75,4.8,.7,1,'lance',8)

def meadowsweet(p):
    for b,f,a in p.bases(3,11):
        top=b+polar(a)*4+up*p.rng.uniform(72,100)*f
        p.stem([b,b+(top-b)*.55,top],[.62,.42,.25],sides=6)
        for j in range(6):
            t=.15+j*.125;ang=a+2.40*j;base=b+(top-b)*t;L=14*(1-t*.37)
            end=base+polar(ang)*L+up*1.8
            p.stem([base,end],[.25,.12])
            for k in range(3):
                root=base+(end-base)*(.20+.20*k)
                for side in (-1,1):p.blade(root,ang+side*.82,4.4+.45*k,1.45,-1,.76,0,'rugose',10)
            p.blade(end,ang,5.9,2.05,-.8,1.2,0,'lobed',12)
        for j in range(8):
            ang=a+2.4*j;k=math.sqrt((j+.2)/8)
            root=top-up*(1+14*k);cluster=top+polar(ang)*(k*8.6)+up*(5.3-13*k+p.rng.uniform(-1.3,1.3))
            p.stem([root,(cluster+root)/2+up*1.1,cluster],[.26,.19,.12],sides=4)
            for k in range(9):
                az=k*2.40;sub=cluster+polar(az)*(1.4+.25*k)+up*p.rng.uniform(.15,1.8)
                p.stem([cluster,sub],[.095,.055],sides=3)
                for r in range(5):
                    c=sub+polar(2.4*r)*(.20+.21*r)+up*p.rng.uniform(.05,.66);p.simple(c,.93,13)
                p.bud(sub+up*.63,up,.43,.20,14,5)

def foxglove(p):
    for b,f,a in p.bases(2,12):
        for j in range(10):
            ang=a+j*2.40;p.blade(b,ang,19*f,4.2*f,4.2,6.4,3,'rugose',14,1.1)
        h=p.rng.uniform(99,123)*f;d=polar(a)
        p.stem([b,b+up*h*.35,b+d*1.8+up*h*.70,b+d*5+up*h],[.80,.65,.45,.17],sides=7)
        for j in range(7):
            t=.16+j*.07;st=b+up*h*t+d*max(0,t-.35)*4
            p.blade(st,a+j*2.4,15*(1-t),2.6*(1-t*.8),3.7*(1-t),1.46,3,'lance',10)
        for j in range(21):
            t=.53+j*.0223;base=b+up*h*t+d*((t-.35)/.65)**2*5
            dirn=polar(a+.87*sin(j*2.4));facing=(dirn*.94-up*.53).normalized()
            tip=base+dirn*(3.0-1.6*j/21)+up*.35
            p.stem([base,tip],[.22,.13],sides=4)
            if j>=16:p.bud(tip,facing,2.8-.13*(j-16),.75-.075*(j-16),12,8);continue
            p.bell(tip,facing,(5.1-.075*j)*f,(1.60-.035*j)*f,12,True)

def fern(p):
    for k in range(10):
        a=k*2.4;f=p.rng.uniform(.82,1.12);d=polar(a)
        reach=p.rng.uniform(36,47)*f;peak=p.rng.uniform(43,58)*f
        def point(t):return d*(reach*t**1.40)+up*(peak*(1-(1-t)**1.72)-13*t**4)
        ps=[point(j/16) for j in range(17)]
        p.stem(ps,[.46*(1-j/19)+.05 for j in range(17)],5,5,'Frond rachises')
        for j in range(12):
            t=.17+j*.067;center=point(t);span=(2+12.6*sin(pi*t**.78)**.85)*(1-.24*t)
            for sign in (-1,1):
                direction=polar(a+sign*(1.12-.29*t));tip=center+direction*span+up*(2.2*sin(pi*t))
                p.stem([center,tip],[.18,.065],2,3,'Pinna rachises')
                divisions=5 if t>.7 else 7
                for h in range(divisions):
                    u=.10+h*.82/(divisions-1);root=center+(tip-center)*u
                    L=(.40+2.84*(1-u)**.64)*sin(pi*t)**.45
                    for side in (-1,1):
                        ray=polar(a+sign*(1.12-.29*t)+side*.84);r=vec(-ray.y,ray.x,0)
                        mid=root+ray*(L*.58)+up*.23;end=root+ray*L+up*.27
                        verts=[root,mid+r*(L*.25),end,mid-r*(L*.25)]
                        p.add('Paired fern pinnules',2,verts,[(2,1,0),(3,2,0)],[(.5,0),(0,.5),(.5,1),(1,.5)])
                p.blade(tip,a+sign*1.05,1.33,.36,.15,.25,2,'lance',4)
    for j in range(3):
        a=j*2.4;dirn=polar(a);base=dirn*1.3;ctr=base+up*(16+3*j)
        ps=[base,ctr-up*2.0]
        for i in range(17):
            ang=pi+i*pi/9;r=(2.7-.115*i)
            ps.append(ctr+dirn*(sin(ang)*r)+up*cos(ang)*r)
        p.stem(ps,[.57,.51]+[.45-i*.014 for i in range(17)],5,6,'Uncurling croziers')

SPECIES={
 'HyacinthoidesNonScripta':('Common bluebell',bluebell),
 'PrimulaVulgaris':('Primrose',primrose),
 'ViolaOdorata':('Sweet violet',violet),
 'AnemoneNemorosa':('Wood anemone',anemone),
 'AlliumUrsinum':('Wild garlic',garlic),
 'MyosotisScorpioides':('Water forget-me-not',forget),
 'IrisPseudacorus':('Yellow flag iris',iris),
 'FilipendulaUlmaria':('Meadowsweet',meadowsweet),
 'DigitalisPurpurea':('Foxglove',foxglove),
 'DryopterisFilixMas':('Male fern',fern),
}
