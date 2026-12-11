"""Independent written-PNG decoder audit, not the generator's in-memory arrays."""
from pathlib import Path
import json,hashlib,struct,zlib
import numpy as np
root=Path(__file__).parent
manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
records=manifest['stencils'];assert len(records)==19
files=list((root/'stencils').glob('*.png'));assert len(files)==19
hashes=set();report=[]
for record in records:
    path=root/'stencils'/record['file'];encoded=path.read_bytes()
    assert encoded[:8]==b'\x89PNG\r\n\x1a\n'
    position=8;compressed=b'';width=height=0
    while position<len(encoded):
        size=struct.unpack('>I',encoded[position:position+4])[0]
        kind=encoded[position+4:position+8];data=encoded[position+8:position+8+size]
        crc=struct.unpack('>I',encoded[position+8+size:position+12+size])[0]
        assert zlib.crc32(kind+data)&0xffffffff==crc
        if kind==b'IHDR':
            width,height,depth,colour,compression,filtering,interlace=struct.unpack('>IIBBBBB',data)
            assert (width,height,depth,colour,compression,filtering,interlace)==(1024,1024,8,0,0,0,0)
        elif kind==b'IDAT':compressed+=data
        position+=size+12
    decoded=np.frombuffer(zlib.decompress(compressed),dtype=np.uint8).reshape(height,width+1)
    assert not decoded[:,0].any();image=decoded[:,1:]
    assert image.max()>220 and image.min()==0
    assert not(image[:32].any() or image[-32:].any() or image[:,:32].any() or image[:,-32:].any())
    assert np.count_nonzero((image>0)&(image<255))>100
    digest=hashlib.sha256(encoded).hexdigest();assert digest==record['sha256'] and digest not in hashes;hashes.add(digest)
    report.append({'file':path.name,'decoded_grayscale':True,'black_border':True,'nonempty_antialiased_mask':True,'sha256':digest})
(root/'asset-verification.json').write_text(json.dumps({'count':len(report),'passed':True,'method':'Read-back PNG chunk CRC, decode zlib scanlines, measure pixel invariants; independent of generator arrays','stencils':report},indent=2))
print('WRITTEN PNG AUDIT PASSED',len(report))
