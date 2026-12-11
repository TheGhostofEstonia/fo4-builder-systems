"""Original, reproducible scalar brush shapes. Blender's bundled NumPy is sufficient.

Run with Blender's python.exe (no bpy, Pillow, downloaded assets or extra packages).
White is coverage; black is protected. These are NOT albedo or measured scans.
All geometry uses explicit material-dependent topology, not a reused noise mask.
"""
from pathlib import Path
import hashlib, json, math, struct, zlib
import numpy as np

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'stencils'
N=1024
SEED=20261120
rng=np.random.default_rng(SEED)
Y,X=np.mgrid[0:N,0:N].astype(np.float32)

def smooth(a):
    a=np.clip(a,0,1)
    return a*a*(3-2*a)

def field(scale=32):
    """Bilinear low-frequency scalar field; never used as standalone geometry."""
    coarse=rng.random((scale+1,scale+1)).astype(np.float32)
    q=np.arange(N,dtype=np.float32)*scale/(N-1)
    qi=np.minimum(q.astype(int),scale-1); t=smooth(q-qi)
    a=coarse[qi[:,None],qi[None,:]]*(1-t[None,:])+coarse[qi[:,None],qi[None,:]+1]*t[None,:]
    b=coarse[qi[:,None]+1,qi[None,:]]*(1-t[None,:])+coarse[qi[:,None]+1,qi[None,:]+1]*t[None,:]
    return a*(1-t[:,None])+b*t[:,None]

def ellipse(dst,cx,cy,rx,ry=None,angle=0,value=1,edge=1.5,mode='max'):
    ry=rx if ry is None else ry
    r=max(rx,ry)+edge+2
    x0=max(0,int(cx-r));x1=min(N,int(cx+r+1)); y0=max(0,int(cy-r));y1=min(N,int(cy+r+1))
    if x0>=x1 or y0>=y1:return
    x=X[y0:y1,x0:x1]-cx;y=Y[y0:y1,x0:x1]-cy;c=math.cos(angle);s=math.sin(angle)
    d=(np.sqrt(((x*c+y*s)/rx)**2+((-x*s+y*c)/ry)**2)-1)*min(rx,ry)
    patch=smooth(.5-d/max(edge,1e-3))*value
    region=dst[y0:y1,x0:x1]
    if mode=='max':np.maximum(region,patch,out=region)
    elif mode=='cut':region*=1-patch

def segment(dst,a,b,r0,r1=None,value=1,edge=1.5):
    r1=r0 if r1 is None else r1
    r=max(r0,r1)+edge+2
    x0=max(0,int(min(a[0],b[0])-r));x1=min(N,int(max(a[0],b[0])+r+1))
    y0=max(0,int(min(a[1],b[1])-r));y1=min(N,int(max(a[1],b[1])+r+1))
    if x0>=x1 or y0>=y1:return
    dx=b[0]-a[0];dy=b[1]-a[1];den=max(dx*dx+dy*dy,1e-6)
    xx=X[y0:y1,x0:x1]-a[0]; yy=Y[y0:y1,x0:x1]-a[1]
    t=np.clip((xx*dx+yy*dy)/den,0,1)
    d=np.sqrt((xx-t*dx)**2+(yy-t*dy)**2)-(r0+(r1-r0)*t)
    patch=smooth(.5-d/max(edge,1e-3))*value
    region=dst[y0:y1,x0:x1];np.maximum(region,patch,out=region)

def polyline(dst,points,width=3,value=1,taper=True):
    n=len(points)-1
    for i in range(n):
        a=math.sin(math.pi*(i+.5)/n)**.55 if taper else 1
        b=math.sin(math.pi*(i+1.5)/(n+1))**.55 if taper else 1
        segment(dst,points[i],points[i+1],max(.25,width*a),max(.25,width*b),value)

def path(start,angle,length,steps=14,meander=.3):
    points=[np.array(start,dtype=float)]
    a=angle
    for i in range(steps):
        a+=rng.normal(0,meander)
        points.append(points[-1]+np.array((math.cos(a),math.sin(a)))*length/steps)
    return points

