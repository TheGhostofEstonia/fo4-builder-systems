import argparse
import json
from pathlib import Path
import time
import uuid
from . import ROOT


def main():
    parser = argparse.ArgumentParser(description='CK World Tools Lighting Lab')
    sub = parser.add_subparsers(dest='command')
    scan = sub.add_parser('audit', help='Read-only winning-record and asset audit')
    scan.add_argument('cell', help='CELL editor ID or owner-plugin|local-ID')
    scan.add_argument('--output', type=Path)
    scan.add_argument('--no-assets', action='store_true')
    diagnostic = sub.add_parser('diagnostics', help='Visual coverage and brightness provenance from a saved audit')
    diagnostic.add_argument('report', type=Path)
    diagnostic.add_argument('--output', type=Path)
    diagnostic.add_argument('--height', type=float, default=0)
    diagnostic.add_argument('--point', type=float, nargs=3)
    sub.add_parser('stage', help='Build the isolated test room without installing it')
    room = sub.add_parser('room', help='Create, stage or publish a fixture/room project')
    room.add_argument('action', choices=('new', 'stage', 'publish'))
    room.add_argument('path', type=Path)
    room.add_argument('--id', default='CKWRoomDemo')
    probe = sub.add_parser('probe', help='Stage or publish a Blender radiance bake for one interior CELL')
    probe.add_argument('action', choices=('bake', 'stage', 'publish'))
    probe.add_argument('path', type=Path, help='Bake JSON for stage; plan.json for publish')
    probe.add_argument('--cell', help='Portable CELL key: 0xLocalID~Plugin.esp')
    probe.add_argument('--scale', type=float, default=1)
    probe.add_argument('--origin', type=float, nargs=3)
    probe.add_argument('--resolution', type=int, default=64)
    probe.add_argument('--samples', type=int, default=64)
    material = sub.add_parser('material', help='Inspect, export, stage or publish a checked FO4 material roundtrip')
    material.add_argument('action', choices=('inspect', 'export', 'stage', 'publish'))
    material.add_argument('path', type=Path)
    reflection = sub.add_parser('reflection', help='Bake, inspect, stage or publish a native material reflection environment')
    reflection.add_argument('action', choices=('bake', 'inspect', 'stage', 'publish'))
    reflection.add_argument('path', type=Path)
    reflection.add_argument('--origin', type=float, nargs=3)
    reflection.add_argument('--samples', type=int, default=64)
    build = sub.add_parser('build-assets', help='Build changed LOD/probe assets from a dependency project')
    build.add_argument('project', type=Path)
    measurement = sub.add_parser('measure', help='Read the local running game profiler, HDR texel or effect budget')
    measurement.add_argument('kind', choices=('profiler', 'pixel', 'budget'))
    measurement.add_argument('--x', type=int)
    measurement.add_argument('--y', type=int)
    measurement.add_argument('--pass-name')
    measurement.add_argument('--milliseconds', type=float)
    publish = sub.add_parser('publish', help='Publish a checked, staged test room with rollback receipt')
    publish.add_argument('plan', type=Path)
    capture = sub.add_parser('capture', help='Capture the current fixed view using PresentMon')
    capture.add_argument('label')
    capture.add_argument('--presentmon', type=Path, required=True)
    capture.add_argument('--seconds', type=int, default=30)
    capture.add_argument('--view', choices=('wide', 'materials', 'shadow'), default='wide')
    capture.add_argument('--cache-state', choices=('warm', 'cold'), default='warm')
    capture.add_argument('--elevate', action='store_true', help='Request Windows consent for the trace process only')
    capture.add_argument('--delay', type=int, default=5, help='Settling time after trace consent, before recording')
    compare = sub.add_parser('compare')
    compare.add_argument('before', type=Path)
    compare.add_argument('after', type=Path)
    renderer = sub.add_parser('renderer', help='Stage or install the reviewed official renderer packages')
    renderer.add_argument('action', choices=('stage', 'install', 'renderdoc'))
    renderer.add_argument('path', type=Path, help='Package directory for stage; plan.json for install')
    renderer.add_argument('--preset', choices=('diagnostics', 'lighting'), default='diagnostics')
    revert = sub.add_parser('rollback', help='Revert a Lighting Lab installation without overwriting later edits')
    revert.add_argument('receipt', type=Path)
    args = parser.parse_args()
    if args.command == 'audit':
        from .audit import audit
        output = args.output or ROOT / 'runs' / ('audit-' + time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])
        report = audit(args.cell, output, assets=not args.no_assets)
        (ROOT / 'latest-report.json').write_text(json.dumps({'path': str((output / 'report.html').resolve())}))
        result = {'report': str(output / 'report.html'), 'cell': report['cell'], 'lights': len(report['lights']),
                  'findings': len(report['findings']) + len(report.get('assets', {}).get('findings', []))}
    elif args.command == 'diagnostics':
        from .diagnostics import write_diagnostics, inspect_point
        report = json.loads(args.report.read_text(encoding='utf-8-sig'))
        output = args.output or args.report.parent
        result = {'view': str(write_diagnostics(report, output, args.height))}
        if args.point:
            result['inspection'] = inspect_point(report, args.point)
    elif args.command == 'stage':
        from .fixture import stage
        plan = stage()
        result = {'plan': str(Path(plan['build']) / 'plan.json'), 'files': len(plan['files'])}
    elif args.command == 'room':
        from .authoring import RoomProject, default_project, stage_project, publish_project
        if args.action == 'new':
            if args.path.exists():
                raise ValueError('Project already exists; choose another path')
            RoomProject(default_project(args.id)).save(args.path)
            result = {'project': str(args.path)}
        elif args.action == 'stage':
            plan = stage_project(args.path)
            result = {'plan': str(Path(plan['build'])/'plan.json'), 'coc': plan['coc']}
        else:
            result = publish_project(args.path)
    elif args.command == 'probe':
        from .probe_profiles import stage, publish
        if args.action == 'bake':
            from .probes import bake_scene
            if args.origin is None:
                parser.error('probe bake needs --origin X Y Z in Blender world units')
            result = {'bake': str(bake_scene(args.path, args.origin, args.resolution, args.samples))}
        elif args.action == 'stage':
            if not args.cell:
                parser.error('probe stage needs --cell 0xLocalID~Plugin.esp')
            result = {'plan': str(stage(args.path, args.cell, args.scale))}
        else:
            result = publish(args.path)
    elif args.command == 'material':
        if args.action == 'inspect':
            from .material_files import inspect_material
            result = inspect_material(args.path)
        elif args.action == 'export':
            from .material_export import export_source
            result = {'export': str(export_source(args.path))}
        elif args.action == 'stage':
            from .material_roundtrip import stage
            result = {'plan': str(stage(args.path))}
        else:
            from .material_roundtrip import publish
            result = publish(args.path)
    elif args.command == 'reflection':
        from .reflection_authoring import bake, inspect_reflective_material, stage, publish
        if args.action == 'bake':
            if args.origin is None:
                parser.error('reflection bake needs --origin X Y Z in Blender source units')
            result = {'probe': str(bake(args.path, args.origin, args.samples))}
        elif args.action == 'inspect':
            result = inspect_reflective_material(args.path)
        elif args.action == 'stage':
            result = {'plan': str(stage(args.path))}
        else:
            result = publish(args.path)
    elif args.command == 'build-assets':
        from .build_incremental import run
        result = run(args.project)
    elif args.command == 'measure':
        from .runtime import measure
        if args.kind == 'pixel':
            if args.x is None or args.y is None:
                parser.error('measure pixel needs --x and --y render-target coordinates')
            result = measure('pixel', x=args.x, y=args.y)
        elif args.kind == 'budget':
            if not args.pass_name or args.milliseconds is None:
                parser.error('measure budget needs --pass-name and --milliseconds')
            result = measure('budget', name=args.pass_name, milliseconds=args.milliseconds)
        else:
            result = measure('profiler')
    elif args.command == 'publish':
        from .fixture import publish
        result = publish(args.plan)
    elif args.command == 'capture':
        from .capture import capture
        result = capture(args.label, args.presentmon, args.seconds, cache_state=args.cache_state, view=args.view,
                         elevate=args.elevate, delay=args.delay)
    elif args.command == 'compare':
        from .capture import compare
        result = compare(args.before, args.after)
    elif args.command == 'renderer':
        from .renderer import stage, install, configure_renderdoc
        if args.action == 'stage':
            result = {'plan': str(stage(args.path))}
        elif args.action == 'renderdoc':
            result = configure_renderdoc(args.path)
        else:
            result = install(args.path, args.preset)
    elif args.command == 'rollback':
        from . import TOOLS
        from installation import rollback
        from .session import require_closed
        receipt = args.receipt.resolve()
        label = json.loads(receipt.read_text())['label']
        project_receipt = (receipt.name == 'receipt.json' and receipt.parent.parent.name == 'install-history'
            and any(receipt.parent.parent.parent.parent == (ROOT/folder).resolve()
                    and label == prefix+receipt.parent.parent.parent.name for folder, prefix in (
                        ('materials', 'Material roundtrip '), ('reflections', 'Authored material reflection '))))
        standard_receipt = (receipt.is_relative_to((TOOLS/'install-history').resolve())
            and (label in ('Publish Lighting Lab', 'Publish authored interior probes')
                 or label.startswith(('Community Shaders ', 'Publish authored lighting room '))))
        if not (project_receipt or standard_receipt):
            raise ValueError('Choose a Lighting Lab material, reflection, room or renderer installation receipt')
        require_closed()
        result = rollback(receipt)
    else:
        from .app import launch
        launch()
        return
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
