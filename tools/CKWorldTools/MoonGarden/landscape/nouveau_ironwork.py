"""Cast and chased Art Nouveau metalwork. Geometry dimensions are in metres."""
import math
from mathutils import Vector

def tube(mesh, material, points, radii, sides=6):
    pts=[Vector(p) for p in points]
    if isinstance(radii,(float,int)):
        radii=[radii]*len(pts)
    vertices=[]
    for i,(p,r) in enumerate(zip(pts,radii)):
        t=(pts[min(i+1,len(pts)-1)]-pts[max(i-1,0)]).normalized()
        if i==0:
            basis=Vector((0,0,1)) if abs(t.z)<.88 else Vector((1,0,0))
            n=t.cross(basis).normalized()
        else:
            n=(n-t*t.dot(n)).normalized()
        b=t.cross(n)
        for j in range(sides):
            ang=j*math.tau/sides
            vertices.append(tuple(p+r*(n*math.cos(ang)+b*math.sin(ang))))
    faces=[tuple(range(sides-1,-1,-1))]
    for i in range(len(pts)-1):
        for j in range(sides):
            a=sides*i+j;other=sides*i+(j+1)%sides
            faces.append((a,other,other+sides,a+sides))
    faces.append(tuple((len(pts)-1)*sides+j for j in range(sides)))
    mesh.add(material,vertices,faces)

def bezier(p0,p1,p2,p3,n=14):
    a,b,c,d=map(Vector,(p0,p1,p2,p3))
    return [(1-t)**3*a+3*(1-t)**2*t*b+3*(1-t)*t*t*c+t**3*d for t in (i/n for i in range(n+1))]

def rosette(mesh,mat,point,rx,ry,rz):
    x,y,z=point
    seg=10; vs=[]; fs=[]
    for j in range(7):
        a=-math.pi/2+math.pi*j/6
        for i in range(seg):
            q=math.tau*i/seg
            vs.append((x+rx*math.cos(a)*math.cos(q),y+ry*math.cos(a)*math.sin(q),z+rz*math.sin(a)))
    for j in range(6):
        for i in range(seg):
            a=j*seg+i;b=j*seg+(i+1)%seg
            fs.append((a,b,b+seg,a+seg))
    mesh.add(mat,vs,fs)

def ring_strip(mesh,mat,levels,sides,turn=0,closed=False):
    """Revolve a section without making an opaque disc across the opening."""
    vertices=[(r*math.cos(turn+i*math.tau/sides),r*math.sin(turn+i*math.tau/sides),z)
              for z,r in levels for i in range(sides)]
    faces=[]
    for j in range(len(levels) if closed else len(levels)-1):
        k=(j+1)%len(levels)
        for i in range(sides):
            ii=(i+1)%sides
            faces.append((j*sides+i,j*sides+ii,k*sides+ii,k*sides+i))
    mesh.add(mat,vertices,faces)

def roof_skin(mesh,profile,turn):
    # Six folded sheet panels share ring vertices. A slight camber catches a different
    # reflection across each panel. Its return surface and rolled hem close the sheet.
    stations=5
    sides=6*stations
    vertices=[]
    for z,r in profile:
        for i in range(sides):
            sector,t=divmod(i,stations);t=t/stations
            a=turn+sector*math.tau/6
            b=a+math.tau/6
            x=(1-t)*math.cos(a)+t*math.cos(b);y=(1-t)*math.sin(a)+t*math.sin(b)
            bulge=(1+.024*math.sin(math.pi*t))
            vertices.append((r*x*bulge,r*y*bulge,z))
    faces=[]
    for j in range(len(profile)):
        k=(j+1)%len(profile)
        for i in range(sides):
            ii=(i+1)%sides
            faces.append((j*sides+i,j*sides+ii,k*sides+ii,k*sides+i))
    mesh.add('Roof',vertices,faces)