def blob(dst,cx,cy,r,aspect=1,value=1,irregular=.18):
    """Irregular polar signed-distance island with smooth, unlit coverage."""
    extent=r*max(aspect,1)*(1+irregular*3)+3
    x0=max(0,int(cx-extent));x1=min(N,int(cx+extent+1)); y0=max(0,int(cy-extent));y1=min(N,int(cy+extent+1))
    if x0>=x1 or y0>=y1:return
    x=(X[y0:y1,x0:x1]-cx)/aspect;y=Y[y0:y1,x0:x1]-cy
    angle=np.arctan2(y,x)
    # Independent angular offsets avoid repeated rosette/star signatures.
    samples=rng.uniform(-1,1,24)
    samples=(samples+np.roll(samples,1)+np.roll(samples,-1))/3
    boundary=r*(1+irregular*np.interp((angle+np.pi)/(2*np.pi)*24,np.arange(25),np.r_[samples,samples[0]]))
    patch=smooth(.5-(np.sqrt(x*x+y*y)-boundary)/1.8)*value
    region=dst[y0:y1,x0:x1];np.maximum(region,patch,out=region)

def angular_chip(dst,cx,cy,r,aspect=1,value=1,vertices=8):
    """Straight brittle fracture edges with unequal corners and occasional notches."""
    angles=np.sort(rng.uniform(0,2*np.pi,vertices))
    radii=r*rng.uniform(.55,1.2,vertices)
    corners=np.stack((cx+np.cos(angles)*radii*aspect,cy+np.sin(angles)*radii),axis=1)
    points=[]
    for a,b in zip(corners,np.roll(corners,-1,axis=0)):
        normal=np.array((-(b-a)[1],(b-a)[0]));normal/=max(np.linalg.norm(normal),1e-6)
        for t in np.linspace(0,1,6,endpoint=False):
            # Small edge chips break the perfect polygon while preserving broad facets.
            points.append(a+(b-a)*t+normal*r*rng.normal(0,.035)*math.sin(t*np.pi))
    points=np.asarray(points)
    x0=max(0,int(points[:,0].min()-3));x1=min(N,int(points[:,0].max()+4))
    y0=max(0,int(points[:,1].min()-3));y1=min(N,int(points[:,1].max()+4))
    if x0>=x1 or y0>=y1:return
    xx=X[y0:y1,x0:x1];yy=Y[y0:y1,x0:x1]
    inside=np.zeros(xx.shape,bool);distance=np.full(xx.shape,np.inf,np.float32)
    for a,b in zip(points,np.roll(points,-1,axis=0)):
        dx=b[0]-a[0];dy=b[1]-a[1]
        inside^=((a[1]>yy)!=(b[1]>yy))&(xx<(dx*(yy-a[1])/(dy if abs(dy)>1e-8 else 1e-8)+a[0]))
        t=np.clip(((xx-a[0])*dx+(yy-a[1])*dy)/max(dx*dx+dy*dy,1e-6),0,1)
        d=np.sqrt((xx-a[0]-dx*t)**2+(yy-a[1]-dy*t)**2)
        np.minimum(distance,d,out=distance)
    patch=smooth(.5+np.where(inside,distance,-distance)/1.5)*value
    region=dst[y0:y1,x0:x1];np.maximum(region,patch,out=region)

def disk_points(count,radius=360):
    a=rng.uniform(0,2*np.pi,count);r=np.sqrt(rng.random(count))*radius
    return np.stack((512+r*np.cos(a),512+r*np.sin(a)),axis=1)

def fracture(dst,start,angle,length,width=3,branches=2,meander=.3):
    p=path(start,angle,length,18,meander); polyline(dst,p,width)
    for i in rng.choice(np.arange(3,15),min(branches,12),replace=False):
        heading=math.atan2(*(p[i+1]-p[i])[::-1])+rng.choice([-1,1])*rng.uniform(.6,1.1)
        polyline(dst,path(p[i],heading,length*rng.uniform(.15,.4),8,.3),width*.55)

