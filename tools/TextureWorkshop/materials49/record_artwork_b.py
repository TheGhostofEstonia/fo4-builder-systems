import json, struct, shutil, sys
from pathlib import Path
root=Path(r"D:\SteamLibrary\steamapps\common\Fallout 4\Tools\TextureWorkshop\materials49")
for a in sys.argv[1:]:
    m=root/"generation"/f"{int(a):02d}.json"
    meta=json.loads(m.read_text(encoding="utf-8"))
    src=Path(meta["source_path"]); dst=root/"artwork"/f"{int(a):02d}.png"
    dst.parent.mkdir(parents=True,exist_ok=True)
    if dst.exists(): raise FileExistsError(dst)
    shutil.copy2(src,dst)
    w,h=struct.unpack(">II",dst.read_bytes()[16:24])
    meta.update(output_path=str(dst),width=w,height=h)
    m.write_text(json.dumps(meta,indent=2),encoding="utf-8")
    print(json.dumps(dict(id=a,path=str(dst),dimensions=[w,h])))

