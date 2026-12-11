"""Explicit colour/data handling, channel packing and DDS validation."""
import json,struct,subprocess,tempfile
from pathlib import Path
import bpy
import numpy as np
from . import core,image_io

def srgb_to_linear(rgb):return np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4)
def linear_to_srgb(rgb):return np.where(rgb<=.0031308,rgb*12.92,1.055*np.maximum(rgb,0)**(1/2.4)-.055)

def rgba(rgb,alpha=1):
    result=np.ones((*rgb.shape[:2],4),np.float32);result[:,:,:3]=rgb[:,:,:3];result[:,:,3]=alpha
    return result

def image_pixels(path,data=True):
    im=core.read_image(bpy.path.abspath(path),data=data)
    a=core.pixels(im).copy()
    if not data and not im.is_float:a[:,:,:3]=srgb_to_linear(a[:,:,:3])
    return a

def same_size(*arrays):
    if len({a.shape[:2] for a in arrays})>1:raise ValueError('Input map dimensions differ. Resize them explicitly before packing.')

def smoothspec(specular,roughness):
    same_size(specular,roughness)
    out=np.zeros_like(specular);out[:,:,0]=specular[:,:,0];out[:,:,1]=1-roughness[:,:,0];out[:,:,3]=1
    return np.clip(out,0,1)

def diffuse_alpha(color,opacity):
    same_size(color,opacity);out=color.copy();out[:,:,3]=np.clip(opacity[:,:,0],0,1);return out

def save_png(array,path,color=False):
    h,w=array.shape[:2];im=bpy.data.images.new('TW output',width=w,height=h,alpha=True,float_buffer=False)
    try:
        # Image.save writes these generated pixels directly. Encode RGB explicitly;
        # alpha and packed channels must never pass through the colour transfer curve.
        pixels=np.array(array,dtype=np.float32,copy=True)
        if color:pixels[:,:,:3]=linear_to_srgb(pixels[:,:,:3])
        im.colorspace_settings.name='Non-Color'
        im.alpha_mode='STRAIGHT';im.pixels.foreach_set(np.ascontiguousarray(pixels).ravel());im.update()
        im.file_format='PNG';im.filepath_raw=str(path);im.save()
    finally:bpy.data.images.remove(im)

def dds(png,folder,format):
    return dds_many([(png,folder,format)])[0]

def dds_many(jobs):
    """Encode (png, folder, format) jobs. texconv processes run concurrently; every
    Blender call stays on this thread. Results and the first error follow job order."""
    from concurrent.futures import ThreadPoolExecutor
    converter=image_io.texconv_path()
    with tempfile.TemporaryDirectory(prefix='tw-dds-data-') as temporary:
        commands=[]
        for index,(png,folder,format) in enumerate(jobs):
            command=[converter,'-nologo','-f',format,'-m','0','-o',str(folder)]
            if format.endswith('_SRGB'):command+=['-srgb']
            # Blender tags even Non-Color PNGs as sRGB. WIC/texconv then linearizes
            # normal and packed data values (0.5 becomes 0.214). An untagged TGA
            # preserves their numeric channels, including during mip generation.
            source=Path(png)
            if not format.endswith('_SRGB'):
                im=bpy.data.images.load(str(source),check_existing=False)
                try:
                    im.colorspace_settings.name='Non-Color';im.alpha_mode='STRAIGHT'
                    core.image_size(im)
                    (Path(temporary)/str(index)).mkdir()
                    source=Path(temporary)/str(index)/(source.stem+'.tga')
                    im.file_format='TARGA';im.filepath_raw=str(source);im.save()
                finally:bpy.data.images.remove(im)
            commands.append(command+[str(source)])
        def run(command):
            return subprocess.run(command,capture_output=True,text=True,timeout=180,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        with ThreadPoolExecutor(max_workers=max(1,min(len(commands),4))) as pool:
            results=list(pool.map(run,commands))
    targets=[]
    for (png,folder,_),result in zip(jobs,results):
        if result.returncode:raise ValueError('DDS conversion failed: '+(result.stdout+result.stderr).strip())
        target=Path(folder)/(Path(png).stem+'.dds')
        if not target.exists():
            target=next((p for p in Path(folder).iterdir() if p.stem.lower()==Path(png).stem.lower() and p.suffix.lower()=='.dds'),None)
        if not target or not target.stat().st_size:raise ValueError('DDS converter produced no output.')
        targets.append(target)
    return targets

def validate_cube(path):
    p=Path(bpy.path.abspath(str(path)))
    if not p.is_file():raise ValueError('Choose an existing cubemap DDS.')
    with p.open('rb') as stream:header=stream.read(148)
    if len(header)<128 or header[:4]!=b'DDS ':raise ValueError('Invalid DDS cubemap header.')
    h,w=struct.unpack_from('<II',header,12);caps=struct.unpack_from('<I',header,112)[0]
    if not w or w!=h or w&(w-1):raise ValueError('Cubemap faces must be square and power-of-two.')
    if header[84:88]==b'DX10':
        if len(header)<148:raise ValueError('Incomplete DX10 header.')
        fmt,dimension,misc,count,_=struct.unpack_from('<5I',header,128)
        if dimension!=3 or not misc&4 or count!=1:raise ValueError('Choose one six-face 2D cubemap, not an array or flat image.')
        block={71:8,72:8,74:16,75:16,77:16,78:16,80:8,81:8,83:16,84:16,95:16,96:16,98:16,99:16}.get(fmt)
        pixel={2:16,10:8,28:4,29:4,87:4,91:4}.get(fmt);offset=148
    else:
        if caps&0xFE00!=0xFE00:raise ValueError('DDS does not contain all six cube faces.')
        fourcc=header[84:88];block={b'DXT1':8,b'DXT3':16,b'DXT5':16,b'ATI2':16,b'BC5U':16}.get(fourcc)
        pixel=struct.unpack_from('<I',header,88)[0]//8 if fourcc==b'\0'*4 else None;offset=128
    if not block and not pixel:raise ValueError('Unsupported cubemap DDS encoding; use BC1/3/6H/7 or RGBA.')
    mips=max(1,struct.unpack_from('<I',header,28)[0])
    if mips>w.bit_length():raise ValueError('Cubemap declares too many mip levels.')
    size=0
    for level in range(mips):
        edge=max(1,w>>level);size+=((edge+3)//4)**2*block if block else edge*edge*pixel
    if p.stat().st_size<offset+6*size:raise ValueError('Cubemap is truncated; one or more faces/mip levels are missing.')
    return {'path':str(p),'face_size':w,'mips':mips}

def palette(start,end,width=256,height=16):
    ramp=np.linspace(np.array(start[:3]),np.array(end[:3]),width,dtype=np.float32)
    return rgba(np.broadcast_to(ramp,(height,width,3)).copy())