def lantern(p):
    turn=math.pi/6
    p.wheel('Stone',[(-.11,.274),(.032,.277),(.059,.257),(.1,.245),(.124,.212)],8,turn)
    p.wheel('Iron',[(.117,.197),(.133,.205),(.148,.202),(.162,.16),(.179,.15),
        (.197,.153),(.213,.14),(.241,.132),(.265,.101),(.303,.087),(.34,.078),
        (.63,.064),(.715,.074),(.765,.101),(.79,.125),(.809,.122)],32)
    for z,r,w in [(.14,.202,.005),(.202,.15,.006),(.275,.097,.004),(.745,.086,.005),(.801,.127,.006)]:
        ring_strip(p,'Silver',[(z,r),(z+.002,r+.001),(z+w,r),(z+w+.001,r-.002),(z,r-.003)],32,closed=True)
    for i in range(8):
        a=turn+math.tau*i/8
        pos=(.175*math.cos(a),.175*math.sin(a))
        p.wheel('Iron',[(.145,.017),(.149,.018),(.16,.0145)],6,a,pos)
        rosette(p,'Silver',(pos[0],pos[1],.159),.006,.006,.003)
        # Reeds flared into cast, asymmetric leaves around the shaft.
        def radial(rad,da,z):return (rad*math.cos(a+da),rad*math.sin(a+da),z)
        for sign in (-1,1):
            q=bezier(radial(.094,0,.273),radial(.091,sign*.40,.37),radial(.065,sign*.28,.57),radial(.069,0,.67),18)
            tube(p,'Silver' if sign==1 else 'Iron',q,[.0015+.0038*math.sin(math.pi*j/(len(q)-1)) for j in range(len(q))])
    # Cast cup supporting the glazed head and its replaceable burner.
    p.wheel('Iron',[(.785,.114),(.805,.16),(.825,.187),(.842,.202),(.852,.222),(.872,.221),
        (.894,.206),(.907,.232),(.925,.237),(.941,.226)],6,turn)
    for z,r in [(.851,.223),(.921,.238),(1.392,.297),(1.42,.315)]:
        ring_strip(p,'Silver',[(z,r),(z+.003,r+.001),(z+.006,r),(z+.006,r-.004),(z,r-.004)],6,turn,True)
    p.wheel('Bronze',[(.925,.075),(.956,.076),(.968,.059),(.988,.053),(1.011,.052)],28)
    ring_strip(p,'Silver',[(.962,.063),(.968,.065),(.970,.061),(.962,.060)],28,closed=True)
    p.wheel('Mantle',[(.987,.022),(1.009,.041),(1.042,.059),(1.083,.066),(1.133,.060),
                      (1.176,.037),(1.213,.017),(1.226,.008)],28)
    ring_strip(p,'ClearGlass',[(.958,.087),(1.013,.111),(1.084,.111),(1.165,.096),(1.219,.071),
        (1.30,.060),(1.315,.065),(1.324,.064),(1.324,.061)],32)
    for i in range(6):
        a=turn+(i+.5)*math.tau/6;cs,sn=math.cos(a),math.sin(a)
        def panel(u,z,out=0):
            radius=(.225+.072*(z-.931)/(.46))*math.cos(math.pi/6)+out
            return (radius*cs-u*sn,radius*sn+u*cs,z)
        vb,vt=.113,.148
        # Five sections across old rolled sheet. Subtle bowing produces a continuous,
        # moving reflection even at a shallow viewing angle.
        pv=[];pf=[]
        for zi,z in enumerate((.933,1.035,1.167,1.303,1.395)):
            height=(z-.933)/(1.395-.933);width=vb+(vt-vb)*height
            for ui in range(7):
                u=ui/3-1
                pv.append(panel(u*width,z,.0028*(1-u*u)*math.sin(height*math.pi)+.0007*math.sin(5.1*u)))
                if zi and ui:
                    c=len(pv)-1;pf.append((c-8,c-7,c,c-1))
        p.add('SeedGlass',pv,pf)
        for s in (-1,1):
            # Broad cast ribs carry the load, silver lead follows the actual glass surface.
            stem=bezier(panel(s*(vb+.003),.932,.006),panel(s*.119,1.03,.009),
                        panel(s*.136,1.30,.012),panel(s*(vt+.006),1.405,.009),14)
            tube(p,'Iron',stem,.0115,8)
            tube(p,'Silver',[Vector(q)+Vector((.008*cs,.008*sn,0)) for q in stem],.0032,6)
            # Folded-iris motif: broad at the rim, curling inward at the tip.
            spans=[((s*.115,1.35),(s*.070,1.324),(s*.085,1.263),(s*.033,1.208)),
                   ((s*.033,1.208),(s*.004,1.169),(s*.025,1.13),(s*.079,1.113)),
                   ((s*.079,1.113),(s*.106,1.103),(s*.095,1.074),(s*.077,1.079)),
                   ((s*.077,1.079),(s*.063,1.084),(s*.067,1.098),(s*.079,1.098))]
            points=[]
            for span in spans:
                curve=bezier(*[panel(u,z,.004) for u,z in span],9)
                points.extend(curve if not points else curve[1:])
            tube(p,'Silver',points,[.0021+.0018*(1-j/(len(points)-1)) for j in range(len(points))],6)
            points=bezier(panel(0,.965,.005),panel(s*.014,1.045,.007),panel(s*.081,1.022,.008),panel(s*.084,.993,.006),13)
            tube(p,'Silver',points,[.0034-.0017*j/(len(points)-1) for j in range(len(points))],6)
        # Pinned opal lancet; a narrow opening at the top lets light catch the edge.
        pts=[panel(0,1.22,.006),panel(-.027,1.293,.007),panel(0,1.367,.006),panel(.027,1.293,.007)]
        p.add('Opal',pts,[(0,1,2,3)])
        tube(p,'Silver',pts+[pts[0]],.0033,6)
        for z in (.952,1.378):
            q=panel(-.093 if i==1 else .093,z,.012)
            rosette(p,'Silver',q,.006,.006,.006)
        if i==1:
            for z in (1.003,1.292):
                tube(p,'Bronze',[panel(-.106,z,.023),panel(-.112,z+.044,.022)],.007,10)
            latch=bezier(panel(.094,1.147,.015),panel(.079,1.147,.032),panel(.073,1.123,.032),panel(.077,1.118,.019))
            tube(p,'Bronze',latch,.0058,8)
    # A full standing-seam iron roof. The lower annulus is its sloped soffit.
    profile=[(1.382,.293),(1.4,.309),(1.417,.315),(1.432,.348),(1.438,.393),
        (1.451,.400),(1.459,.390),(1.459,.355),(1.472,.318),(1.501,.251),
        (1.535,.192),(1.581,.133),(1.62,.088),(1.63,.081)]
    inner=[(1.63,.074),(1.611,.084),(1.572,.128),(1.527,.187),(1.492,.248),
           (1.463,.315),(1.450,.355),(1.444,.386),(1.440,.347),(1.421,.298),
           (1.405,.288),(1.382,.281)]
    roof_skin(p,profile+inner,turn)
    for i in range(6):
        a=turn+i*math.tau/6;cs,sn=math.cos(a),math.sin(a)
        tube(p,'Silver',[(cs*(r+.001),sn*(r+.001),z+.0035) for z,r in profile[5:]],.0048,7)
    p.wheel('Iron',[(1.625,.078),(1.638,.082),(1.647,.063)],18)
    for i in range(12):
        a=i*math.tau/12
        tube(p,'Bronze',[(.056*math.cos(a),.056*math.sin(a),1.64),(.049*math.cos(a),.049*math.sin(a),1.693)],.0046,6)
    p.wheel('Iron',[(1.69,.060),(1.697,.071),(1.705,.074),(1.725,.044)],20)
    p.wheel('Silver',[(1.72,.035),(1.732,.037),(1.746,.028),(1.77,.018),(1.794,.0035)],18)

def border_top(mesh,side,x,y):
    # The inlaid face shares the curb top rather than floating over it.
    a,b=x-.287/2,x+.287/2
    mesh.add('CurbMosaic',[(a,y-.518,.04),(b,y-.518,.04),(b,y+.518,.04),(a,y+.518,.04)],[(0,1,2,3)])

