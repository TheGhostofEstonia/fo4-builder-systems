"""Compile the same authored panorama for the sky geometry and native water environment map."""
import math
import struct
import subprocess
import tempfile
import json
import io
from pathlib import Path
import numpy as np
from PIL import Image
import stars

here = Path(__file__).resolve().parent
garden = here.parent
game = garden.parents[2]
textures = garden / 'stage/Data/Textures/MoonGarden'
textures.mkdir(parents=True, exist_ok=True)
texconv = game / 'Tools/TextureWorkshop/materials49/tools/texconv.exe'
original = np.asarray(Image.open(here/'MoonGarden-Starfield.png').convert('RGB'))
height, width = original.shape[:2]

def sample(art,longitude, latitude):
    # The source moon is at 49% image height. Lift the celestial equator so
    # the moon clears the shrine roofline when seen from the southern entry.
    u = (longitude/(2*np.pi)+0.5)%1
    v = np.clip(0.5-(latitude-np.deg2rad(12.0))/np.pi, 0, 1)
    # Preserve the surrounding constellations while giving the moon a quieter
    # apparent size. The same spherical sampling is used for the water.
    dx,dy=(u-.5)*2,v-.490
    r=np.hypot(dx,dy)
    magnify=1+.64*np.exp(-(r/.066)**2)
    u=.5+dx*magnify/2
    v=np.clip(.490+dy*magnify,0,1)
    px, py = u*width-.5, v*(height-1)
    x, y = np.floor(px).astype(int), np.floor(py).astype(int)
    a, b = (px-x)[...,None], (py-y)[...,None]
    y2 = np.minimum(y+1,height-1)
    color = (1-b)*((1-a)*art[y,x%width]+a*art[y,(x+1)%width])+b*((1-a)*art[y2,x%width]+a*art[y2,(x+1)%width])
    # Feather both sides of the wrap in a small band on the opposite side to the moon.
    blend = np.clip(1-np.minimum(u,1-u)/.012,0,1)[...,None]*.5
    mirror = art[y,(-x-1)%width]
    # Keep the low indigos deep under the game's interior eye adaptation.
    # The shoulder preserves the lunar maria and the pinprick star highlights.
    value=np.clip(((1-blend)*color+blend*mirror)/255,0,1)
    value=value**np.array([1.37,1.30,1.19])
    peak=value.max(axis=-1,keepdims=True)
    exposure=.37+.63*np.sqrt(peak)*peak
    return np.uint8(255*value*exposure)

def compress(files,outdir,fmt,mips):
    subprocess.run([str(texconv),'-nologo','-y','-m',str(mips),'-f',fmt,'-o',str(outdir),*map(str,files)],check=True,stdout=subprocess.DEVNULL)

def read_sky(image,east,north,up):
    h,w=image.shape[:2]
    x=(np.arctan2(east,north)/(2*np.pi)+.5)*w-.5
    y=np.clip((.5-np.arctan2(up,np.hypot(east,north))/np.pi)*h-.5,0,h-1)
    i,j=np.floor(x).astype('i'),np.floor(y).astype('i');k=np.minimum(j+1,h-1)
    a=(x-i)[...,None];b=(y-j)[...,None]
    return (1-b)*((1-a)*image[j,i%w]+a*image[j,(i+1)%w])+b*((1-a)*image[k,i%w]+a*image[k,(i+1)%w])

def reflection_faces(dome_mip,n):
    # Four subpixels per texel bilinearly sample the linear-light first sky mip.
    # This integrates a fine stellar point into the coarser cube instead of losing it
    # whenever the centre of a cube texel happens to miss the point.
    faces=[]
    for face in range(6):
        image=np.empty((n,n,3),'u1')
        for row in range(0,n,48):
            last=min(n,row+48);acc=np.zeros((last-row,n,3),'f')
            for dx,dy in [(.25,.25),(.75,.25),(.25,.75),(.75,.75)]:
                s,t=np.meshgrid(2*(np.arange(n)+dx)/n-1,2*(np.arange(row,last)+dy)/n-1)
                one=np.ones_like(s)
                axis=[(one,-t,-s),(-one,-t,s),(s,one,t),(s,-one,-t),(s,-t,one),(-s,-t,-one)][face]
                acc+=read_sky(dome_mip,*axis)
            image[row:last]=np.uint8(np.clip(np.rint(acc*.25),0,255))
        faces.append(image)
    return faces

def write_cubes(faces,temp):
    names=('MoonReflection','StreamMirror')
    header=None
    for name in names:
        inputs=[];order=[]
        for i in range(6):
            if name=='MoonReflection':face=faces[i]
            else:
                face=faces[[1,0,3,2,5,4][i]]
                face=face[:,::-1] if i in (2,3) else face[::-1]
            level=0
            while True:
                fn=temp/f'{name}-{i}-{level:02d}.png'
                Image.fromarray(face).save(fn,compress_level=1);inputs.append(fn);order.append(fn.with_suffix('.dds'))
                if face.shape[0]==1:break
                level+=1;face=stars.half(face)
        compress(inputs,temp,'BC3_UNORM',1)
        payload=bytearray()
        for f in order:
            raw=f.read_bytes();assert raw[:4]==b'DDS ' and raw[84:88]==b'DXT5'
            if header is None:header=bytearray(raw[:128])
            payload+=raw[128:]
        # DirectDraw legacy cubemap with six faces, each followed by its eleven mips.
        struct.pack_into('<I',header,8,struct.unpack_from('<I',header,8)[0]|0x20000)
        struct.pack_into('<I',header,28,level+1)
        struct.pack_into('<I',header,108,0x401008)
        struct.pack_into('<I',header,112,0xFE00)
        (textures/(name+'.dds')).write_bytes(header+payload)

