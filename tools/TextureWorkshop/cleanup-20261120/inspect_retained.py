"""Read-only dependency audit before removing generated caches."""
import bpy,json
from pathlib import Path

ROOT=Path(__file__).parent
files=[
 Path(r'C:\Users\taavi\.codex\visualizations\2026\11\18\01a1f070-051a-7ac3-911f-6f7ade05ca87\bake-freeze\Recovered Paint Session.blend'),
 Path(r'C:\Users\taavi\AppData\Local\Temp\quit.blend'),
 Path(r'C:\Users\taavi\Documents\TextureWorkshopExports\001_v001\baked_mesh.blend'),
]
report=[]
for path in files:
    if not path.is_file():continue
    bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False)
    row={'file':str(path),'objects':[ob.name for ob in bpy.data.objects],
         'images':[{'name':im.name,'path':bpy.path.abspath(im.filepath),'source':im.source,
                    'packed':bool(im.packed_file),'packed_count':len(im.packed_files),
                    'workshop_source':im.get('tw_source'),'paint_mask':bool(im.get('tw_material_mask'))}
                   for im in bpy.data.images],
         'libraries':[lib.filepath for lib in bpy.data.libraries]}
    report.append(row)
    print(json.dumps({'file':str(path),'images':len(row['images']),'unpacked':[im for im in row['images'] if not im['packed']]}),flush=True)
(ROOT/'retained-dependencies.json').write_text(json.dumps(report,indent=2))
