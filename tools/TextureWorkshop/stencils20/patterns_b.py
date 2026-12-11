"""Native-resolution scalar coverage designs for stencil expansion IDs 60-69.

The caller owns seeding, footprint falloff, encoding and installation. These
patterns contain no lighting: every value is paint coverage, not literal height.
"""
import math
import numpy as np


def blank(p):
    return np.zeros((p.N,p.N),np.float32)


def conveyor(p):
    a=blank(p)
    # Abrasion follows belt travel; a few dragged chevrons cross the fine lanes.
    for _ in range(180):
        lane=p.rng.choice((650,880,1120,1370))
        x=lane+p.rng.normal(0,65);y=p.rng.uniform(320,1320)
        length=min(p.rng.uniform(180,850),1740-y)
        points=p.path((x,y),math.pi/2+p.rng.normal(0,.012),length,18,.008)
        p.polyline(a,points,p.rng.uniform(.8,2.7),p.rng.uniform(.35,1),True)
    for y in (650,1020,1370):
        x=p.rng.uniform(780,1180)
        p.polyline(a,[(x-230,y-95),(x,y+45),(x+230,y-70)],5,.85,True)
    return a*(.78+.22*p.field(115))


def stress_whitening(p):
    a=blank(p)
    xs=np.linspace(350,1690,76)
    ys=880+.0005*(xs-1024)**2+22*np.sin(xs/160)
    p.polyline(a,list(zip(xs,ys)),4,.65,True)
    curve=880+.0005*(p.X-1024)**2+22*np.sin(p.X/160)
    haze=np.exp(-((p.Y-curve)/42)**2)*.24*(.35+.65*p.field(34))
    np.maximum(a,haze,out=a)
    for index in range(3,len(xs)-3):
        tangent=math.atan(.001*(xs[index]-1024)+(22/160)*math.cos(xs[index]/160))
        for side in (-1,1):
            heading=tangent+side*math.pi/2+p.rng.normal(0,.13)
            start=(xs[index]+p.rng.normal(0,4),ys[index])
            points=p.path(start,heading,p.rng.uniform(24,140),8,.10)
            p.polyline(a,points,p.rng.uniform(.8,2.1),p.rng.uniform(.55,1),True)
            if index%3==0:
                p.polyline(a,p.path(points[4],heading+.65,p.rng.uniform(20,55),5,.12),.8,.65,True)
    return np.clip(a,0,1)


def burlap_snags(p):
    a=blank(p);pitch=44;origin=500
    # Alternating crowns and interrupted crossing threads make the over/under
    # weave legible even when the stencil is viewed at thumbnail scale.
    for row in range(24):
        for col in range(24):
            x=origin+col*pitch;y=origin+row*pitch
            horizontal=(row+col)%2==0
            angle=0 if horizontal else math.pi/2
            p.ellipse(a,x,y,25,6.5,angle,p.rng.uniform(.65,.95),edge=1.8)
            # Fine parallel strands run through the exposed yarn crown.
            if horizontal:
                for dy in (-3,0,3):p.segment(a,(x-21,y+dy),(x+21,y+dy),.75,value=.95)
            else:
                for dx in (-3,0,3):p.segment(a,(x+dx,y-21),(x+dx,y+21),.75,value=.95)
    for _ in range(45):
        x=p.rng.uniform(530,1490);y=p.rng.uniform(530,1490)
        angle=p.rng.choice((0,math.pi/2,math.pi,3*math.pi/2))+p.rng.normal(0,.12)
        p.polyline(a,p.path((x,y),angle,p.rng.uniform(45,150),14,.12),p.rng.uniform(.7,1.5),1,True)
    # Two short pulled-yarn loops distinguish this from undamaged cloth weave.
    for cx,cy in ((740,860),(1260,1240)):
        t=np.linspace(0,2*math.pi,50)
        points=np.column_stack((cx+60*np.cos(t),cy+23*np.sin(t)))
        p.polyline(a,points,2,1,False)
    return a


