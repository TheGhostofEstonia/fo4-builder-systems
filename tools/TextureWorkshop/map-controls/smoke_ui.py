"""Operators, panel draw and register cycle for map controls (headless)."""
import sys, bpy
import texture_workshop
from texture_workshop import map_controls as mc, core

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(('PASS ' if cond else 'FAIL ') + name, flush=True)

texture_workshop.register(); texture_workshop.unregister(); texture_workshop.register()
check('register / unregister / register', hasattr(bpy.types.Object, 'tw_map_controls'))

bpy.ops.mesh.primitive_cube_add(); obj = bpy.context.object
mat = bpy.data.materials.new('Cube'); mat.use_nodes = True; obj.data.materials.append(mat)
check('add presets operator', bpy.ops.tw.add_control_materials() == {'FINISHED'} and len(mc.control_materials()) == len(mc.PRESETS))
bpy.context.scene.tw_control_material = bpy.data.materials[mc.CONTROL_PREFIX + 'Red neon']
check('apply operator', bpy.ops.tw.apply_control_material() == {'FINISHED'} and obj.tw_map_controls.glow_enabled and mc.status(obj) == (1, 1))
check('save operator', bpy.ops.tw.save_control_material(name='Mine') == {'FINISHED'}
      and bpy.context.scene.tw_control_material.name == mc.CONTROL_PREFIX + 'Mine')
check('refresh operator', bpy.ops.tw.refresh_map_controls() == {'FINISHED'})
check('remove operator', bpy.ops.tw.remove_map_controls() == {'FINISHED'} and not mc.enabled(obj)
      and not any(n.get('tw_map_controls') for n in mat.node_tree.nodes)
      and not mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].is_linked)

class Layout:
    """Records draw calls; every prop must exist on its data."""
    def __init__(self): self.active = self.alert = True
    def __getattr__(self, name): return lambda *a, **k: Layout()
    def prop(self, data, name, **k):
        if not hasattr(data, name) and name not in getattr(data, 'bl_rna').properties:
            raise AttributeError(name)
        return Layout()
class Panel: pass
panel = Panel(); panel.layout = Layout()
obj.tw_map_controls.normal_enabled = True
try:
    mc.TW_PT_MapControls.draw(panel, bpy.context); check('panel draws', True)
except Exception as error:
    check('panel draws: ' + repr(error), False)
sys.exit(0 if ok else 1)
