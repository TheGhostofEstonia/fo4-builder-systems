"""Focused integration regressions; fake game roots, no Blender or live Data."""
import copy
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]

import installation
import object_project
import rail_consequences
import route_plan as rp
import train_runtime as tr
import train_scenery
import test_network_project as network_fixtures
import test_route_plan as plan_fixtures
import test_train_runtime as runtime_fixtures
from game_test.plugin_records import Record, group, packed, records, sub, zstr
from object_route import Route
from rail_network import Network


def write_project(project, output, config, **manifest_changes):
    project.write_text(json.dumps(config), encoding='utf-8')
    path = output / 'object-manifest.json'
    manifest = json.loads(path.read_text(encoding='utf-8'))
    manifest.update(config_sha256=installation.digest(project), **manifest_changes)
    path.write_text(json.dumps(manifest), encoding='utf-8')
    return manifest


def compiler_stub(source, folder):
    target = folder / (source.stem + '.pex')
    target.write_bytes(b'compiled regression fixture')
    return target


class NetworkPreflightTests(unittest.TestCase):
    def test_network_refuses_enabled_empty_single_route_settings(self):
        for key, value in [('navmesh', {}), ('scenery', {}), ('commuters', {}), ('ground', {}), ('sounds', {}), ('leg_sequences', True)]:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as tmp:
                data, project, output = network_fixtures.NetworkStageTests().fixture(tmp)
                config = json.loads(project.read_text(encoding='utf-8'))
                config[key] = value
                write_project(project, output, config)
                with patch.object(object_project, 'GAME', data.parent), self.assertRaisesRegex(ValueError, 'does not support.*' + key):
                    object_project.stage(project, data / 'Parent.esp', 'FAPTestCell', 'Unsupported')
                self.assertFalse((output / 'FAPObj_Unsupported.esp').exists())

    def test_preflight_parses_without_scheduling_guessed_train_extents(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, project, output = network_fixtures.NetworkStageTests().fixture(tmp)
            fixture_config = json.loads(project.read_text(encoding='utf-8'))
            config = {key: fixture_config[key] for key in ('source', 'output', 'network')}
            config['network'].update(cycle_s=79.8, clearance_s=2)
            write_project(project, output, config)
            # This network is feasible for the measured short train, but not for
            # route_for_config's default 6 m front/rear guesses.
            Network(config['network'], config).schedule(4, 4)
            with self.assertRaisesRegex(ValueError, 'conflict-free'):
                Network(config['network'], config).schedule(6, 6)
            with patch.object(Network, 'schedule', side_effect=AssertionError('Preflight must only parse')) as schedule:
                loaded = object_project.project_config(project)
            schedule.assert_not_called()
            self.assertEqual(loaded['network'], config['network'])

    def test_one_generic_graph_service_stages_through_object_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, project, output = network_fixtures.NetworkStageTests().fixture(tmp)
            config = json.loads(project.read_text(encoding='utf-8'))
            config['network']['services'] = config['network']['services'][:1]
            network = Network(config['network'], config).schedule(4, 4)
            built = network.report()
            built['service_configs'] = [network.service_config(0)]
            built['station_bindings'] = [
                {'service': 0, 'station': i, 'global_station': i}
                for i in range(len(network.services[0]['route'].stations))
            ]
            write_project(project, output, config, network=built)
            with patch.object(object_project, 'GAME', data.parent), patch('production_authoring.compile_script', compiler_stub):
                plan = object_project.stage(project, data / 'Parent.esp', 'FAPTestCell', 'SingleGraph')
            body = list(records(plan['plugin']))
            acti = next(r for r in body if r.signature == b'ACTI')
            self.assertEqual(tr.decode_vmad(dict(acti.subs())[b'VMAD']), [('FAPNetwork_SingleGraph', [])])
            self.assertEqual(plan['network']['services'], ['East'])
            self.assertEqual(len(plan['network']['markers']), 2)
            self.assertEqual([s['name'] for s in plan['scripts']], ['FAPNetwork_SingleGraph'])
            self.assertFalse(any('Board' in r.editor_id or r.signature in (b'NPC_', b'ACHR') for r in body))
            self.assertFalse((data / 'FAPObj_SingleGraph.esp').exists())


class LegAndNavmeshStagingTests(unittest.TestCase):
    def test_forty_stop_leg_stage_skips_disabled_cyclic_sound_features(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, project, output, _ = runtime_fixtures.StagingTests().fixture(Path(tmp))
            config = {'source': 'source.blend', 'output': 'output', 'radius_m': 100,
                      'stations_m': [i * 15 for i in range(40)], 'speed_m_s': 8,
                      'fps': 10, 'leg_sequences': True,
                      'station_names': [f'Stop {i + 1}' for i in range(40)]}
            route = Route(config)
            runtime = tr.settings(config, route)
            places = tr.platforms(route, {}, 70)
            with self.assertRaisesRegex(ValueError, '160 events'):
                tr.features(runtime, config, route, {}, places, [20] * 40)
            write_project(project, output, config, leg_sequences=rail_consequences.segments(route))
            with patch.object(object_project, 'GAME', data.parent), patch('production_authoring.compile_script', compiler_stub), \
                    patch.object(tr, 'features', side_effect=AssertionError('Cyclic features are disabled')) as features:
                plan = object_project.stage(project, data / 'Parent.esp', 'FAPTestCell', 'FortyStops')
            features.assert_not_called()
            body = list(records(plan['plugin']))
            actis = [r for r in body if r.signature == b'ACTI']
            moving = next(r for r in actis if r.editor_id == 'FortyStopsObject')
            self.assertEqual(tr.decode_vmad(dict(moving.subs())[b'VMAD']), [('FAPRailLegs_FortyStops', [])])
            boards = [r for r in actis if 'Board' in r.editor_id]
            self.assertEqual(len(boards), 40)
            self.assertTrue(all(tr.decode_vmad(dict(r.subs())[b'VMAD']) == [] for r in boards))
            self.assertEqual([s['name'] for s in plan['scripts']], ['FAPRailLegs_FortyStops'])
            self.assertEqual((plan['train']['sound_events'], plan['train']['sounds'], plan['train']['speakers']), (0, {}, []))
            self.assertEqual(struct.unpack('<fII', dict(body[0].subs())[b'HEDR'])[1], len(body) - 1)

    def test_generated_navmesh_rejects_nonzero_fallout4_master_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, project, output, _ = runtime_fixtures.StagingTests().fixture(Path(tmp))
            config = json.loads(project.read_text(encoding='utf-8'))
            config['navmesh'] = {}
            write_project(project, output, config)
            fields = sub('HEDR', struct.pack('<fII', 1, 1, 0x801))
            for name in ('Other.esm', 'Fallout4.esm'):
                fields += sub('MAST', zstr(name)) + sub('DATA', bytes(8))
            cell = Record(b'CELL', 0x02000800, 0, sub('EDID', zstr('FAPTestCell')) + sub('DATA', struct.pack('<H', 1)))
            (data / 'Parent.esp').write_bytes(packed(Record(b'TES4', 0, 0, fields)) + group(b'CELL', 0, packed(cell)))
            with patch.object(object_project, 'GAME', data.parent), \
                    patch('navmesh.records_for_meshes', side_effect=AssertionError('Unsafe NAVI writer reached')) as writer, \
                    self.assertRaisesRegex(ValueError, 'Fallout4.esm as the first master'):
                object_project.stage(project, data / 'Parent.esp', 'FAPTestCell', 'WrongMaster')
            writer.assert_not_called()
            self.assertFalse((output / 'FAPObj_WrongMaster.esp').exists())


class SceneryOptionTests(unittest.TestCase):
    def test_empty_scenery_settings_are_enabled_and_preserved(self):
        plan = plan_fixtures.rect_plan()
        plan['options']['scenery'] = {}
        self.assertEqual(rp.to_project(plan, 'Rect.routeplan.json')['scenery'], {})
        with patch.object(rp, 'placement_conflicts', return_value=[]):
            self.assertFalse([p for p in rp.validate(plan, operations=False) if p['severity'] == 'error' and p.get('where') == 'options.scenery'])
        plan['options']['platforms'] = False
        with patch.object(rp, 'placement_conflicts', return_value=[]):
            self.assertTrue(any('Station scenery needs platforms' in p['message'] for p in rp.validate(plan, operations=False)))

    def test_absent_optional_overrides_preserve_nested_choices(self):
        cases = [
            ({'scenery': {'supports': True}, 'scenery_fences': True}, {'supports': True, 'fences': True}),
            ({'scenery': {'fences': True, 'supports': True}, 'scenery_supports': False}, {'fences': True, 'supports': False}),
            ({'scenery': {'fences': True}, 'scenery_supports': True}, {'fences': True, 'supports': True}),
        ]
        for options, expected in cases:
            with self.subTest(options=options):
                original = copy.deepcopy(options)
                plan = plan_fixtures.rect_plan()
                plan['options'].update(options)
                self.assertEqual(rp.to_project(plan, 'Rect.routeplan.json')['scenery'], expected)
                self.assertEqual(options, original)

    def test_supports_only_needs_track_and_ground_but_no_platforms(self):
        plan = plan_fixtures.rect_plan()
        plan['points'] = [[x, y, 5] for x, y, _ in plan['points']]
        plan['options'].update(platforms=False, scenery={
            'shelters': False, 'benches': False, 'lamps': False,
            'signs': False, 'fences': False, 'supports': True})
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'source.blend'
            source.write_bytes(b'blend')
            plan['train']['source'] = str(source)
            with patch.object(rp, 'placement_conflicts', return_value=[]):
                problems = rp.validate(plan, operations=False)
            self.assertFalse([p for p in problems if p['severity'] == 'error'], problems)
            config = rp.to_project(plan, Path(tmp) / 'Rect.routeplan.json')
            manifest = {'platforms': [], 'track_model': 'Track.nif', 'track': {'settings': {
                'rail_height_m': .15, 'sleeper_height_m': .15, 'sleeper_length_m': 2.6}}}
            ground = {'tiles': [(0, 0, 0)], 'size_units': 100000, 'top_units': 0}
            scenery = train_scenery.layout(config, manifest, ground=ground)
            self.assertTrue(scenery)
            self.assertTrue(all(item['role'] == 'support' for item in scenery))
            for option, message in (('ground', 'explicit ground floor'), ('track', 'built track')):
                invalid = copy.deepcopy(plan)
                invalid['options'][option] = False
                with patch.object(rp, 'placement_conflicts', return_value=[]):
                    problems = rp.validate(invalid, operations=False)
                self.assertTrue(any(message in p['message'] for p in problems), problems)


if __name__ == '__main__':
    unittest.main()
