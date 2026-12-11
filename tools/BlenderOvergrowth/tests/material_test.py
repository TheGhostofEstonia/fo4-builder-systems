"""Verify live appearance changes, UVs, preservation, persistence and fallback."""
import hashlib
import json
from pathlib import Path
import sys
import bpy

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'test-output'
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))
import verdant_wrap as addon
addon.register()
checks = []


def check(condition, message):
    assert condition, message
    checks.append(message)


def layers(obj):
    return {o[addon.TAG]: o for o in addon.generated(obj)}


def node_signature(mat):
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    data = [(n.name, n.bl_idname) for n in nodes]
    edges = [(l.from_node.name, l.from_socket.name, l.to_node.name, l.to_socket.name) for l in links]
    return hashlib.sha256(repr((data, edges)).encode()).hexdigest()


check(bpy.ops.object.verdant_load_image.get_rna_type() is not None, 'Image file picker operator registers successfully')
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bpy.ops.mesh.primitive_cube_add(size=2)
source = bpy.context.object
source.name = 'LiveMaterialSource'
saved_uvs = [tuple(item.uv) for item in source.data.uv_layers.active.data]
source.data.uv_layers.remove(source.data.uv_layers.active)
source.data.update()
bpy.context.view_layer.update()
source.verdant.enabled = True
objects = layers(source)
check(len(objects['Moss'].data.uv_layers) == 0, 'Moss without source UVs keeps its projection fallback')
mesh_ids = {role: obj.data.as_pointer() for role, obj in objects.items()}
object_ids = {role: obj.as_pointer() for role, obj in objects.items()}
source_mesh = source.data
for role in ('Leaves', 'Vines'):
    uv = objects[role].data.uv_layers.active
    check(uv is not None and len(uv.data) == len(objects[role].data.loops), role + ' has UV coordinates for image materials')

chosen = {}
signatures = {}
for role in ('Leaves', 'Vines', 'Moss'):
    mat = bpy.data.materials.new('User_' + role)
    mat.use_nodes = True
    mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (0.5, 0.04, 0.02, 1)
    chosen[role] = mat
    signatures[role] = node_signature(mat)
    prop = addon.APPEARANCE[role][0]
    setattr(source.verdant, prop, mat)
    applied = objects[role].data.materials[0]
    if role == 'Moss':
        check(applied != mat and 'Verdant Coverage Mask' in applied.node_tree.nodes,
              'Custom moss material retains the procedural coverage mask')
    else:
        check(applied == mat, role + ' material slot changes immediately')

check(mesh_ids == {r: o.data.as_pointer() for r, o in layers(source).items()} and
      object_ids == {r: o.as_pointer() for r, o in layers(source).items()},
      'Material swaps preserve existing generated objects and mesh datablocks')
check(all(node_signature(m) == signatures[r] for r, m in chosen.items()), 'Selected material node graphs remain unmodified')
check(source.data == source_mesh and not source.data.materials, 'Source mesh and material slots remain unchanged')

# A generated image also exercises the same native pointer callback as a datablock drop.
image = bpy.data.images.new('LiveColorTest', width=8, height=8)
image.pixels.foreach_set([component for i in range(64) for component in ((0.7, 0.2, 0.05, 1) if i % 2 else (0.05, 0.3, 0.6, 1))])
color_space = image.colorspace_settings.name
for role in ('Leaves', 'Vines', 'Moss'):
    setattr(source.verdant, addon.APPEARANCE[role][1], image)
    applied = objects[role].data.materials[0]
    check(applied != chosen[role] and applied.node_tree.nodes['Verdant Base Color Image'].image == image,
          role + ' image updates on a private material copy')
    check(node_signature(chosen[role]) == signatures[role], role + ' image override preserves the original material')
check(image.colorspace_settings.name == color_space, 'Image color space is preserved')
check(objects['Moss'].data.materials[0].node_tree.nodes['Verdant Base Color Image'].projection == 'BOX',
      'Moss without source UVs uses box projection')
check(objects['Leaves'].data.materials[0].node_tree.nodes['Verdant Base Color Image'].projection == 'FLAT',
      'Leaves use their per-leaf UV mapping')

