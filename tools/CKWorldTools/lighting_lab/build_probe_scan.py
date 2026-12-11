"""Read Blender's actual external-file references before incremental probe reuse."""
import json
from pathlib import Path
import sys

import bpy


def scan(source, output):
    bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False)
    if bpy.app.autoexec_fail:
        raise ValueError('Scene requires script execution; prepare a saved static scene first')
    # These can depend on caches not fully described by blend_paths. Keep the
    # first incremental backend deliberately limited to ordinary static scenes.
    unsupported = {'CLOTH', 'SOFT_BODY', 'FLUID', 'PARTICLE_SYSTEM', 'MESH_SEQUENCE_CACHE', 'NODES'}
    for obj in bpy.data.objects:
        if any(mod.type in unsupported for mod in obj.modifiers):
            raise ValueError('Incremental probe build does not support simulation/geometry-node caches')
    if any(scene.rigidbody_world for scene in bpy.data.scenes):
        raise ValueError('Incremental probe build does not support rigid-body caches')
    paths = sorted(set(bpy.utils.blend_paths(absolute=True, packed=True, local=False)))
    # The packed=True option SKIPS packed paths. Their bytes are in the .blend.
    Path(output).write_text(json.dumps({'blender_version': bpy.app.version_string,
        'external_files': paths, 'frame': bpy.context.scene.frame_current}, indent=2), encoding='utf-8')


if __name__ == '__main__':
    scan(*sys.argv[sys.argv.index('--') + 1:])
