"""Paint the silver, seeded glass, gas mantle and the inlaid borders of the promenade."""
from pathlib import Path
import math
import os
import importlib.util
import subprocess
import numpy as np
from PIL import Image,ImageDraw
from scipy import ndimage

here=Path(__file__).resolve().parent
garden=here.parent
game=garden.parents[2]
src=here/'ironwork-paint';src.mkdir(exist_ok=True)
tex=garden/'stage/Data/Textures/MoonGarden/Ironwork';tex.mkdir(parents=True,exist_ok=True)
mat=garden/'stage/Data/Materials/MoonGarden/Ironwork';mat.mkdir(parents=True,exist_ok=True)
path=Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons/texture_workshop/fo4_material.py'
spec=importlib.util.spec_from_file_location('fo4_material',path)
bgsm=importlib.util.module_from_spec(spec);spec.loader.exec_module(bgsm)
converter=game/'Tools/TextureWorkshop/materials49/tools/texconv.exe'
rng=np.random.default_rng(1902)
def noise(shape,d):
    v=ndimage.gaussian_filter(rng.normal(size=shape).astype('f'),d,mode='wrap')
    return (v-v.mean())/(v.std()+1.e-7)
def layer(name,value,fmt):
    path=src/(name+'.png')
    Image.fromarray(np.uint8(np.clip(value,0,255))).save(path)
    subprocess.run([str(converter),'-nologo','-y','-f',fmt,'-o',str(tex),str(path)],check=True,stdout=subprocess.DEVNULL)
    return 'MoonGarden/Ironwork/'+name+'.dds'
def pack(name,color,height,specular,smooth,alpha=None,env=False,glow=None):
    if alpha is not None:color=np.dstack((color,alpha))
    dx=np.roll(height,1,1)-np.roll(height,-1,1)
    dy=np.roll(height,-1,0)-np.roll(height,1,0)
    n=np.stack((dx,dy,np.ones_like(dy)),-1);n/=np.linalg.norm(n,axis=-1,keepdims=True)
    maps={'diffuse':layer(name+'_d',color,'BC7_UNORM_SRGB'),'normal':layer(name+'_n',(n+1)*127.5,'BC5_UNORM'),
          'smoothspec':layer(name+'_s',np.stack(np.broadcast_arrays(specular,smooth,height*0),-1),'BC5_UNORM')}
    if env:maps['environment']='MoonGarden/MoonReflection.dds'
    if glow is not None:maps['glow']=layer(name+'_g',glow,'BC7_UNORM_SRGB')
    raw=bgsm.encode(maps,alpha_mode='BLEND' if alpha is not None else 'OPAQUE',two_sided=alpha is not None,
        specular=.73 if env else .85,smoothness=.88 if env else .8,emittance=1.65 if glow is not None else 0)
    (mat/(name+'.bgsm')).write_bytes(raw)
