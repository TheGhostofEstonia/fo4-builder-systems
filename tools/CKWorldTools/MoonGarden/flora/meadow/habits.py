import math
from mathutils import Vector
from specimens import Plant,Z,radial,basis,ring,TAU

# Classic and looser variants distribute individual roots differently; preserve meter scale.
SPECIES=[
 ('BellisPerennis',.12,.43,4),('LeucanthemumVulgare',.54,.66,3),('PapaverRhoeas',.58,.69,3),
 ('CentaureaCyanus',.55,.65,3),('TrifoliumPratense',.30,.53,4),('RanunculusAcris',.53,.61,3),
 ('AchilleaMillefolium',.56,.67,3),('LotusCorniculatus',.19,.53,4),('CentaureaNigra',.54,.65,3),
 ('PrimulaVeris',.23,.47,3)]

def build(index,variant):
    name,height,diam,count=SPECIES[index]
    plant=Plant(369413+index*73+variant*13)
    r=plant.r;first_angle=r.random()*TAU
    for k in range(count-variant):
        a=first_angle+k*2.39996+r.uniform(-.28,.28)
        distance=diam*(.075 if k==0 else r.uniform(.23,.36))
        origin=radial(a)*distance
        h=height*(1.0 if k==0 else r.uniform(.65,1.02))
        def stem(base,tip,rad=.0023,col='stem'):
            tangent=radial(r.uniform(0,TAU))*(tip-base).length*.065
            pts=[base,base.lerp(tip,.36)+tangent,base.lerp(tip,.73)+tangent*.68,tip]
            plant.tube(pts,[rad,rad*.94,rad*.78,rad*.52],col,5)
            return pts
        def point(path,t):
            i=min(2,int(t*3));return path[i].lerp(path[i+1],t*3-i)
        def head(p):plant.blooms.append(tuple(p))
        def n():
            return (radial(r.uniform(0,TAU))*r.uniform(.12,.55)+Z).normalized()
        def crown(primrose=False):
            for j in range(7 if primrose else 8):
                aa=a+j*2.39996
                plant.leaf(origin+Z*.003,aa,r.uniform(.066,.115) if primrose else r.uniform(.032,.068),
                           r.uniform(.014,.023) if primrose else r.uniform(.007,.012),'primula' if primrose else 'rosette',r.uniform(.05,.49))

        if index==0:
            crown()
            for j in range(3 if k==0 else 2):
                top=origin+radial(a+j*2.39)*r.uniform(.014,.041)+Z*h*r.uniform(.67,1.)
                stem(origin,top,.00135)
                rad=r.uniform(.010,.015)
                plant.disc(top,n(),rad,'ray',True);head(top)
        elif index==9:
            crown(True)
            top=origin+Z*h+radial(a)*.024
            stem(origin,top,.0026)
            direction=a+r.uniform(-.7,.7)
            for j in range(6):
                angle=direction+(j-2.5)*.51
                when=top+radial(angle)*r.uniform(.025,.051)-Z*r.uniform(.008,.028)
                mid=top.lerp(when,.57)+Z*.009
                plant.tube([top,mid,when],[.00135,.0011,.001],'stem',4)
                axis=(radial(angle)*.55-Z*.83).normalized()
                plant.trumpet(when,axis,.0058,.012,'buds',None)
                plant.trumpet(when+axis*.009,axis,.0095,.011,'cream','throat',rounded=True)
                ex,ey=basis(axis)
                for t in range(5):
                    d=ring(t*TAU/5,ex,ey)
                    plant.bulb(when+axis*.018+d*.003,axis,.00072,.00055,'throat',1,4)
                head(when+axis*.016)
        elif index in (1,2,3,7+1):
            top=origin+Z*h+radial(a)*r.uniform(.036,.086)
            path=stem(origin,top,.0031,'sage' if index==3 else 'stem')
            for j in range(7):
                t=.07+j*.105;aa=a+j*2.39996;base=point(path,t)
                if index==2:plant.feather(base,aa,.072*(1-.63*t),True)
                elif index==3:plant.leaf(base,aa,.102*(1-.55*t),.0056*(1-.4*t),'sage',.46+t*.45)
                elif index==1:
                    plant.blade(base,radial(aa)+Z*(.25+t),radial(aa+1.57),.086*(1-.59*t),.011*(1-.52*t),
                                [.16,.78,.49,1,.62,.9,.51,.69,.08],'rosette',arch=.09,scallop=.10)
                else:plant.leaf(base,aa,.096*(1-.55*t),.016*(1-.41*t),'sage',.39+t*.4)
            heads=[top]
            for j in range(2 if index in (2,3,8) else 1):
                branch=point(path,.43+.17*j);aa=a+1.9+j*2.7
                tip=branch+radial(aa)*r.uniform(.066,.12)+Z*h*r.uniform(.17,.28)
                stem(branch,tip,.0017)
                if index==2 and j==0:
                    bud=tip+radial(aa)*.012-Z*.017
                    plant.tube([tip,tip+radial(aa)*.009+Z*.002,bud],[.0018,.00145,.0011],'stem',4)
                    ax=(radial(aa)-Z*.6).normalized()
                    plant.bulb(bud,ax,.006,.010,'buds',4,8)
                    ex,ey=basis(ax)
                    for m in range(14):
                        d=ring(m*2.39996,ex,ey);base=bud+d*.005+ax*((m/14-.5)*.013)
                        plant.tube([base,base+d*.002],[.00026,.00006],'hairs',3)
                elif j==1 and k%2==1:
                    plant.bulb(tip,Z,.007,.012,'scales' if index==8 else 'buds',4,8)
                else:heads.append(tip)
            for p in heads:
                if index==1:plant.disc(p,n(),r.uniform(.022,.031),'white')
                elif index==2:plant.poppy(p,n(),r.uniform(.029,.044))
                else:plant.centaurea(p,n(),.020 if index==3 else .018,index==3)
                head(p)
        elif index==4:
            for j in range(2 if k==0 else 1):
                aa=a+2.6*j;tip=origin+radial(aa)*r.uniform(.039,.081)+Z*h*(1-.22*j)
                path=stem(origin,tip,.002)
                for q in range(4):
                    plant.compound(point(path,.13+q*.219),aa+q*2.39996,.025*(1-.06*q))
                plant.compound(point(path,.91),aa-1.6,.012)
                plant.clover(tip,n(),.0129);head(tip)
        elif index==5:
            tip=origin+radial(a)*.039+Z*h;path=stem(origin,tip,.0028)
            for j in range(4):
                plant.palmate(point(path,.08+j*.17),a+j*2.39996,.061*(1-j*.16))
            for j in range(4):
                angle=a+j*2.39
                p=point(path,.38+.13*j)
                end=tip if j==3 else p+radial(angle)*r.uniform(.062,.103)+Z*h*r.uniform(.17,.29)
                if j!=3:stem(p,end,.0016)
                plant.butter(end,n(),.0118);head(end)
                if j%2==0:
                    b=p.lerp(end,.70);c=b+radial(angle+.7)*.026+Z*.015
                    stem(b,c,.0009);plant.bulb(c,Z,.004,.0047,'buds',3,6)
        elif index==6:
            tip=origin+radial(a)*.041+Z*h;path=stem(origin,tip,.0029)
            for j in range(5):plant.feather(point(path,.12+.136*j),a+j*2.39996,.071*(1-.10*j))
            for j in range(3):
                direction=a+2.39996*j
                end=tip+radial(direction)*r.uniform(.017,.036)-Z*(.007*(j%2))
                base=point(path,.82);stem(base,end,.00165)
                plant.yarrow(end,n(),r.uniform(.020,.032));head(end)
        else:
            for j in range(2):
                aa=a+2.399*j
                tip=origin+radial(aa)*r.uniform(.060,.105)+Z*h*(1-.21*j);path=stem(origin,tip,.0016)
                for q in range(4):plant.compound(point(path,.11+.20*q),aa+q*2.39,.015,True)
                for q in range(4):
                    d=radial(aa+q*TAU/4)
                    start=tip+d*.009+Z*.003
                    plant.tube([tip,start],[.0008,.0006],sides=3)
                    plant.peas(start,(d+Z*.58).normalized(),.0135)
                if k==1:
                    for q in range(3):
                        d=radial(aa+q*.72)
                        plant.tube([tip,tip+d*.010+Z*.002,tip+d*.026+Z*.004],[.001,.0012,.0002],'brown',4)
                head(tip)
    return plant