source.verdant.leaf_texture_scale = 2.5
node = objects['Leaves'].data.materials[0].node_tree.nodes['Verdant Base Color Image']
mapping = node.inputs[0].links[0].from_node
check(mapping.inputs['Scale'].default_value == 2.5, 'Texture scale updates immediately')
check(mesh_ids == {r: o.data.as_pointer() for r, o in layers(source).items()}, 'Image and scale changes do not rebuild geometry')

# Repeated appearance swaps cannot accumulate orphan wrapper materials.
count = len(bpy.data.materials)
for value in (1, 2, 3, 4, 5):
    source.verdant.moss_texture_scale = value
check(len(bpy.data.materials) == count, 'Repeated live updates clean up replaced private materials')

# File loading retains the source object even when passed explicitly to the operator.
image.filepath_raw = str(OUT / 'material-test-image.png')
image.file_format = 'PNG'
image.save()
result = bpy.ops.object.verdant_load_image(
    role='Leaves', source_name=source.name, filepath=str(OUT / 'material-test-image.png'))
check(result == {'FINISHED'} and source.verdant.leaf_image.filepath.endswith('material-test-image.png'),
      'Image file picker loads and assigns an image to the requested layer')

addon.rebuild(source, bpy.context)
objects = layers(source)
check(all(getattr(source.verdant, addon.APPEARANCE[r][0]) == m for r, m in chosen.items()),
      'Rebuild preserves selected material pointers')
check(all('Verdant Base Color Image' in objects[r].data.materials[0].node_tree.nodes for r in chosen),
      'Rebuild reapplies image overrides to every selected layer')

# Moss UVs are copied from the evaluated source, including UV seams.
uv = source.data.uv_layers.new(name='UVMap')
for item, co in zip(uv.data, saved_uvs):
    item.uv = co
source.data.calc_loop_triangles()
expected = [tuple(uv.data[i].uv) for tri in source.data.loop_triangles for i in tri.loops]
addon.rebuild(source, bpy.context)
objects = layers(source)
actual = [tuple(item.uv) for item in objects['Moss'].data.uv_layers.active.data]
check(actual == expected, 'Moss inherits source UVs including seams')
check(objects['Moss'].data.materials[0].node_tree.nodes['Verdant Base Color Image'].projection == 'FLAT',
      'Moss uses source UVs when they are available')

bpy.ops.wm.save_as_mainfile(filepath=str(OUT / 'live-materials.blend'))
bpy.ops.wm.open_mainfile(filepath=str(OUT / 'live-materials.blend'))
source = bpy.data.objects['LiveMaterialSource']
objects = layers(source)
check(source.verdant.leaf_material.name == 'User_Leaves' and source.verdant.moss_image.name == 'LiveColorTest',
      'Custom material and image choices survive save and reload')
source.verdant.leaf_image = None
check(objects['Leaves'].data.materials[0] == source.verdant.leaf_material,
      'Clearing an image restores the selected original material')
bpy.context.view_layer.objects.active = source
bpy.ops.object.verdant_reset_appearance(role='Leaves')
check(source.verdant.leaf_material is None and source.verdant.leaf_image is None and
      objects['Leaves'].data.materials[0].get('verdant_generated'),
      'Reset button restores the procedural default')

# Empty layers can be styled before they are enabled.
source.verdant.enabled = False
source.verdant.leaf_material = bpy.data.materials['User_Leaves']
source.verdant.enabled = True
check(layers(source)['Leaves'].data.materials[0] == bpy.data.materials['User_Leaves'],
      'Material choices apply when overgrowth is re-enabled')
source.verdant.enabled = False
check(all(bpy.data.materials.get('User_' + r) is not None for r in ('Leaves', 'Vines', 'Moss')),
      'Removing overgrowth preserves all user materials')

report = {'blender': bpy.app.version_string, 'version': addon.bl_info['version'],
          'checks_passed': len(checks), 'checks': checks, 'native_drag_gesture_tested': False}
(OUT / 'material-report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
print('VERDANT_MATERIAL_RESULT=' + json.dumps(report))