def cardboard_flutes(p):
    # The carrier window is ragged paper, not a rectangular texture tile.
    window=blank(p)
    for x,y,r,aspect in ((910,980,310,1.65),(1190,1100,270,1.3),(790,1160,160,1.2)):
        p.blob(window,x,y,r,aspect,1,.38)
    a=blank(p)
    for x in np.arange(380,1700,62):
        phase=p.rng.uniform(-math.pi,math.pi)
        ys=np.linspace(430,1640,60)
        xs=x+5*np.sin(ys/145+phase)
        p.polyline(a,list(zip(xs,ys)),10,.95,False)
        p.polyline(a,list(zip(xs+14,ys)),1.3,.45,False)
    a*=window
    # Small paper fibers bridging the revealed corrugation run off the torn lip.
    for _ in range(85):
        x=p.rng.uniform(400,1630);y=p.rng.uniform(430,1640)
        ix=int(x);iy=int(y)
        if .1<window[iy,ix]<.95:
            p.polyline(a,p.path((x,y),p.rng.uniform(0,6.28),p.rng.uniform(16,60),7,.2),1.1,.9,True)
    return a


def mycelium(p):
    a=blank(p)
    def branch(start,angle,length,width,depth):
        points=p.path(start,angle,length,16,.14)
        p.polyline(a,points,width,p.rng.uniform(.65,1),True)
        if depth:
            for index in (5,10):
                tangent=math.atan2(points[index+1][1]-points[index][1],points[index+1][0]-points[index][0])
                turn=p.rng.choice((-1,1))*p.rng.uniform(.45,.85)
                branch(points[index],tangent+turn,length*p.rng.uniform(.35,.54),max(.65,width*.60),depth-1)
    centers=((760,810),(1230,1170),(840,1370))
    for center in centers:
        for angle in np.linspace(0,2*math.pi,9,endpoint=False):
            branch(center,angle+p.rng.normal(0,.12),p.rng.uniform(200,390),p.rng.uniform(1.5,3),2)
        for _ in range(100):
            x,y=np.array(center)+p.rng.normal(0,35,2)
            p.ellipse(a,x,y,p.rng.uniform(.8,2.5),value=p.rng.uniform(.3,.75),edge=1.2)
    return a


def calcium_drips(p):
    a=blank(p)
    for index,x in enumerate(np.linspace(540,1510,11)):
        top=p.rng.uniform(390,650);bottom=p.rng.uniform(1160,1690)
        ys=np.linspace(top,bottom,38)
        xs=x+11*np.sin(ys/100+index)+p.rng.normal(0,1.6,len(ys))
        for j in range(len(ys)-1):
            t=j/(len(ys)-1);width=10*(1-t)+3
            p.segment(a,(xs[j],ys[j]),(xs[j+1],ys[j+1]),width,width*.97,.8)
        # Crystalline beads are concentrated along the lower run and drip tip.
        for j in (14,22,29,35,37):
            for _ in range(p.rng.integers(2,5)):
                cx=xs[j]+p.rng.normal(0,7);cy=ys[j]+p.rng.normal(0,4)
                p.angular_chip(a,cx,cy,p.rng.uniform(4,13),p.rng.uniform(.7,1.1),p.rng.uniform(.65,1),5)
        p.ellipse(a,xs[-1],ys[-1],13,19,value=.95,edge=2)
    return a*(.75+.25*p.field(150))


def glass_bubbles(p):
    a=blank(p)
    for _ in range(65):
        theta=p.rng.uniform(0,2*math.pi);rad=math.sqrt(p.rng.random())*650
        cx=1024+rad*math.cos(theta);cy=1024+rad*math.sin(theta)
        radius=p.rng.uniform(4,24)
        ry=radius*p.rng.uniform(.9,1.25)
        p.ellipse(a,cx,cy,radius,ry,value=p.rng.uniform(.7,1),edge=1.4)
        # The unlit annulus is a coverage choice, not a baked highlight crescent.
        p.ellipse(a,cx,cy,max(1,radius-2.4),max(1,ry-2.4),value=.86,edge=1.2,mode='cut')
    for _ in range(12):
        x=p.rng.uniform(600,1430);y=p.rng.uniform(450,1480)
        p.polyline(a,p.path((x,y),p.rng.uniform(-.8,.4),p.rng.uniform(40,160),9,.015),.7,.45,True)
    return a


