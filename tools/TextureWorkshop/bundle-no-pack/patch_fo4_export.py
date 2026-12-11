"""Stop baked_mesh.blend from packing duplicate copies of the bundle's DDS maps (fo4_export.py is CRLF)."""
from pathlib import Path

p = Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons/texture_workshop/fo4_export.py'
s = p.read_bytes().decode('utf-8')
assert '\r\n' in s
s = s.replace('\r\n', '\n')
old_load = """                for k,v in {'color':files['diffuse'],'normal_dx':files['normal'],'smoothspec':files['smoothspec'],
                            **({'emissive':files['glow']} if glow_present else {})}.items():
                    preview_maps[k]=core.read_image(v,k not in {'color','emissive'})
"""
new_load = """                preview_sources={'color':files['diffuse'],'normal_dx':files['normal'],'smoothspec':files['smoothspec'],
                                 **({'emissive':files['glow']} if glow_present else {})}
                for k,v in preview_sources.items():
                    preview_maps[k]=core.read_image(v,k not in {'color','emissive'})
"""
old_write = """                bpy.data.libraries.write(str(stage/'baked_mesh.blend'),{scene},fake_user=False)
"""
new_write = """                # The bundle already holds these maps as DDS: reference them relative to the bundle instead
                # of packing a second copy into baked_mesh.blend. Maps read through a decoded cache
                # (DDS formats Blender cannot open) stay packed so the preview still loads.
                for k,im in preview_maps.items():
                    if im.packed_file and Path(bpy.path.abspath(im.filepath)).resolve()==Path(preview_sources[k]).resolve():
                        im.unpack(method='REMOVE')
                bpy.data.libraries.write(str(stage/'baked_mesh.blend'),{scene},fake_user=False,path_remap='RELATIVE')
"""
assert s.count(old_load) == 1 and s.count(old_write) == 1
s = s.replace(old_load, new_load).replace(old_write, new_write)
p.write_bytes(s.replace('\n', '\r\n').encode('utf-8'))
import ast
ast.parse(p.read_text(encoding='utf-8'))
print('patched', p)
