"""Open granite sanctuary. Only the two side eaves and the rear lintel span posts."""
from math import cos,sin,pi

POSTS=[(x,y) for x in (-155,155) for y in (-93,93)]

def build(mesh,tube,band,ellipsoid):
    def pier(label,x,y,profile,mat):
        vs=[];fs=[]
        for w,z,c in profile:
            outline=[(w,w-c),(w-c,w),(-w+c,w),(-w,w-c),(-w,-w+c),(-w+c,-w),(w-c,-w),(w,-w+c)]
            vs.extend((x+xx,y+yy,z) for xx,yy in outline)
        fs.append(tuple(reversed(range(8))))
        for k in range(len(profile)-1):
            for i in range(8):
                a=k*8+i;b=k*8+(i+1)%8;fs.append((a,b,b+8,a+8))
        fs.append(tuple(range(len(vs)-8,len(vs))))
        return mesh(label,vs,fs,mat,False)
    for x,y in POSTS:
        pier('Hewn pillar plinth',x,y,[(19,-2,2),(20,1,2.4),(20,6,2.4),(17,9,2),(16,14,2),(14,17,2)],'Granite')
        pier('Plinth shadow bead',x,y,[(15.7,12.5,2),(16,14,2),(15,15.2,2)],'Basalt')
        pier('Chamfered granite pier',x,y,[(13,16,2.6),(14,20,3.8),(12.3,25,3.2),(10.8,56,2.8),(9.8,120,2.6),(9.8,169,2.5),(10.4,177,3.2),(12,181,3)],'Granite')
        pier('Carved upper neck',x,y,[(11.5,177,3),(12.7,181,3),(12.7,184,3),(11.8,186,3)],'Basalt')
        pier('Stepped capital',x,y,[(11.8,185,2.8),(12.4,188,3),(15.6,192,3),(17.3,196,3),(17.3,199,3),(18.7,201,3),(18.7,205,3)],'Granite')
        pier('Capital gilded reveal',x,y,[(13.5,189.3,3),(14.6,190.4,3),(14.6,191.0,3)],'Gold')
        # A scalloped lotus relief is carved into the two exposed faces of each pier.
        front=y-10.95
        for sign in (-1,1):
            points=[(x,front,106),(x+sign*2,front,112),(x+sign*5.2,front,118),
                    (x+sign*5.8,front,124),(x+sign*2,front,132),(x,front,137)]
            tube('Lotus relief',points,[.18,.34,.47,.42,.29,.12],'Basalt',8)
        for side in (-1,1):
            z=121
            tube('Stem engraving',[(x,front,113),(x+side*2,front,117),(x+side*2.7,front,z),(x,front,129)],[.12,.24,.22,.13],'Bronze',7)

    def eave(name,axis,fixed,L,width,depth,z0,rise,mat):
        verts=[];faces=[];cross=[(-width*.94,0),(-width,-depth*.14),(-width*.91,-depth*.34),
            (-width*.69,-depth*.48),(-width*.67,-depth*.82),(-width*.54,-depth),(width*.54,-depth),
            (width*.67,-depth*.82),(width*.69,-depth*.48),(width*.91,-depth*.34),
            (width,-depth*.14),(width*.94,0)]
        for k in range(41):
            u=k/20-1;s=u*L;z=z0+rise*abs(u)**3.0
            for w,h in cross:
                v=(fixed+w,s,z+h) if axis=='Y' else (s,fixed-w,z+h)
                verts.append(v)
        n=len(cross)
        for k in range(40):
            for i in range(n):
                a=k*n+i;b=k*n+(i+1)%n;faces.append((a,b,b+n,a+n))
        faces.extend([tuple(reversed(range(n))),tuple(range(len(verts)-n,len(verts)))])
        ob=mesh(name,verts,faces,mat,False)
        # Correct overall face orientation on the swept caps as a closed solid.
        import bmesh
        bm=bmesh.new();bm.from_mesh(ob.data);bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));bm.to_mesh(ob.data);bm.free()

    for x in (-155,155):
        eave('Longitudinal stone architrave','Y',x,118,12,10,208,2,'Granite')
        eave('Longitudinal eave reveal','Y',x,131,17,6.1,212.5,7.3,'Basalt')
        eave('Sweeping granite side cap','Y',x,139,23,9.5,219,10.8,'Granite')
        eave('Glazed crest tile','Y',x,132,10,4.0,221.8,10.8,'Basalt')
        # Narrow transverse seams and slightly proud ridge tiles give the cap scale.
        for j in range(-7,8):
            u=j/8;y=132*u;z=221.8+10.8*abs(u)**3
            tube('Ridge roll',[(x-8.8,y,z-.3),(x,y,z+.45),(x+8.8,y,z-.3)],[.45,.65,.45],'Basalt',8)
        for y in (-131,131):
            band('Gilt end collar',[(2.8,228.2),(3.3,228.9),(3.1,229.9)],'Gold',18,(x,y,0))
            ellipsoid('Stone finial bud',(x,y,232.2),(3,3,5.0),'Basalt',segments=20,rings=12)
    # A shallow lintel behind the basin frames the moon through its central opening.
    eave('Rear sanctuary lintel','X',93,170,11,12.0,211.5,3.1,'Granite')
    eave('Rear shadow course','X',93,179,11.8,4.8,215.8,5.0,'Basalt')
    eave('Cambered rear capstone','X',93,186,15,7.7,220.3,10.8,'Granite')
    for side in (-1,1):
        x=side*155
        # Three small stone corbels spring inward from each rear capital.
        for j in range(3):
            tube('Rear corbel',[(x,93+(j-1)*3,181),(x-side*5,93+(j-1)*3,190),
                            (x-side*13,93+(j-1)*3,196),(x-side*24,93+(j-1)*3,201)],
                 [2.4,3.4,3.1,1.8],'Granite',8)

def collision(lib,nif_collision,path):
    verts=[];tris=[]
    def box(x,y,z,X,Y,Z):
        base=len(verts)
        verts.extend([(x,y,z),(X,y,z),(X,Y,z),(x,Y,z),(x,y,Z),(X,y,Z),(X,Y,Z),(x,Y,Z)])
        for face in [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]:
            tris.extend([tuple(base+face[i] for i in (0,1,2)),tuple(base+face[i] for i in (0,2,3))])
    for x,y in POSTS:
        box(x-19,y-19,-2,x+19,y+19,17)
        box(x-11.7,y-11.7,17,x+11.7,y+11.7,186)
        box(x-17,y-17,186,x+17,y+17,205)
    for x in (-155,155):box(x-18,-134,202,x+18,134,221)
    box(-177,80,202,177,106,223)
    nif=lib.NifFile(str(path))
    packed=nif_collision.add(nif,[(verts,tris)],lib)
    nif.save();nif_collision.verify(lib.NifFile(str(path)),packed,lib)