def cracks_voronoi(count,stretch=(1,1),width=2.5):
    pts=disk_points(count,410)
    d1=np.full((N,N),np.inf,np.float32);d2=d1.copy()
    i1=np.zeros((N,N),np.int16);i2=i1.copy()
    for i,(cx,cy) in enumerate(pts):
        d=((X-cx)/stretch[0])**2+((Y-cy)/stretch[1])**2
        better=d<d1;second=(d<d2)&~better
        i2=np.where(better,i1,np.where(second,i,i2));i1=np.where(better,i,i1)
        d2=np.where(better,d1,np.minimum(d2,d));d1=np.minimum(d1,d)
    # Exact bisector distance prevents broad white wedges outside seed hull.
    separation=np.sqrt(((pts[i1,0]-pts[i2,0])/stretch[0])**2+((pts[i1,1]-pts[i2,1])/stretch[1])**2)
    distance=(d2-d1)/np.maximum(2*separation,1e-6)
    return smooth((width-distance)/.9)

def concrete():
    a=np.zeros((N,N),np.float32)
    for cx,cy in disk_points(18,270):angular_chip(a,cx,cy,rng.uniform(35,125),rng.uniform(.7,1.3),rng.uniform(.65,1),rng.integers(5,11))
    # Aggregate cavities and tiny satellite chips in the large broken area.
    for cx,cy in disk_points(240,375):
        if a[int(cy),int(cx)]>.1:ellipse(a,cx,cy,rng.uniform(1,6),value=rng.uniform(.2,.9),mode='cut')
        elif rng.random()<.35:angular_chip(a,cx,cy,rng.uniform(2,13),rng.uniform(.6,1.4),.8,5)
    return a

def asphalt():
    a=np.zeros((N,N),np.float32)
    fracture(a,(230,270),.65,570,6,5,.24)
    fracture(a,(460,380),2.25,300,3,3,.28)
    fracture(a,(570,590),-.35,270,2,2,.3)
    # Ragged granular crack shoulders, rather than a smooth vector-like stroke.
    grain=field(160);a*=.65+.35*grain
    for cx,cy in disk_points(180,370):
        if a[int(cy),int(cx)]>.08:ellipse(a,cx,cy,rng.uniform(1,4),value=1)
    return a

def plaster():
    a=np.zeros((N,N),np.float32)
    for cx,cy in disk_points(18,280):angular_chip(a,cx,cy,rng.uniform(30,110),rng.uniform(.8,2.1),rng.uniform(.65,1),rng.integers(4,8))
    # Long fine fractures join flaking patches.
    for _ in range(9):
        c=disk_points(1,290)[0]; fracture(a,c,rng.uniform(0,6.28),rng.uniform(50,180),1.4,1,.5)
    return a

def brick():
    a=np.zeros((N,N),np.float32)
    rows=[240,380,520,660,800]
    for y in rows:
        p=[(x,y+rng.normal(0,2.5)) for x in np.linspace(170,850,35)];polyline(a,p,6,taper=False)
    for row in range(4):
        for x in range(200+(row%2)*145,830,290):
            p=[(x+rng.normal(0,2),y) for y in np.linspace(rows[row],rows[row+1],12)];polyline(a,p,4,taper=False)
    for _ in range(12):fracture(a,(rng.uniform(220,800),rng.choice(rows)),rng.uniform(-2.7,-.4),rng.uniform(25,80),1.1,0,.32)
    return a

def stone():
    a=np.zeros((N,N),np.float32)
    for cx,cy in disk_points(190,340):angular_chip(a,cx,cy,rng.uniform(4,30),rng.uniform(.55,1.8),rng.uniform(.45,1),rng.integers(4,7))
    return a

def limestone():
    a=np.zeros((N,N),np.float32)
    centers=disk_points(20,300)
    for cx,cy in centers:
        for _ in range(rng.integers(7,20)):
            x,y=(cx,cy)+rng.normal(0,29,2);blob(a,x,y,rng.uniform(2,13),rng.uniform(.7,1.6),rng.uniform(.5,1),.2)
    for cx,cy in disk_points(130,350):ellipse(a,cx,cy,rng.uniform(1,3),value=rng.uniform(.3,.8))
    return a