def metal_glass():
    import struct
    size=(512,512)
    v=noise(size,1);a=noise(size,6);b=noise(size,30)
    brush=noise(size,(.65,14));r=rng.random(size)
    # Sulphide tarnish gathers in discrete pockets; directional lines cross polished faces.
    pat=np.clip((a*.45+b*.88-.7)*.75,0,1)
    lum=5*v+3*brush+4*b-44*pat
    color=np.array((143,168,190))[None,None,:]+lum[...,None]+pat[...,None]*np.array((9,0,-12))
    pack('ChasedSilver',color,.038*v+.065*brush+.08*a,176-39*pat+4*v,195-50*pat+8*brush,env=True)
    y,x=np.indices(size)
    sheet=np.random.default_rng(4137)
    def finish(name,mode='OPAQUE',two_sided=False,env=0.,emission=0.):
        names={'diffuse':name+'_d','normal':name+'_n','smoothspec':name+'_s'}
        if emission:names['glow']=name+'_g'
        refs={k:'MoonGarden/Ironwork/'+v+'.dds' for k,v in names.items()}
        if env:refs['environment']='MoonGarden/MoonReflection.dds'
        data=bytearray(bgsm.encode(refs,alpha_mode=mode,two_sided=two_sided,emittance=emission,
                                  specular=.53 if mode=='BLEND' else .79,smoothness=.78))
        # BGSM v2 common header, just before z-test. Blended glass depth-tests
        # against the frame, while leaving its inner chimney and mantle visible.
        zwrite=struct.calcsize('<4sII5fBIIB?')
        assert data[:4]==b'BGSM' and data[zwrite:zwrite+2]==b'\1\1'
        if mode=='BLEND':data[zwrite]=0
        envscale=zwrite+struct.calcsize('<8???f?')
        if env:
            assert abs(struct.unpack_from('<f',data,envscale)[0]-1)<.0001
            struct.pack_into('<f',data,envscale,env)
        (mat/(name+'.bgsm')).write_bytes(data)
    # Hammer marks have broad shallow depressions with a narrower polished lip.
    relief=.044*v+.052*a+.046*brush
    for _ in range(265):
        cx,cy=sheet.uniform(0,512,2);rx=sheet.uniform(6,23);ry=rx*sheet.uniform(.52,1.05)
        dx=(x-cx+256)%512-256;dy=(y-cy+256)%512-256
        rs=(dx/rx)**2+(dy/ry)**2
        relief+=-.67*np.exp(-2.2*rs)+.13*np.exp(-((rs-.73)/.18)**2)
    iron=np.array((41,51,60))+(v*2.7+brush*1.6+b*4+relief*7)[...,None]
    pack('HammeredRoof',iron,relief,86+7*v,109+13*a)
    finish('HammeredRoof',two_sided=True)
    cord=np.sin(2*math.pi*(x/66+.032*np.sin(y/83)+.025*b))
    drawn=np.exp(-((cord-.70)/.16)**2)
    bubbles=np.zeros(size);rim=np.zeros(size)
    for _ in range(45):
        cx,cy=sheet.uniform(0,512,2);rx=sheet.uniform(.9,3.8);ry=rx*sheet.uniform(1.35,2.1)
        dx=(x-cx+256)%512-256;dy=(y-cy+256)%512-256
        rs=(dx/rx)**2+(dy/ry)**2
        bubbles+=np.exp(-1.6*rs)
        rim+=np.exp(-((rs-.85)/.38)**2)
    glass=np.array((66,101,109))+(2.6*a+8*cord+18*drawn+27*rim)[...,None]
    pack('SeedGlass',glass,.06*a+.18*cord+.22*drawn-.64*bubbles+.28*rim,
         156+6*a,204+10*brush,alpha=55+5*a+11*drawn+47*rim)
    finish('SeedGlass','BLEND',True,.32)
    chimney=np.array((106,135,133))+(6*drawn+8*rim)[...,None]
    pack('ChimneyGlass',chimney,.03*a+.05*cord+.1*rim,122+4*v,202+3*brush,alpha=16+9*drawn+9*rim)
    finish('ChimneyGlass','BLEND',True,.16)
    color=np.array((160,191,172))[None,None,:]+(9*cord+6*a+4*v)[...,None]
    pack('Opal',color,.11*cord+.08*a,130+8*a,159+5*v,alpha=157+8*a,env=False)
    finish('Opal','BLEND',True,.19)
    # Ceramic mantle mesh with interlaced ribs and a cooler, carbonised neck.
    u=(x+.5)/512;h=1-(y+.5)/512
    ax=.5+.5*np.cos(math.tau*(u*16+h*9))
    bx=.5+.5*np.cos(math.tau*(u*16-h*9))
    weave=np.maximum(ax**3,bx**3)
    flame=np.exp(-((h-.42)/.30)**2)
    collar=np.clip(np.minimum(h/.10,(1-h)/.19),0,1)
    lum=collar*(.10+.90*flame)*(.23+.77*weave)*(.9+.10*np.cos(math.tau*8*u))
    surface=np.stack((57+105*lum,27+68*lum,13+25*lum),-1)
    glow=np.stack((34+187*lum,12+137*lum**1.36,3+64*lum**1.9),-1)
    pack('Mantle',surface,.28*weave+.035*v,23+2*v,36+3*brush,glow=glow)
    finish('Mantle',emission=.70)
def bezier(points,n=65):
    a,b,c,d=np.asarray(points)
    t=np.linspace(0,1,n)[:,None]
    return (1-t)**3*a+3*(1-t)**2*t*b+3*(1-t)*t*t*c+t**3*d
