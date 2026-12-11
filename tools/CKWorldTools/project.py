"""Repeatable terrain build; workers never write into the game's Data directory."""
from pathlib import Path
import argparse, json, subprocess, sys, time, uuid
import worldspace

ROOT = Path(__file__).resolve().parent


def build(path, log=print, cancelled=lambda: False):
    path = Path(path).resolve()
    project_digest = worldspace.digest(path)
    recipe = json.loads(path.read_text(encoding='utf-8'))
    name = worldspace.identifier(recipe['id'])
    output = ROOT/'projects'/name/'builds'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    output.mkdir(parents=True)
    manifest = None;capture = None
    if recipe.get('terrain_mode', 'mesh') == 'mesh':
        resolved = dict(recipe)
        # Resolve paths before writing the build's immutable recipe snapshot.
        resolved['base'] = dict(recipe['base'])
        for key in ('path', 'heightmap'):
            if resolved['base'].get(key):
                resolved['base'][key] = str((path.parent/resolved['base'][key]).resolve())
        resolved['modifiers'] = [dict(m) for m in recipe.get('modifiers', [])]
        for modifier in resolved['modifiers']:
            if modifier.get('heightmap'):
                modifier['heightmap'] = str((path.parent/modifier['heightmap']).resolve())
        blend = recipe.get('landscape_blend', {})
        if blend.get('enabled'):
            units = float(recipe.get('units_per_meter', 70))
            origin = recipe.get('origin_game_units', [0, 0, 0])
            size = resolved['base'].get('size_m')
            if not size or resolved['base'].get('kind') == 'mesh':
                raise ValueError('Automatic LAND capture requires a rectangular grid/heightmap base. Use a captured heightmap modifier for imported meshes.')
            log('Capturing existing LAND heights for the outer boundary...')
            capture = worldspace.export_landscape((path.parent/blend['source']).resolve(), blend['world'], origin[:2],
                [v*units for v in size], output/'landscape-target.png')
            resolved['modifiers'].append({'kind':'boundary_blend', 'target':'heightmap',
                'heightmap':capture['image'], 'width_m':float(blend.get('width_m', 3)),
                'height_range_m':[(h-origin[2])/units for h in capture['height_range_game_units']]})
        snapshot = output/'resolved-recipe.json'
        snapshot.write_text(json.dumps(resolved, indent=2), encoding='utf-8')
        config = json.loads((ROOT.parent/'FalloutAnimationPipeline/config.json').read_text())
        command = [config['blender'], '--background', '--factory-startup', '--python-exit-code', '1',
            '--python', str(ROOT/'blender_terrain.py'), '--', '--recipe', str(snapshot), '--output', str(output/'geometry')]
        log('Building mesh sections and collision in Blender...')
        # A file avoids a full pipe blocking cancellation while Blender is busy.
        with (output/'blender.log').open('w', encoding='utf-8') as stream:
            process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            while process.poll() is None:
                if cancelled():
                    process.terminate(); process.wait()
                    raise RuntimeError('Build cancelled. Diagnostic output retained at '+str(output))
                time.sleep(.2)
        if process.returncode:
            raise RuntimeError('Blender build failed. Read '+str(output/'blender.log'))
        manifest = output/'geometry/terrain-manifest.json'
    if cancelled():
        raise RuntimeError('Build cancelled before staging')
    log('Writing and reading back the Creation Kit plugin...')
    if worldspace.digest(path)!=project_digest:
        raise ValueError('Project settings changed during the build. Build again with the saved settings.')
    plan = worldspace.create(path, manifest)
    if capture:plan.setdefault('inputs',{})[capture['source']]=capture['source_sha256']
    plan['build_directory'] = str(output)
    if manifest:
        plan['manifest'] = str(manifest)
        plan['source_blend'] = json.loads(manifest.read_text())['source_blend']
    Path(plan['plan']).write_text(json.dumps(plan, indent=2), encoding='utf-8')
    (ROOT/'projects'/name/'latest-stage.json').write_text(json.dumps(plan, indent=2), encoding='utf-8')
    log('Ready to publish: '+plan['plugin'])
    return plan


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('project', type=Path)
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    plan = build(args.project)
    print(json.dumps(worldspace.publish(plan['plan']) if args.publish else plan, indent=2))