def slate():
    a=np.zeros((N,N),np.float32)
    for j in range(20):
        y=230+j*29+rng.normal(0,8);start=(rng.uniform(170,400),y)
        p=path(start,.03,rng.uniform(260,590),25,.035)
        polyline(a,p,rng.uniform(1,3.5),rng.uniform(.65,1))
        if j%3==0:
            c=p[len(p)//2];polyline(a,path(c,.8,rng.uniform(25,75),5,.08),2)
    return a

def wood():
    a=np.zeros((N,N),np.float32)
    for cx in np.linspace(220,800,20):
        start=(cx+rng.normal(0,12),rng.uniform(130,380));p=path(start,math.pi/2,rng.uniform(220,620),28,.028)
        polyline(a,p,rng.uniform(.8,3.2),rng.uniform(.65,1))
        if rng.random()<.6:
            i=int(len(p)*.5);polyline(a,path(p[i],1.4,rng.uniform(50,180),12,.035),1.3)
    # Short knots cause curved grain divergence, not isotropic cracks.
    return a

def endgrain():
    a=np.zeros((N,N),np.float32);cx=480;cy=520
    radial=np.sqrt(((X-cx)*1.04)**2+((Y-cy)*.94)**2)
    theta=np.arctan2(Y-cy,X-cx)
    for radius in (44,78,118,165,217,270,330):
        d=np.abs(radial-radius-3*np.sin(theta*3+.3)-2*np.sin(theta*7))
        ring=smooth((1.6-d)/1.3)*rng.uniform(.25,.65)
        np.maximum(a,ring,out=a)
    for angle in (-2.7,-1.3,-.1,1.0,2.2):
        start=(cx+math.cos(angle)*rng.uniform(20,110),cy+math.sin(angle)*rng.uniform(20,100))
        fracture(a,start,angle,rng.uniform(180,310),rng.uniform(2,4),1,.06)
    return a

def rust():
    a=np.zeros((N,N),np.float32)
    for cx,cy in disk_points(32,315):
        for _ in range(rng.integers(7,28)):
            p=(cx,cy)+rng.normal(0,20,2);blob(a,*p,rng.uniform(1.5,13),rng.uniform(.8,1.3),rng.uniform(.3,1),.38)
    return a

def brushed():
    a=np.zeros((N,N),np.float32)
    for _ in range(130):
        y=rng.uniform(190,835);x=rng.uniform(170,630);length=rng.uniform(50,330)
        p=path((x,y),-.04,length,12,.008);polyline(a,p,rng.uniform(.45,1.3),rng.uniform(.25,1))
    for _ in range(4):
        p=disk_points(1,220)[0];polyline(a,path(p,.25,rng.uniform(140,260),12,.02),1.8,1)
    return a

def hammered():
    a=np.zeros((N,N),np.float32)
    points=[]
    for candidate in disk_points(900,330):
        if all(np.linalg.norm(candidate-p)>49 for p in points):points.append(candidate)
        if len(points)>=82:break
    for cx,cy in points:
        rx=rng.uniform(27,47);ry=rng.uniform(24,41);angle=rng.uniform(0,np.pi)
        xx=X-cx;yy=Y-cy;c=math.cos(angle);s=math.sin(angle)
        radius=((xx*c+yy*s)/rx)**2+((-xx*s+yy*c)/ry)**2
        # Smooth bowl profile is a signed-relief driver, with no baked highlights.
        bowl=smooth(1-radius)*rng.uniform(.55,1)
        np.maximum(a,bowl,out=a)
    return a

def chipped_paint():
    a=np.zeros((N,N),np.float32)
    for cx,cy in disk_points(45,320):
        blob(a,cx,cy,rng.uniform(8,53),rng.uniform(.65,1.6),rng.uniform(.75,1),.95)
    for cx,cy in disk_points(260,360):
        if a[int(cy),int(cx)]<.2:blob(a,cx,cy,rng.uniform(1.2,6),value=rng.uniform(.6,1),irregular=.45)
    return a

def ceramic():
    a=cracks_voronoi(62,width=1.6)
    # Thin hierarchical secondary crazing inside only a few glaze cells.
    secondary=cracks_voronoi(160,width=.7)*smooth((field(10)-.58)*8)*.55
    return np.maximum(a,secondary)

def rubber():
    a=np.zeros((N,N),np.float32)
    for j in range(16):
        x=225+j*39+rng.normal(0,5);start=(x,rng.uniform(170,300))
        p=path(start,1.54,rng.uniform(350,610),30,.08);polyline(a,p,rng.uniform(1.1,3),rng.uniform(.65,1))
        for k in (9,18):
            direction=0 if j%2 else math.pi
            polyline(a,path(p[k],direction,rng.uniform(15,50),6,.12),.9)
    return a

def leather():
    # Wrinkled cellular creases with two preferred directions and non-uniform width.
    a=cracks_voronoi(100,stretch=(1.8,.8),width=2.6)
    a*=.4+.6*field(19)
    for j in range(5):
        start=(rng.uniform(200,350),260+j*110)
        polyline(a,path(start,.15,rng.uniform(300,480),25,.06),rng.uniform(1.5,3),.9)
    return a

def fabric():
    a=np.zeros((N,N),np.float32)
    # Over-under weave alternates exposure; thread breaks leave directional loose fibres.
    for row in range(24):
        for col in range(24):
            cx=245+col*23;cy=245+row*23
            angle=0 if (row+col)%2 else math.pi/2
            ellipse(a,cx,cy,9,3,angle,rng.uniform(.4,.85),edge=1.2)
    for _ in range(58):
        cx,cy=disk_points(1,250)[0]
        polyline(a,path((cx,cy),rng.choice([0,math.pi/2])+rng.normal(0,.08),rng.uniform(20,95),9,.10),rng.uniform(.5,1.2),1)
    return a

def soil():
    a=np.zeros((N,N),np.float32)
    for cx,cy in disk_points(95,320):
        blob(a,cx,cy,rng.uniform(9,44),rng.uniform(.8,1.4),rng.uniform(.45,1),.18)
    # Small grains nest between larger compacted clods.
    for cx,cy in disk_points(350,370):blob(a,cx,cy,rng.uniform(1,5),rng.uniform(.7,1.4),rng.uniform(.2,.75),.25)
    return a

def moss():
    a=np.zeros((N,N),np.float32)
    centers=disk_points(24,260)
    for center in centers:
        for _ in range(rng.integers(35,70)):
            cx,cy=center+rng.normal(0,25,2)
            # Tuft-sized elliptical leaves radiate around compact colonies.
            angle=math.atan2(cy-center[1],cx-center[0]);ellipse(a,cx,cy,rng.uniform(3,8),rng.uniform(1.5,3.5),angle,rng.uniform(.4,1),edge=1.3)
    return a

SPECS=[
('concrete_spall','Concrete spall',concrete,'Brittle concrete loses irregular connected flakes; exposed aggregate interrupts the fracture boundary.','0.15-0.6 m',-.008,'Free rotation'),
('asphalt_fissures','Asphalt fissures',asphalt,'A dominant jagged fissure branches into narrower cracks with granular shoulders.','0.5-2 m',-.006,'Align long fissure with surface stress'),
('plaster_peeling','Plaster peeling',plaster,'Thin plaster detaches in broad irregular flakes joined by hairline fractures.','0.2-0.8 m',-.0015,'Free rotation'),
('brick_mortar','Brick mortar fractures',brick,'Staggered bed and head joints follow masonry bond; small cracks propagate from mortar into brick.','1.2-2 m',-.004,'Keep horizontal joints level; turn off random rotation'),
('stone_chips','Stone granular chips',stone,'Angular mineral fragments leave varied elongated chips rather than round bubbles.','0.1-0.5 m',-.003,'Free rotation'),
('limestone_pits','Limestone pits',limestone,'Dissolution creates clustered small pores and larger irregular connected cavities.','0.15-0.5 m',-.002,'Free rotation'),
('slate_lamina','Slate lamina splits',slate,'Closely spaced subparallel cleavages dominate; occasional cross fractures step between layers.','0.2-0.8 m',-.002,'Align cleavage to visible stone strata'),
('wood_splits','Wood longitudinal splits',wood,'Drying cracks run along fibres with tapered ends, narrow branches and strong directional coherence.','0.15-0.7 m',-.002,'Align vertical stencil grain to timber; disable random rotation'),
('endgrain_checks','Endgrain checks',endgrain,'Rings remain concentric while drying checks propagate radially, cutting across annual growth.','0.1-0.5 m',-.002,'Centre on cut end of timber; modest rotation only'),
('rust_pitting','Rust pitting',rust,'Corrosion pits nucleate in clustered sites, then merge into rough irregular patches.','0.05-0.3 m',-.0006,'Free rotation'),
('metal_scratches','Brushed metal scratches',brushed,'Fine parallel scoring follows machining direction, with sparse deeper cross scratches.','0.03-0.25 m',-.00015,'Align brushing direction; disable random rotation'),
('hammered_dents','Hammered metal dents',hammered,'Overlapping shallow hammer strikes form irregular rounded facets with roughly similar tool size.','0.1-0.4 m',-.001,'Free rotation; low brush strength'),
('chipped_paint','Chipped paint islands',chipped_paint,'Coating failure produces small jagged islands with fine satellite losses along their boundaries.','0.05-0.4 m',-.0003,'Free rotation'),
('ceramic_crazing','Ceramic glaze crazing',ceramic,'Thermal mismatch generates a connected polygonal hairline network, with finer secondary cracks.','0.05-0.3 m',-.00015,'Free rotation; apply sparsely'),
('rubber_cracks','Rubber stress cracks',rubber,'Aging rubber forms repeated directional checking with short transverse links.','0.05-0.3 m',-.0006,'Orient cracks across expected stretch; disable random rotation'),
('leather_creases','Leather creases',leather,'Unequal elongated cellular creases combine with broader folds across the flexible hide.','0.05-0.3 m',-.0005,'Align broad folds with bending direction'),
('fabric_fray','Woven fabric and fray',fabric,'Alternating warp and weft exposure creates an orthogonal weave; broken fibres extend along thread directions.','0.015-0.12 m',.0002,'Align with garment or upholstery weave; disable random rotation'),
('soil_clods','Soil clods',soil,'Compacted soil separates into irregular clods with fine grains in interstices.','0.2-1 m',.004,'Free rotation'),
('moss_colonies','Moss colonies',moss,'Growth advances in clustered tufts with small elongated leaves radiating around local centres.','0.05-0.5 m',.001,'Free rotation; build coverage gradually'),
]

def png(path,data):
    def chunk(kind,payload):return struct.pack('>I',len(payload))+kind+payload+struct.pack('>I',zlib.crc32(kind+payload)&0xffffffff)
    h,w=data.shape
    raw=b''.join(b'\0'+row.tobytes() for row in data)
    payload=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,0,0,0,0))+chunk(b'IDAT',zlib.compress(raw,9))+chunk(b'IEND',b'')
    path.write_bytes(payload)

