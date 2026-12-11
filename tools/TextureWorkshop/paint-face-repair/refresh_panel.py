import bpy
from texture_workshop import ui
panels=[c for c in ui.CLASSES if issubclass(c,bpy.types.Panel)]
for cls in reversed(panels):bpy.utils.unregister_class(cls)
for cls in panels:bpy.utils.register_class(cls)
area=bpy.context.area
def show_view():
    area.type='VIEW_3D'
bpy.app.timers.register(show_view,first_interval=.5)