def crt_dropout(p):
    a=blank(p)
    # Even scanline pitch is mechanically regular. Fragment lengths and failed
    # phosphor areas vary without turning the whole mask into random noise.
    for row,y in enumerate(np.arange(390,1660,18)):
        left=420+p.rng.uniform(-20,20);right=1630+p.rng.uniform(-20,20)
        if row%11 in (0,1):
            for x0,x1 in ((left,730),(830,1120),(1230,right)):
                p.segment(a,(x0,y),(x1,y),2.4,value=p.rng.uniform(.55,1))
        else:p.segment(a,(left,y),(right,y),2.4,value=p.rng.uniform(.75,1))
    dead=blank(p)
    for x,y,r,aspect in ((740,710,75,2.3),(1260,1080,95,1.45),(960,1370,45,3.2)):
        p.blob(dead,x,y,r,aspect,1,.28)
    a*=1-dead
    # Isolated failed phosphor dots keep the continuous rows from looking drawn.
    for _ in range(230):
        x=p.rng.uniform(430,1620);y=p.rng.uniform(400,1650)
        p.ellipse(a,x,y,p.rng.uniform(1.5,3.8),value=1,edge=.8,mode='cut')
    return a


def neon_bend(p):
    a=blank(p)
    points=[(650,y) for y in np.linspace(420,1150,32)]
    angles=np.linspace(math.pi,0,90)
    points.extend((1024+374*math.cos(t),1150+374*math.sin(t)) for t in angles)
    points.extend((1398,y) for y in np.linspace(1150,420,32))
    p.polyline(a,points,26,1,False)
    # Localized dead phosphor, sparing the path continuity and broad tube core.
    for x,y in ((650,680),(1398,990),(1024,1524)):
        p.ellipse(a,x,y,9,4,angle=.3,value=.6,edge=1.5,mode='cut')
    return a


def seven_segment(p):
    a=blank(p)
    # Hexagonal bar caps, consistent gaps, no text rasterization or font dependency.
    def polygon(points):
        inside=np.zeros((p.N,p.N),bool)
        distance=np.full((p.N,p.N),np.inf,np.float32)
        for v,w in zip(points,points[1:]+points[:1]):
            dx=w[0]-v[0];dy=w[1]-v[1]
            inside^=((v[1]>p.Y)!=(w[1]>p.Y))&(p.X<dx*(p.Y-v[1])/(dy if abs(dy)>1e-8 else 1e-8)+v[0])
            t=np.clip(((p.X-v[0])*dx+(p.Y-v[1])*dy)/(dx*dx+dy*dy),0,1)
            d=np.sqrt((p.X-v[0]-t*dx)**2+(p.Y-v[1]-t*dy)**2)
            np.minimum(distance,d,out=distance)
        np.maximum(a,p.smooth(.5+np.where(inside,distance,-distance)/2),out=a)
    for y in (470,1024,1578):
        polygon([(745,y),(815,y-48),(1233,y-48),(1303,y),(1233,y+48),(815,y+48)])
    for x in (696,1352):
        for y0,y1 in ((540,954),(1094,1508)):
            polygon([(x,y0-35),(x+47,y0+26),(x+47,y1-26),(x,y1+35),(x-47,y1-26),(x-47,y0+26)])
    # Sparse pinholes describe dead phosphor without damaging readable bar geometry.
    for _ in range(95):
        x=p.rng.uniform(660,1390);y=p.rng.uniform(420,1630)
        if a[int(y),int(x)]>.8:
            p.ellipse(a,x,y,p.rng.uniform(1,3),value=p.rng.uniform(.2,.55),edge=1,mode='cut')
    return a


FUNCTIONS={60:conveyor,61:stress_whitening,62:burlap_snags,63:cardboard_flutes,
           64:mycelium,65:calcium_drips,66:glass_bubbles,67:crt_dropout,
           68:neon_bend,69:seven_segment}
