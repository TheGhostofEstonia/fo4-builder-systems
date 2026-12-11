"""Write the fixed Fallout 4 BGSM v2 layout; paths are relative to Data/Textures."""
import struct
from pathlib import PurePosixPath

def texture_path(path):
    path=str(path).replace('\\','/').strip('/')
    if not path:return ''
    if ':' in path or '..' in PurePosixPath(path).parts or path.lower().startswith(('data/','textures/')):
        raise ValueError('Texture paths must be relative to Data/Textures, without .. or a drive letter.')
    if not path.isascii():raise ValueError('Use ASCII paths for Fallout assets.')
    return path

def encode(textures,alpha_mode='OPAQUE',threshold=128,two_sided=False,emittance=1,
           specular=1,smoothness=1,skin=False,palette=False):
    if alpha_mode not in {'OPAQUE','CLIP','BLEND'}:raise ValueError('Unknown alpha mode.')
    if not 0<=threshold<=255:raise ValueError('Alpha threshold must be 0-255.')
    tex={k:texture_path(v) for k,v in textures.items()}
    data=bytearray()
    def put(fmt,*values):data.extend(struct.pack('<'+fmt,*values))
    def string(text):
        raw=text.encode('ascii')+b'\0';put('I',len(raw));data.extend(raw)
    emit=bool(tex.get('glow')) and emittance>0
    put('4sII',b'BGSM',2,3);put('5f',0,0,1,1,1)
    put('BII',1 if alpha_mode=='BLEND' else 0,6 if alpha_mode=='BLEND' else 0,7 if alpha_mode=='BLEND' else 0)
    put('B?',threshold,alpha_mode=='CLIP')
    put('8?',True,True,False,False,False,two_sided,False,False)
    put('??f',False,False,0);put('?f',bool(tex.get('environment')),1);put('?',palette)
    for k in ('diffuse','normal','smoothspec','palette','environment','glow','inner','wrinkles','displacement'):string(tex.get(k,''))
    put('?',alpha_mode=='CLIP');put('?ff?f',False,2,0,False,.3)
    put('?3fff',True,1,1,1,specular,smoothness)
    put('7f',5,-1,-1,-1,-1,-1,-1);string('')
    put('??',False,emit)
    if emit:put('3f',1,1,1)
    put('f??',emittance,False,False)
    put('6?',False,True,False,True,False,False)
    put('4?',emit,False,False,False);put('3f',128/255,128/255,128/255)
    put('4?',False,skin,skin,False)
    put('6f',-.5,10,1,1,0,1);put('?',False)
    return bytes(data)
