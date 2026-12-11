bl_info = {
    'name': 'Texture Workshop', 'author': 'Taavi / Codex', 'version': (2, 16, 0),
    'blender': (5, 0, 0), 'location': '3D View > Sidebar > Texture Lab',
    'description': 'Editable trim atlases, PBR baking, per-object map controls, vertex blends, folder libraries and decals',
    'category': 'Material',
}

def register():
    from . import bake_jobs
    bake_jobs.register()
    from . import ui, blending, atlas_ui, stencils, layers, glow_export, fo4_ui, surface_detail, uv_audit, paint_uv, mask_memory, map_controls
    ui.register()
    map_controls.register()
    paint_uv.register()
    blending.register()
    atlas_ui.register()
    stencils.register()
    layers.register()
    glow_export.register()
    fo4_ui.register()
    surface_detail.register()
    uv_audit.register()
    mask_memory.register()

def unregister():
    from . import bake_jobs
    bake_jobs.unregister()
    from . import ui, blending, atlas_ui, stencils, layers, glow_export, fo4_ui, surface_detail, uv_audit, paint_uv, mask_memory, map_controls
    mask_memory.unregister()
    uv_audit.unregister()
    surface_detail.unregister()
    fo4_ui.unregister()
    glow_export.unregister()
    layers.unregister()
    stencils.unregister()
    atlas_ui.unregister()
    blending.unregister()
    paint_uv.unregister()
    map_controls.unregister()
    ui.unregister()
