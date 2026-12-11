"""Material-specific scalar coverage geometry; no lighting or PBR color."""
import math
import numpy as np
from scipy import ndimage as ndi

def rebar(p):
    a=np.zeros((p.N,p.N),np.float32)
    for x in (570,1024,1480):
        p.segment(a,(x,280),(x+12,1780),24,value=.78,edge=3)
        for y in range(330,1760,65):p.segment(a,(x-30,y-16),(x+32,y+17),5,value=1,edge=2)
    for y in (570,1060,1510):
        p.segment(a,(290,y),(1760,y-10),23,value=.80,edge=3)
        for x in range(330,1760,65):p.segment(a,(x-17,y-30),(x+16,y+31),5,value=1,edge=2)
    for _ in range(190):
        x,y=p.rng.uniform(320,1730,2)
        if a[int(y),int(x)]>.3:p.ellipse(a,x,y,p.rng.uniform(2,8),value=.65,mode='cut')
    return a

def spangles(p):
    a=np.zeros((p.N,p.N),np.float32); distance=np.full_like(a,np.inf); ids=np.zeros(a.shape,np.int16)
    centers=p.rng.uniform(100,1948,(110,2))
    for i,(x,y) in enumerate(centers):
        d=(p.X-x)**2+(p.Y-y)**2; closer=d<distance
        distance[closer]=d[closer];ids[closer]=i
    values=p.rng.uniform(.25,1,len(centers));values[p.rng.random(len(centers))<.45]=0
    angles=p.rng.uniform(0,math.pi,len(centers))
    direction=(p.X-centers[ids,0])*np.cos(angles[ids])+(p.Y-centers[ids,1])*np.sin(angles[ids])
    a=(values[ids]*(.78+.22*np.cos(direction*.035)**2)).astype(np.float32)
    return ndi.gaussian_filter(a,.9)

def verdigris(p):
    a=np.zeros((p.N,p.N),np.float32)
    for phase,origin in ((0,700),(1.7,1320)):
        for y in np.linspace(300,1750,90):
            x=origin+75*math.sin(y*.005+phase)
            for _ in range(3):
                cx=x+p.rng.normal(0,50);cy=y+p.rng.normal(0,17)
                p.blob(a,cx,cy,p.rng.uniform(7,37),p.rng.uniform(.7,1.5),p.rng.uniform(.50,1),.65)
    a*=.65+.35*p.field(110)
    return a

def polish(p):
    a=np.zeros((p.N,p.N),np.float32)
    for cx,cy,r,start,end in ((1024,1050,470,-2.8,-.1),(930,1010,290,.2,2.8),(1100,1050,610,.3,1.8)):
        angles=np.linspace(start,end,90)
        points=[(cx+r*math.cos(t),cy+r*.78*math.sin(t)) for t in angles]
        p.polyline(a,points,35,.92,True)
        for offset in (-25,-10,12,27):
            points=[(cx+(r+offset)*math.cos(t),cy+(r+offset)*.78*math.sin(t)) for t in angles]
            p.polyline(a,points,1.7,.95,True)
    return a*(.87+.13*p.field(65))

def blisters(p):
    a=np.zeros((p.N,p.N),np.float32)
    for _ in range(40):
        angle=p.rng.uniform(0,2*math.pi);radius=math.sqrt(p.rng.random())*650
        cx=1024+radius*math.cos(angle);cy=1024+radius*math.sin(angle)
        r=p.rng.uniform(19,95);aspect=p.rng.uniform(.65,1.4)
        p.ellipse(a,cx,cy,r,r*aspect,value=p.rng.uniform(.7,1),edge=3)
        p.ellipse(a,cx,cy,r*.72,r*aspect*.72,value=.78,edge=4,mode='cut')
        if p.rng.random()<.5:p.angular_chip(a,cx+r*.75,cy,r*.6,value=.9,vertices=6)
    return a

def fillet(p):
    a=np.zeros((p.N,p.N),np.float32)
    horizontal=[(x,970+8*math.sin(x*.012)) for x in np.linspace(330,1740,100)]
    vertical=[(1024+7*math.sin(y*.015),y) for y in np.linspace(970,1740,60)]
    for points in (horizontal,vertical):
        p.polyline(a,points,39,.85,True)
        for cx,cy in points[::3]:p.ellipse(a,cx+p.rng.normal(0,8),cy,52,30,value=p.rng.uniform(.82,1),edge=4)
    for _ in range(24):
        x=p.rng.uniform(400,1680);y=970+p.rng.choice((-1,1))*p.rng.uniform(55,125)
        p.ellipse(a,x,y,p.rng.uniform(4,13),value=p.rng.uniform(.5,1),edge=2)
    return a

def delamination(p):
    a=np.zeros((p.N,p.N),np.float32)
    for cx,cy,r in ((800,590,125),(1220,840,160),(900,1120,155),(1190,1450,120)):
        p.angular_chip(a,cx,cy,r,aspect=2.1,value=.96,vertices=10)
        for _ in range(32):
            start=(cx+p.rng.uniform(-r*1.7,r*1.7),cy+p.rng.uniform(-r,r))
            p.polyline(a,p.path(start,p.rng.choice((0,math.pi)),p.rng.uniform(30,190),12,.025),p.rng.uniform(1,2.8),.8)
    return a*(.86+.14*p.field(80))

def parquet(p):
    a=np.zeros((p.N,p.N),np.float32);unit=115.;c=math.sqrt(.5)
    def transform(x,y):return (1024+(x-y)*c,1024+(x+y)*c)
    def rectangle(x,y,w,h):
        points=[transform(x,y),transform(x+w,y),transform(x+w,y+h),transform(x,y+h),transform(x,y)]
        p.polyline(a,points,4,1,False)
    # Two perpendicular strips per lattice cell, with no overlaps or missing blocks.
    for i in range(-6,7):
        for j in range(-10,11):
            x=(3*i+j)*unit;y=(-3*i+j)*unit
            rectangle(x,y,3*unit,unit);rectangle(x,y+unit,unit,3*unit)
    return a

def tar_edge(p):
    shape=np.zeros((p.N,p.N),np.float32)
    p.blob(shape,1024,1024,590,1.08,1,.75)
    inside=shape>.5
    distance=ndi.distance_transform_edt(inside)-ndi.distance_transform_edt(~inside)
    a=p.smooth((24-np.abs(distance))/14).astype(np.float32)
    a*=.65+.35*p.field(130)
    for _ in range(650):
        x,y=p.rng.uniform(250,1798,2)
        if abs(distance[int(y),int(x)])<65:p.angular_chip(a,x,y,p.rng.uniform(2,10),value=p.rng.uniform(.5,1),vertices=5)
    return a

def fiber_fray(p):
    a=np.zeros((p.N,p.N),np.float32)
    points=[(x,1000+45*math.sin(x*.008)+p.rng.normal(0,9)) for x in np.linspace(340,1708,95)]
    p.polyline(a,points,8,.8,False)
    for x,y in points:
        for _ in range(4):
            heading=math.pi/2+p.rng.normal(0,.22)
            p.polyline(a,p.path((x,y),heading,p.rng.uniform(45,350),16,.045),p.rng.uniform(1,3),p.rng.uniform(.4,1),True)
    return a

FUNCTIONS={50:rebar,51:spangles,52:verdigris,53:polish,54:blisters,55:fillet,56:delamination,57:parquet,58:tar_edge,59:fiber_fray}