def border():
    w,h=512,2048
    masks={k:Image.new('L',(w,h)) for k in ('basalt','wire','pearl','leaf')}
    pens={k:ImageDraw.Draw(im) for k,im in masks.items()}
    def line(key,p,width):
        pens[key].line([(round(x*w),round(y*h)) for x,y in p],fill=255,width=width,joint='curve')
    def inlay(p,width=15):
        line('basalt',p,width+max(8,int(width*1.1)));line('wire',p,width);line('pearl',p,max(2,width//4))
    for u in (.075,.925):
        inlay([(u,0),(u,1)],6)
    for k in range(2):
        def points(p,side):
            return [(x if side>0 else 1-x,(k+y)*.5) for x,y in p]
        for side in (-1,1):
            # Two stems open, cross and rejoin at each mason's joint.
            stations=[[(.5,0),(.49,.10),(.10,.18),(.20,.33)],
                      [(.20,.33),(.33,.51),(.77,.42),(.76,.57)],
                      [(.76,.57),(.75,.73),(.30,.78),(.5,1)]]
            trunk=np.concatenate([bezier(points(s,side)) for s in stations])
            inlay(trunk,13)
            for leaf in [[(.205,.337),(.085,.225),(.225,.175),(.385,.182)],
                         [(.747,.563),(.91,.466),(.84,.402),(.668,.405)],
                         [(.47,.85),(.31,.82),(.20,.866),(.235,.93)]]:
                a,b,c,d=leaf
                mid=((b[0]+c[0])/2+.115,(b[1]+c[1])/2-.028)
                edge=np.concatenate((bezier(points([a,b,c,d],side)),
                                     bezier(points([d,mid,mid,a],side))))
                pens['leaf'].polygon([(round(x*w),round(y*h)) for x,y in edge],fill=255)
                inlay(edge,5)
                vein=bezier(points([a,(b[0]+.07,b[1]),(c[0]+.03,c[1]),d],side))
                line('wire',vein,3)
            for l in [[(.38,.47),(.47,.37),(.61,.32),(.62,.397)],
                      [(.62,.397),(.65,.46),(.52,.451),(.55,.414)]]:
                inlay(bezier(points(l,side)),6)
            # A three-petal iris occupies the widest opening in each arabesque.
            # The leaf tips share a stem, with a second finer wire as the midrib.
            for petal in [
                [[(.50,.37),(.45,.31),(.375,.245),(.272,.223)],
                 [(.272,.223),(.284,.278),(.407,.291),(.50,.37)]],
                [[(.50,.37),(.477,.302),(.460,.207),(.473,.146)],
                 [(.473,.146),(.516,.198),(.53,.300),(.50,.37)]]]:
                edge=np.concatenate([bezier(points(c,side)) for c in petal])
                pens['leaf'].polygon([(round(x*w),round(y*h)) for x,y in edge],fill=255)
                inlay(edge,5)
                stem=bezier(points([petal[0][0],petal[1][2],petal[0][2],petal[0][3]],side))
                line('pearl',stem,3)
            sweep=bezier(points([(.50,.51),(.46,.61),(.225,.66),(.225,.731)],side))
            inlay(sweep,8)
            curl=bezier(points([(.225,.731),(.225,.785),(.335,.782),(.343,.743)],side))
            inlay(curl,5)
        for u in (.075,.925):
            for v in (.125,.375,.625,.875):
                cx,cy=u*w,(k+v)*.5*h
                pens['basalt'].ellipse((cx-8,cy-8,cx+8,cy+8),fill=255)
                pens['wire'].ellipse((cx-6,cy-6,cx+6,cy+6),fill=255)
                pens['pearl'].ellipse((cx-4,cy-5,cx,cy-1),fill=255)
    k={id:np.asarray(im,dtype='f')/255 for id,im in masks.items()}
    y,x=np.indices((h,w))
    speck=noise((h,w),.52);cloud=noise((h,w),12); brush=noise((h,w),(.8,8))
    # Pale limestone margin and milled charcoal channels with shell and silver inlay.
    cement=np.array([139,139,133])[None,None,:]+(4*cloud+8*speck)[...,None]
    patina=np.clip(.5+cloud*.25,0,1)
    iridescence=np.sin(y*.021+.8*np.sin(x*.035))
    colors={'leaf':np.stack((54+17*iridescence,88+15*iridescence,82+18*iridescence),-1),
        'basalt':np.array([34,39,43])+(4*cloud+4*speck)[...,None],
        'wire':np.array([168,161,139])+(8*brush+11*cloud)[...,None],
        'pearl':np.array([191,196,186])+(7*speck+7*iridescence)[...,None]}
    c=cement
    for name in ('leaf','basalt','wire','pearl'):c=c*(1-k[name][...,None])+colors[name]*k[name][...,None]
    groove=ndimage.gaussian_filter(k['basalt'],.95)
    ridge=ndimage.gaussian_filter(k['wire'],.8)
    relief=.11*speck-.94*groove+.83*ridge+.26*ndimage.gaussian_filter(k['pearl'],.8)
    pack('PromenadeInlay',c,relief,28+131*k['wire']+37*k['leaf'],73+109*k['wire']+67*k['leaf']+5*brush)
if __name__=='__main__':metal_glass();border()

