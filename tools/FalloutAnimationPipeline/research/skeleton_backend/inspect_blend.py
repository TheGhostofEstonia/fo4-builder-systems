import bpy,json,pathlib
out=pathlib.Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\FalloutAnimationPipeline\research\skeleton_backend')
rows=[]
for a in bpy.data.objects:
 if a.type!='ARMATURE':continue
 rows.append(dict(name=a.name,bones=len(a.data.bones),roots=[b.name for b in a.data.bones if not b.parent],custom={k:str(v)[:100] for k,v in a.items()},matrix_world=[list(r) for r in a.matrix_world],hierarchy=[dict(name=b.name,parent=b.parent.name if b.parent else None,use_deform=b.use_deform) for b in a.data.bones]))
stem=pathlib.Path(bpy.data.filepath).stem
(out/(stem+'-armatures.json')).write_text(json.dumps(rows,indent=2))
print(json.dumps([dict(name=a['name'],bones=a['bones'],roots=a['roots'],custom=a['custom']) for a in rows],indent=2))
