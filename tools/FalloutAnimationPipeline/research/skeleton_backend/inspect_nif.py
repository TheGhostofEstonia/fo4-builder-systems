import sys,json,pathlib
sys.path.insert(0,r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\BlenderAutoCollision\reference\pynifly-29.1.0\io_scene_nifly')
from pyn.pynifly import NifFile
path=r'D:\SteamLibrary\steamapps\common\Fallout 4\Data\Meshes\Actors\character\characterassets\skeleton.nif'
n=NifFile(path)
rows=[dict(name=v.name,parent=v.parent.name if v.parent else None,type=v.blockname) for v in n.nodes.values()]
out=pathlib.Path(__file__).parent/'installed-nif-nodes.json';out.write_text(json.dumps(dict(path=path,game=n.game,root=n.rootName,nodes=rows),indent=2))
print('game',n.game,'root',n.rootName,'nodes',len(rows),'roots',[r['name'] for r in rows if not r['parent']]); print('first',rows[:14]);print(out)
