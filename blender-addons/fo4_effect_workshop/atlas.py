"""Bake camera frames into the selected FO4 system's native subtexture rectangles."""
import hashlib
import math
import struct
import subprocess
import tempfile
from pathlib import Path

import bpy
import numpy as np


def tga(path):
    data=path.read_bytes()
    start=18+data[0]
    width,height=struct.unpack_from('<HH',data,12)
    if data[1:3]!=b'\x00\x02' or data[16]!=32 or data[17]&16:
        raise ValueError('Expected uncompressed left-origin RGBA TGA from Blender.')
    pixels=np.frombuffer(data,dtype=np.uint8,count=width*height*4,offset=start).reshape(height,width,4)
    return pixels if data[17]&32 else pixels[::-1]


def bake(scene,layout,tile,dest,texconv,start,end):
    if not scene.camera or not layout or end<start:
        raise ValueError('Choose a camera, atlas layer, and an ordered frame range.')
    w,h=layout[0][1::2]
    cols,rows=round(1/w),round(1/h)
    if cols*rows!=len(layout) or cols*tile>8192 or rows*tile>8192:
        raise ValueError('Expected a complete rectangular atlas, at most 8192 pixels per side.')
    cells=[(round(u*cols),round(v*rows)) for u,du,v,dv in layout]
    if set(cells)!={(x,y) for y in range(rows) for x in range(cols)} or any(
        abs(du*cols-1)+abs(dv*rows-1)+abs(u*cols-x)+abs(v*rows-y)>1e-5
        for (u,du,v,dv),(x,y) in zip(layout,cells)):
        raise ValueError('Irregular subtexture rectangles are unsupported for camera baking.')
    if not texconv.is_file(): raise ValueError('Missing texconv: '+str(texconv))
    sheet=np.empty((rows*tile,cols*tile,4),dtype=np.uint8)
    window=bpy.context.window
    active=window.scene
    work=scene.copy()
    try:
        # Render uses the active window's frame when initializing the render.
        window.scene=work
        work.render.resolution_x=work.render.resolution_y=tile
        work.render.resolution_percentage=100
        work.render.pixel_aspect_x=work.render.pixel_aspect_y=1
        work.render.film_transparent=True
        work.render.use_border=False
        work.render.image_settings.file_format='TARGA_RAW'
        work.render.image_settings.color_mode='RGBA'
        work.render.use_file_extension=True
        with tempfile.TemporaryDirectory(prefix='fo4-fx-atlas-') as tmp:
            root=Path(tmp)
            for i,(x,y) in enumerate(cells):
                t=start+(end-start)*i/max(1,len(cells)-1)
                work.frame_set(math.floor(t),subframe=t-math.floor(t))
                frame=root/f'frame-{i}.tga'
                work.render.filepath=str(frame)
                bpy.ops.render.render(scene=work.name,write_still=True)
                sheet[y*tile:(y+1)*tile,x*tile:(x+1)*tile]=tga(frame)
            if sheet[:,:,3].max()==0: raise ValueError('All baked frames are transparent; check camera framing.')
            header=struct.pack('<BBBHHBHHHHBB',0,0,2,0,0,0,0,0,cols*tile,rows*tile,32,40)
            (root/'atlas.tga').write_bytes(header+sheet.tobytes())
            run=subprocess.run([str(texconv),'-nologo','-sepalpha','-if','BOX','-f','BC7_UNORM_SRGB','-srgbi','-m',
                                str(int(math.log2(tile))+1),'-o',str(root),str(root/'atlas.tga')],
                               capture_output=True,timeout=300,creationflags=subprocess.CREATE_NO_WINDOW)
            if run.returncode: raise ValueError((run.stdout+run.stderr).decode(errors='replace')[:1000])
            data=(root/'atlas.dds').read_bytes()
    finally:
        window.scene=active
        bpy.data.scenes.remove(work)
    dest.mkdir(parents=True,exist_ok=True)
    file=dest/(hashlib.sha256(data).hexdigest()+'.dds')
    if not file.exists(): file.write_bytes(data)
    if file.read_bytes()!=data: raise ValueError('Existing atlas differs from its content hash.')
    return file
