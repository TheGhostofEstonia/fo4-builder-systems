"""Build the stand-alone interior precipitation cell. No exterior records."""
import struct
from weather import GAME,HERE,Record,group,packed,records,sub,zstr

FILE='SafeHavenFallLab.esp'
CELL=0x01000800
POOL=0x01000801
PATH=HERE/'build'/FILE
def u(n):return struct.pack('<I',n)
def record(sig,id,fields,flags=0):
    return Record(sig,id,flags,b''.join(sub(k,v) for k,v in fields),struct.pack('<IHH',0,131,0))
def build():
    source=next(r for r in records(GAME/'Data/Fallout4.esm',{b'CELL'}) if r.form_id==0x1f7a9)
    light=bytearray(dict(source.subs())[b'XCLL'])
    for offset,rgb in {0:(62,71,79),4:(134,158,150),8:(41,55,64)}.items():light[offset:offset+3]=bytes(rgb)
    cell=record(b'CELL',CELL,[('EDID',zstr('SafeHavenFallLab')),('FULL',zstr('Safe Haven precipitation court')),
        ('DATA',struct.pack('<H',0x183)),('XCLL',light),('XCLW',struct.pack('<f',-240)),('XCWT',u(0x197c58))])
    base=record(b'MSTT',POOL,[('EDID',zstr('SafeHavenFallLabEmitter')),('OBND',struct.pack('<6h',-2300,-2300,-2300,2300,2300,2300)),
        ('MODL',zstr(r'SafeHavenSky\SurfaceFall.nif')),('DATA',bytes(1))])
    refs=[]
    def place(base,name,pos,rot=(0,0,0),scale=1):
        id=0x01000810+len(refs)
        fields=[('EDID',zstr('SHFall'+name)),('NAME',u(base))]
        if scale!=1:fields.append(('XSCL',struct.pack('<f',scale)))
        fields.append(('DATA',struct.pack('<6f',*pos,*rot)));refs.append(record(b'REFR',id,fields))
    place(0x32,'Arrival',(0,-210,12))
    place(POOL,'CourtEmitter',(0,0,0),(0,0,.37))
    place(0x9c82c,'RockBank',(-276,122,17),(0,.14,.12),.86)
    place(0x11fbf8,'PierRoof',(180,173,116),(0,.06,.12),1.25)
    place(0x197c59,'RainPool',(190,-130,9),(0,0,.14),.44)
    for i,(x,y) in enumerate([(12,-152),(370,-264),(405,112),(-258,-245)]):
        # A broad bank straddles the shore at its natural waterline.
        place(0x3d721,'BorderStone'+str(i),(x,y,-8 if i==0 else 4),(0,.12,i*1.12),.68 if i==0 else .24)
    for x in range(-1,2):
        for y in range(-1,2):place(0x491c5,'Paving'+str(len(refs)),(x*512,y*512,0))
    for i,(x,y,z) in enumerate([(-345,48,207),(245,130,300),(230,-242,150)]):
        place(0x517b0,'WorkLight'+str(i),(x,y,z))
    kids=group(u(CELL),6,group(u(CELL),9,b''.join(map(packed,refs))))
    tree=group(b'CELL',0,group(u((CELL&0xffffff)%10),2,group(u(((CELL&0xffffff)//10)%10),3,packed(cell)+kids)))
    h=record(b'TES4',0,[('HEDR',struct.pack('<fII',1.0,8+len(refs),0x810+len(refs))),('CNAM',zstr('Safe Haven')),('MAST',zstr('Fallout4.esm')),('DATA',bytes(8))])
    PATH.parent.mkdir(exist_ok=True);PATH.write_bytes(packed(h)+group(b'MSTT',0,packed(base))+tree)
    result=list(records(PATH));assert len(result)==3+len(refs) and not any(r.signature==b'WRLD' for r in result)
    return PATH

if __name__=='__main__':print(build())
