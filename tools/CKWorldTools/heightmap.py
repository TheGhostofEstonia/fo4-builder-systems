"""Lossless height samples shared by native LAND and the Blender mesh builder.

PNG rows are decoded without color/gamma conversion and exposed bottom-to-top.
"""
from array import array
from pathlib import Path
import math,struct,zlib

MAX_PIXELS=4097*4097

class Heightmap:
    def __init__(self,width,height,values):
        self.width,self.height=width,height;self.values=array('f',values)
        if width<2 or height<2 or width*height>MAX_PIXELS or len(self.values)!=width*height:raise ValueError('Heightmap dimensions must be 2..4097 and match samples')
        if any(not math.isfinite(v) or not 0<=v<=1 for v in self.values):raise ValueError('Heightmap samples must be finite normalized values')
    def sample(self,u,v):
        x=max(0,min(1,float(u)))*(self.width-1);y=max(0,min(1,float(v)))*(self.height-1)
        i=min(self.width-2,int(x));j=min(self.height-2,int(y));a=x-i;b=y-j
        p=self.values;w=self.width
        return (1-b)*((1-a)*p[j*w+i]+a*p[j*w+i+1])+b*((1-a)*p[(j+1)*w+i]+a*p[(j+1)*w+i+1])

def _paeth(a,b,c):
    p=a+b-c;da,db,dc=abs(p-a),abs(p-b),abs(p-c)
    return a if da<=db and da<=dc else b if db<=dc else c

def load(path,width=None,height=None):
    path=Path(path);raw=path.read_bytes()
    if path.suffix.lower() in ('.raw','.r16'):
        if width is None or height is None:raise ValueError('RAW16 requires explicit width and height')
        width,height=int(width),int(height)
        if width*height>MAX_PIXELS or len(raw)!=width*height*2:raise ValueError('RAW16 dimensions do not match file length')
        rows=[struct.unpack_from('<'+'H'*width,raw,y*width*2) for y in range(height)]
        return Heightmap(width,height,(n/65535 for row in reversed(rows) for n in row))
    width,height,color,pixels=_png_pixels(raw)
    luminance=lambda p:p[0] if color in (0,4) else sum(c*w for c,w in zip(p,(.2126,.7152,.0722)))
    return Heightmap(width,height,(luminance(p) for row in reversed(pixels) for p in row))

def _png_pixels(raw):
    """Decode a non-interlaced 8/16-bit PNG: (width, height, color type, rows of normalized channel tuples), top row first."""
    if raw[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError('Use grayscale 8/16-bit PNG or little-endian RAW16')
    pos=8;packed=[];header=None
    while pos<len(raw):
        if pos+12>len(raw):raise ValueError('Truncated PNG chunk')
        size,=struct.unpack_from('>I',raw,pos);kind=raw[pos+4:pos+8];data=raw[pos+8:pos+8+size]
        if len(data)!=size or pos+12+size>len(raw):raise ValueError('Truncated PNG payload')
        crc,=struct.unpack_from('>I',raw,pos+8+size)
        if zlib.crc32(kind+data)&0xffffffff!=crc:raise ValueError('PNG checksum mismatch')
        if kind==b'IHDR':header=struct.unpack('>IIBBBBB',data)
        elif kind==b'IDAT':packed.append(data)
        elif kind==b'IEND':break
        pos+=size+12
    if not header:raise ValueError('PNG has no header')
    width,height,depth,color,compression,filtering,interlace=header
    channels={0:1,2:3,4:2,6:4}.get(color)
    if not channels or depth not in (8,16) or interlace or compression or filtering:raise ValueError('Use a non-interlaced grayscale/RGB PNG with 8 or 16 bits/channel')
    if width<2 or height<2 or width*height>MAX_PIXELS:raise ValueError('Heightmap is too small or exceeds 4097² pixels')
    stride=width*channels*(depth//8);bpp=channels*(depth//8);expected=(stride+1)*height
    decoder=zlib.decompressobj();pixels=decoder.decompress(b''.join(packed),expected+1)
    if len(pixels)!=expected or not decoder.eof:raise ValueError('PNG decoded size does not match dimensions')
    rows=[];previous=bytearray(stride)
    for y in range(height):
        at=y*(stride+1);mode=pixels[at];row=bytearray(pixels[at+1:at+1+stride])
        if mode not in range(5):raise ValueError('Unsupported PNG row filter')
        for x in range(stride):
            a=row[x-bpp] if x>=bpp else 0;b=previous[x];c=previous[x-bpp] if x>=bpp else 0
            prediction=(0,a,b,(a+b)//2,_paeth(a,b,c))[mode]
            row[x]=(row[x]+prediction)&255
        samples=struct.unpack('>'+'H'*(width*channels),row) if depth==16 else row;maximum=65535 if depth==16 else 255
        rows.append([tuple(samples[x*channels+k]/maximum for k in range(channels)) for x in range(width)])
        previous=row
    return width,height,color,rows

class RgbImage:
    """Bilinear RGB sampling in the same lower-left (u, v) space as Heightmap; returns 0..255 per channel."""
    def __init__(self,width,height,pixels):
        self.channels=[Heightmap(width,height,(p[k] for row in reversed(pixels) for p in row)) for k in range(3)]
    def sample(self,u,v):
        return tuple(channel.sample(u,v)*255 for channel in self.channels)

def load_rgb(path):
    """An RGB (or grayscale) PNG for landscape vertex colors."""
    width,height,color,pixels=_png_pixels(Path(path).read_bytes())
    if color in (0,4):pixels=[[(p[0],p[0],p[0]) for p in row] for row in pixels]
    return RgbImage(width,height,pixels)


def save_png16(path,width,height,values):
    """Write lower-left normalized sample rows as a lossless grayscale PNG."""
    data=Heightmap(width,height,values);rows=[]
    for y in reversed(range(height)):
        rows.append(b'\0'+struct.pack('>'+'H'*width,*(round(data.values[y*width+x]*65535) for x in range(width))))
    def chunk(kind,payload):return struct.pack('>I',len(payload))+kind+payload+struct.pack('>I',zlib.crc32(kind+payload)&0xffffffff)
    raw=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,16,0,0,0,0))+chunk(b'IDAT',zlib.compress(b''.join(rows)))+chunk(b'IEND',b'')
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw);return path
