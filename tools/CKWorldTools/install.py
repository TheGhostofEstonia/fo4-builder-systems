"""Install the built native bridge, preserving a transaction receipt."""
from pathlib import Path
import json, re, struct, subprocess
import worldspace

# Same instruction pattern as native/scale_patch.h (displacement bytes are wildcards).
CLAMP=re.compile(re.escape(bytes.fromhex('B8E8030000663BC876050FB7C8EB0A66413BCC7304410FB7CC66898B'))+b'....',re.S)
MINIMUM=bytes.fromhex('41BC01000000')


def clamp_matches(exe):
    """Number of scale clamp sites the bridge would find in the executable sections of exe."""
    raw=Path(exe).read_bytes();pe=struct.unpack_from('<I',raw,60)[0]
    count,=struct.unpack_from('<H',raw,pe+6);optional,=struct.unpack_from('<H',raw,pe+20)
    matches=0
    for i in range(count):
        entry=pe+24+optional+40*i
        size,pointer=struct.unpack_from('<II',raw,entry+16);flags,=struct.unpack_from('<I',raw,entry+36)
        if not flags&0x20000000:continue
        code=raw[pointer:pointer+size]
        matches+=sum(1 for m in CLAMP.finditer(code) if MINIMUM in code[max(0,m.start()-0x100):m.start()])
    return matches

def install():
    check=subprocess.run(['tasklist','/FI','IMAGENAME eq CreationKit.exe','/NH'],capture_output=True,text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if 'creationkit.exe' in check.stdout.lower():raise RuntimeError('Close Creation Kit before installing the bridge')
    # The bridge installs on any CK; report whether its scale patch will find the clamp.
    scale_sites=clamp_matches(worldspace.GAME/'CreationKit.exe')
    if scale_sites!=1:print('Scale patch will stay inactive in this CK build (clamp sites found: '+str(scale_sites)+'); menus still install.')
    source=worldspace.ROOT/'native/build/CKWorldTools.dll'
    changes={worldspace.GAME/'CKPEPlugins/CKWorldTools.dll':source.read_bytes(),
        worldspace.GAME/'CKWorldTools.exe':(source.parent/'CKWorldTools.exe').read_bytes(),
        worldspace.ROOT/'QuestAuthor.exe':(source.parent/'QuestAuthor.exe').read_bytes()}
    config=worldspace.GAME/'CKWorldTools.ini'
    if not config.exists():changes[config]=b'[Runtime]\r\nPython=C:\\Python314\\pythonw.exe\r\n'
    result=worldspace.transact(changes,history=worldspace.ROOT/'install-history',label='Install CK World Tools bridge')
    print(json.dumps({'receipt':result['receipt'],'dll_sha256':worldspace.digest(source),'scale_clamp_sites':scale_sites},indent=2))

if __name__=='__main__':install()