def cube_face(raw,index):
    header=bytearray(raw[:128]);struct.pack_into('<I',header,112,0)
    size=(len(raw)-128)//6
    return np.asarray(Image.open(io.BytesIO(header+raw[128+index*size:128+(index+1)*size])).convert('RGB'))

def inspect_stars(points,report):
    with Image.open(textures/'LunarSilk.dds') as decoded:
        image=np.asarray(decoded.convert('RGB'))
    h,w=image.shape[:2]
    px,py=points[:2];skip=report['restoredCores']
    ix=np.rint(px[skip:]).astype(int);iy=np.rint(py[skip:]).astype(int)
    sample_area=(abs((ix/w-.5)*360)<37)&((.5-iy/h)*180>0)&((.5-iy/h)*180<38)
    ix=ix[sample_area];iy=iy[sample_area]
    gain=np.zeros(len(ix))
    for dx in (-1,0,1):
        for dy in (-1,0,1):
            x,y=ix+dx,iy+dy
            old=stars.encoded(sample(original,((x+.5)/w-.5)*2*np.pi,(.5-(y+.5)/h)*np.pi)/255)
            gain=np.maximum(gain,(image[y,x].astype(float)-old)@[.2126,.7152,.0722])
    assert np.mean(gain>12)>.9
    with (textures/'LunarSilk.dds').open('rb') as f:header=f.read(148)
    report['entryNewPointsMeasuredInDDS']=int(np.sum(gain>12))
    report['entryMedianNewPeakGainSRGB']=round(float(np.median(gain)),2)
    report['domeMipCountReadBack']=struct.unpack_from('<I',header,28)[0]
    assert report['domeMipCountReadBack']==14
    # Compare identical world directions between the shader-readable BC7 sRGB dome and
    # the BC3 UNORM water cubemap. Their stored bytes have different transfer functions.
    rays=np.arange(100,935,23)
    col,row=np.meshgrid(rays,rays);s=2*(col+.5)/1024-1;t=2*(row+.5)/1024-1
    x=np.rint((np.arctan2(s,1)/2/np.pi+.5)*w-.5).astype(int)
    y=np.rint((.5-np.arctan2(t,np.hypot(s,1))/np.pi)*h-.5).astype(int)
    expected=stars.LUT[image[y,x]]*255
    observed=cube_face((textures/'MoonReflection.dds').read_bytes(),2)[row,col]
    median=float(np.median(np.abs(expected-observed)))
    assert median<3.0
    report['northCubeToDecodedDomeMedianRadianceErrorOf255']=round(median,3)

def build(temp):
    w,h=8192,4096
    base,points,report=stars.catalogue(original,w,h)
    dome=np.empty((h,w,3),'u1')
    for lo in range(0,h,32):
        v,u=np.meshgrid((np.arange(lo,lo+32)+.5)/h,(np.arange(w)+.5)/w,indexing='ij')
        dome[lo:lo+32]=stars.apply(sample(base,(u-.5)*2*np.pi,(.5-v)*np.pi),points,lo,w)
    path=temp/'LunarSilk.png'
    Image.fromarray(dome).save(path,compress_level=1)
    cube_source=stars.half(dome);del dome
    compress([path],textures,'BC7_UNORM_SRGB',0)
    faces=reflection_faces(cube_source,1024);del cube_source
    write_cubes(faces,temp)
    # Independently decode the three runtime files. Compare the differently oriented
    # cubes and their source, allowing for the native BC3 quantization.
    raw=(textures/'MoonReflection.dds').read_bytes();mirror=(textures/'StreamMirror.dds').read_bytes()
    errors=[];orient_errors=[]
    for i,j in enumerate([1,0,3,2,5,4]):
        assert struct.unpack_from('<I',raw,28)[0]==11 and len(raw)==len(mirror)
        decoded=cube_face(raw,i)
        errors.append(float(np.abs(decoded.astype(float)-faces[i]).mean()))
        opposite=cube_face(mirror,j)
        direct=opposite[:,::-1] if i in (2,3) else opposite[::-1]
        orient_errors.append(float(np.abs(decoded.astype(float)-direct).mean()))
    assert max(errors)<4 and max(orient_errors)<3
    x0,y0=4250,1240
    crop=(x0,y0,x0+900,y0+490)
    with Image.open(textures/'LunarSilk.dds') as decoded:
        assert decoded.size==(w,h)
        result=decoded.crop(crop).convert('RGB')
    from PIL import ImageDraw,ImageFont
    y,x=np.mgrid[y0:y0+490,x0:x0+900]
    # Reproduce the original dome's BC7 sRGB transfer before comparing it with the
    # decoded revision. Numeric shader radiance stays fixed under this conversion.
    before=stars.encoded(sample(original,((x+.5)/w-.5)*2*np.pi,(.5-(y+.5)/h)*np.pi)/255)
    preview=Image.new('RGB',(912,1054),(19,23,29));pen=ImageDraw.Draw(preview)
    font=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',19)
    for row,(label,img) in enumerate([('Original panorama at native sky scale',Image.fromarray(before)),('Revised sky · decoded from Fallout DDS',result)]):
        off=6+row*526;pen.text((8,off),label,font=font,fill=(227,231,236));preview.paste(img,(6,off+31))
    preview.save(here/'Fine-star-comparison.jpg',quality=97,subsampling=0)
    report.update(dome=[w,h,14],cube=[1024,1024,11],cubeSourceMeanError=errors,cubeOrientationMeanError=orient_errors,
                  comparisonTexelCrop=crop)
    inspect_stars(points,report)
    (here/'Fine-stars.json').write_text(json.dumps(report,indent=2))

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as working:build(Path(working))