def main():
    OUT.mkdir(parents=True,exist_ok=True);records=[];hashes=set()
    # Fade the footprint well inside the border. This is an isolated stamp, not a tile.
    radius=np.sqrt(((X-511.5)/470)**2+((Y-511.5)/470)**2)
    footprint=1-smooth((radius-.69)/.27)
    for i,(slug,name,generate,geometry,scale,depth,rotation) in enumerate(SPECS,1):
        global rng
        rng=np.random.default_rng(SEED+i*1009)
        raw=generate();a=np.clip(raw*footprint,0,1)
        a[:32]=0;a[-32:]=0;a[:,:32]=0;a[:,-32:]=0
        a=np.rint(a*255).astype(np.uint8)
        filename=f'{i:02d}_{slug}.png';path=OUT/filename;png(path,a)
        digest=hashlib.sha256(path.read_bytes()).hexdigest();assert digest not in hashes;hashes.add(digest)
        count=int(np.count_nonzero(a));soft=int(np.count_nonzero((a>0)&(a<255)))
        assert a.max()>220 and count>N*N*.005 and count<N*N*.65 and soft>100
        assert not (a[:32].any() or a[-32:].any() or a[:,:32].any() or a[:,-32:].any())
        record={'id':f'{i:02d}','file':filename,'name':name,'geometry':geometry,'footprint_m':scale,'suggested_relief_m':depth,'orientation':rotation,'seed':SEED+i*1009,'resolution':[N,N],'encoding':'8-bit grayscale PNG; opaque scalar coverage; black=protected, white=paint','sha256':digest,'qa':{'active_pixels':count,'coverage_fraction':count/(N*N),'soft_pixels':soft,'maximum':int(a.max()),'black_border_px':32,'unique':True}}
        record.update({'material':slug,'use':geometry,'scale_hint':scale,'directional':i in {2,4,7,8,9,11,15,16,17},'suggested_depth_m':depth,'spacing':10 if i in {2,7,8,11,15,17} else 18})
        records.append(record);print(filename,round(count/N/N,3),flush=True)
    assert len(records)==19
    (ROOT/'manifest.json').write_text(json.dumps({'pack':'Material geometry stencils 01','version':1,'count':19,'authorship':'Original procedural scalar fields; no third-party texture data','notes':'Dimension suggestions are artistic starting points, not measured engineering values. Signed relief: negative=recess, positive=raised. Coverage masks are not measured height maps; use low bump strength. Fixed radial falloff keeps stamps isolated; no seamless tiling claim.','stencils':records},indent=2),encoding='utf-8')
    guide=['MATERIAL GEOMETRY STENCILS - 19 ORIGINAL BRUSH MASKS','',
           'Usage: white reveals paint or relief, black protects the surface. These are',
           'scalar geometric coverage stamps, not photographs, albedo maps or measured scans.',
           'Use in Texture Workshop Material brush / mask. Each PNG is 1024 square,',
           '8-bit grayscale, opaque, with antialiased features and a zero-valued border.',
           'Each footprint fades before the image border for isolated stamping. Not seamless.',
           '',
           'Start around 0.25-0.6 strength and build in several strokes. A soft footprint',
           'gives natural transitions, while narrow cracks need a larger on-screen brush.',
           'View Plane and random angle suit isotropic chips/pits. Directional masks need',
           'an aligned fixed angle or Stencil projection. Do not random-rotate brick bond,',
           'wood grain, woven threads or machining marks unless the object requires it.',
           '',
           'Relief suggestions below are signed artistic starting points for real-world',
           'metre-scale objects: negative means recessed, positive raised. Coverage itself',
           'is non-negative; use a separate relief sign control to choose dents or buildup.',
           'Keep depth small and inspect under oblique lighting. Bump does not change a',
           'silhouette. These masks do not require or add mesh subdivision.',
           '',
           'AUTHORSHIP / USE: Original procedural assets created for this workflow. No',
           'third-party texture data. You may use, modify and redistribute the masks and',
           'their generator in personal or commercial projects without attribution.',
           'No extra permission or paid asset download is required.',
           '',
           'REPRODUCTION: run generate_stencils.py with Blender 5.2 bundled python.exe.',
           'NumPy is the only dependency. A unique fixed seed is recorded per stencil.',
           'The manifest contains geometry analysis, scale/orientation hints and SHA256.',
           'The companion create_contact_sheet.ps1 uses installed .NET System.Drawing.', '']
    for r in records:
        guide.extend([r['id']+' '+r['name']+' | '+r['file'],
                      'Geometry: '+r['geometry'],
                      'Footprint: '+r['footprint_m']+' | Relief starting point: '+str(r['suggested_relief_m'])+' m',
                      'Orientation: '+r['orientation'],
                      'Spacing starting point: '+str(r['spacing'])+'% | Directional: '+str(r['directional']), ''])
    (ROOT/'STENCIL_GUIDE.txt').write_text('\n'.join(guide),encoding='utf-8')
    print('19 STENCILS GENERATED AND VERIFIED')

if __name__=='__main__':main()
