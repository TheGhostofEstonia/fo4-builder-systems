"""Real Fallout exports (full stack and high-to-low) into an isolated folder; the bundle .blend must not pack its maps.

Run: blender -b --python test_bundle_no_pack.py   (game Data redirected to ./integration-game; writes report.json)
"""
import bpy, json, struct, sys, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons'))
import texture_workshop
from texture_workshop import fo4_export, fo4_ui
if not hasattr(bpy.types.Scene, 'tw_fo4'):     # enabled add-ons are already registered
    texture_workshop.register()
results = {}


def check(name, cond, detail=''):
    results.setdefault('checks', []).append({'check': name, 'pass': bool(cond), 'detail': str(detail)})


def bundle_blend(bundle):
    path = bundle / 'baked_mesh.blend'
    dds = {p.resolve() for p in (bundle / 'Data' / 'Textures').rglob('*') if p.suffix.lower() == '.dds'}
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        dst.objects = list(src.objects)
    images = []
    for ob in dst.objects:
        for slot in ob.material_slots:
            for n in slot.material.node_tree.nodes:
                if n.type == 'TEX_IMAGE' and n.image:
                    im = n.image
                    size = tuple(im.size)
                    images.append({'name': im.name, 'packed': im.packed_file is not None,
                                   'file': str(Path(bpy.path.abspath(im.filepath)).resolve()),
                                   'in_bundle': Path(bpy.path.abspath(im.filepath)).resolve() in dds,
                                   'loaded': size != (0, 0) and im.has_data and len(im.pixels) > 0, 'size': list(size)})
    for ob in dst.objects:
        bpy.data.objects.remove(ob)
    return {'mb': round(path.stat().st_size / 2 ** 20, 3), 'images': images}


try:
    bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object; obj.name = 'Bundle pack target'; obj.scale = (2, 1, .25)
    mat = bpy.data.materials.new('Glow and cutout'); mat.use_nodes = True
    p = mat.node_tree.nodes.get('Principled BSDF')
    p.inputs['Base Color'].default_value = (.08, .3, .12, 1); p.inputs['Roughness'].default_value = .35
    p.inputs['Alpha'].default_value = .8; p.inputs['Emission Color'].default_value = (.03, .8, .2, 1)
    p.inputs['Emission Strength'].default_value = 4; obj.data.materials.append(mat)
    s = bpy.context.scene.tw_fo4
    out = ROOT / 'integration-bundles'; out.mkdir(exist_ok=True)
    s.output_folder = str(out); s.resolution = '1024'; s.alpha_mode = 'CLIP'; s.alpha_threshold = 100
    s.two_sided = True; s.emittance = 1.75; s.projection_keep_detail = False; s.projection_distance = .05
    fo4_export.GAME_DATA = ROOT / 'integration-game/Data'; fo4_export.GAME_DATA.mkdir(parents=True, exist_ok=True)
    bpy.context.view_layer.update()

    s.asset_name = 'NoPackStack'
    bundle = fo4_export.export_stack(bpy.context, s, progress=lambda label, *a: print(label, flush=True))
    report = json.loads((bundle / 'manifest.json').read_text())
    check('export completed with NIF and collision', report['nif']['verified'] and report['nif']['collision'])
    check('glow map exported (4 maps)', len(report['textures']) == 4, report['textures'])
    info = bundle_blend(bundle)
    results['full_stack'] = info
    check('no packed images in bundle blend', not any(i['packed'] for i in info['images']), info['images'])
    check('all maps reference the bundle DDS', len(info['images']) == 4 and all(i['in_bundle'] for i in info['images']))
    check('all maps load from the bundle', all(i['loaded'] and i['size'] == [1024, 1024] for i in info['images']))
    check('bundle blend under 1 MB (4 x 1K maps no longer packed)', info['mb'] < 1.0, info['mb'])
    check('no session images left on the vanished temp folder',
          not [im.name for im in bpy.data.images if '.tw-export-' in im.filepath])

    # The add-on's own loader (Alpha preview) appends the baked object from the latest export.
    s.last_export = str(bundle)
    ob = fo4_ui.load_baked_mesh(bpy.context, s)
    ims = [n.image for sl in ob.material_slots for n in sl.material.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image]
    check('load_baked_mesh preview loads every map', ims and all(tuple(i.size) != (0, 0) and i.has_data for i in ims),
          [(i.name, tuple(i.size)) for i in ims])
    bpy.data.objects.remove(ob)

    # Moving the bundle keeps relative references valid.
    moved = bundle.with_name(bundle.name + '_moved'); bundle.rename(moved)
    info_moved = bundle_blend(moved)
    check('relative references survive moving the bundle', all(i['in_bundle'] and i['loaded'] for i in info_moved['images']))
    moved.rename(bundle)

    high = obj.copy(); high.data = obj.data.copy(); high.name = 'Detailed source'
    bpy.context.collection.objects.link(high)
    sub = high.modifiers.new('More source triangles', 'SUBSURF'); sub.subdivision_type = 'SIMPLE'; sub.levels = 2
    bpy.context.view_layer.update()
    s.asset_name = 'NoPackHighLow'
    bundle2 = fo4_export.export_stack(bpy.context, s, geometry_sources=[high], progress=lambda label, *a: print(label, flush=True))
    info2 = bundle_blend(bundle2)
    results['high_to_low'] = info2
    check('high-to-low bundle has no packed maps', info2['images'] and not any(i['packed'] for i in info2['images']))
    check('high-to-low maps load from the bundle', all(i['in_bundle'] and i['loaded'] for i in info2['images']))
    raw = (fo4_export.GAME_DATA / 'Textures' / report['textures']['diffuse']).read_bytes()
    check('installed diffuse DDS is valid BC7 1K', raw[:4] == b'DDS ' and struct.unpack_from('<I', raw, 16)[0] == 1024
          and struct.unpack_from('<I', raw, 128)[0] == 99)
except Exception:
    results.setdefault('checks', []).append({'check': 'exception', 'pass': False, 'detail': traceback.format_exc()})

results['ok'] = all(c['pass'] for c in results.get('checks', []))
(ROOT / 'report.json').write_text(json.dumps(results, indent=2))
print('BUNDLE_NO_PACK', sum(c['pass'] for c in results['checks']), '/', len(results['checks']), flush=True)
sys.exit(0 if results['ok'] else 1)
