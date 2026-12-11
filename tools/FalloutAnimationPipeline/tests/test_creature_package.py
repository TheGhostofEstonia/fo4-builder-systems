"""Typed creature model dependencies must never interpret FormIDs as strings."""
from pathlib import Path
import json
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import asset_package as package
from game_test.plugin_records import Record,sub,packed,zstr

def record(signature,fields):return Record(signature,0x01000800,0,b''.join(sub(k,v) for k,v in fields))

class TypedCreatureDependencies(unittest.TestCase):
    def test_armor_and_addon_formids_are_not_text(self):
        form=bytes.fromhex('12d80100')
        armor=record(b'ARMO',[(b'MODL',form),(b'MOD2',zstr(r'Creatures\World.nif'))])
        addon=record(b'ARMA',[(b'MODL',form),(b'MOD2',zstr(r'Creatures\Male.nif')),(b'MOD3',zstr(r'Creatures\Female.nif')),(b'MOD4',zstr(r'Creatures\Hands.nif')),(b'MOD5',zstr(r'Creatures\FemaleHands.nif'))])
        self.assertEqual(package.record_references(armor),{'Meshes/Creatures/World.nif'})
        self.assertEqual(package.record_references(addon),{'Meshes/Creatures/'+n+'.nif' for n in ('Male','Female','Hands','FemaleHands')})
        # Four printable FormID bytes must not become a guessed mesh dependency.
        self.assertEqual(package.record_references(record(b'ARMO',[(b'MODL',b'ABC\0')])),set())

    def test_race_body_project_context_and_skeletons(self):
        race=record(b'RACE',[(b'MODL',zstr(r'Actors\Character\UpperBodyHumanMale.egt')),
            (b'ANAM',zstr(r'Actors\Custom\Skeleton.nif')),(b'NAM3',b''),
            (b'MODL',zstr(r'Actors\Custom\CreatureProject.hkx')),(b'MODL',zstr(r'Actors\Custom\FemaleProject.hkx')),
            (b'NAM4',b''),(b'MODL',b'\x12\xd8\x01\0')])
        self.assertEqual(package.record_references(race),{'Meshes/Actors/Custom/Skeleton.nif','Meshes/Actors/Custom/CreatureProject.hkx','Meshes/Actors/Custom/FemaleProject.hkx'})

    def test_known_malformed_or_unsafe_fields_refused(self):
        cases=[record(b'ARMO',[(b'MODL',b'not a FormID')]),record(b'ARMA',[(b'MOD2',b'\xff.nif\0')]),
            record(b'ARMA',[(b'MOD3',zstr('../escape.nif'))]),record(b'RACE',[(b'NAM3',b''),(b'MODL',zstr('Wrong.nif'))]),
            record(b'RACE',[(b'ANAM',b'NoTerminator.nif')])]
        for item in cases:
            with self.subTest(item=item),self.assertRaises(ValueError):package.record_references(item)

    def test_generic_binary_fields_are_not_decoded(self):
        self.assertEqual(package.record_references(record(b'UNKN',[(b'MODL',b'\x12\xd8\x01\0')])),set())
        self.assertEqual(package.record_references(record(b'STAT',[(b'MODL',zstr('Meshes/Custom/Cube.nif'))])),{'Meshes/Custom/Cube.nif'})

    def test_stage_closes_typed_creature_assets(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'Data';data.mkdir()
            plugin=data/'Creature.esp';plugin.write_bytes(packed(record(b'TES4',[(b'MAST',zstr('Fallout4.esm'))]))+
                packed(record(b'ARMO',[(b'MODL',bytes.fromhex('12d80100'))]))+
                packed(record(b'ARMA',[(b'MODL',bytes.fromhex('10d80100')),(b'MOD2',zstr(r'Actors\Creature\Body.nif'))]))+
                packed(record(b'RACE',[(b'ANAM',zstr(r'Actors\Creature\Skeleton.nif')),(b'NAM3',b''),(b'MODL',zstr(r'Actors\Creature\Project.hkx')),(b'NAM4',b'')])))
            names=['Creature.esp','Meshes/Actors/Creature/Body.nif','Meshes/Actors/Creature/Skeleton.nif','Meshes/Actors/Creature/Project.hkx']
            for name in names[1:]:path=data/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'fixture')
            spec=root/'package-spec.json';spec.write_text(json.dumps({'data_root':'Data','files':names,'external_dependencies':['Fallout4.esm']}))
            result=package.stage(spec,root/'package');self.assertTrue(Path(result['archive']).is_file());self.assertEqual(len(result['files']),4)
            self.assertEqual(package.references(plugin),{'Fallout4.esm',*names[1:]})

    def test_extra_resource_formats_and_prefixes(self):
        for extension in ('.tri','.wav','.xwm','.fuz','.lip','.ssf'):
            self.assertEqual(package.relative('Custom/Asset'+extension).suffix,extension)
        with tempfile.TemporaryDirectory() as folder:
            asset=Path(folder)/'body.nif';asset.write_bytes(b'Meshes/Creature/Face.tri\0Sound/FX/Creature/Step.wav\0Sound/Voice/Creature/Line.fuz\0Music/Creature/Theme.xwm\0')
            self.assertEqual(package.references(asset),{'Meshes/Creature/Face.tri','Sound/FX/Creature/Step.wav','Sound/Voice/Creature/Line.fuz','Music/Creature/Theme.xwm'})
        with self.assertRaises(ValueError):package.relative('Scripts/Run.exe')

    def test_length_prefixed_nif_segment_file_is_a_dependency(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'skin.nif';name=b'meshes\\Actors\\Molerat\\CharacterAssets\\Molerat.ssf'
            for prefix in (struct.pack('<H',len(name)),struct.pack('<I',len(name))):
                path.write_bytes(b'\0'*8+prefix+name+b'NEXT')
                self.assertEqual(package.references(path),{name.decode().replace('\\','/')})

    def test_missing_dependencies_checks_gnrl_dx10_and_loose(self):
        def ba2(path,version,kind,names):
            table=b''.join(struct.pack('<H',len(name.encode()))+name.encode() for name in names)
            path.write_bytes(struct.pack('<4sI4sIQ',b'BTDX',version,kind,len(names),24)+table)
        with tempfile.TemporaryDirectory() as folder:
            data=Path(folder);(data/'Meshes').mkdir();(data/'Meshes/Loose.nif').write_bytes(b'nif')
            ba2(data/'General.ba2',8,b'GNRL',[r'Meshes\Actors\Creature\Body.nif'])
            ba2(data/'Textures.ba2',7,b'DX10',[r'textures\actors\creature\body_d.dds'])
            ba2(data/'Legacy.ba2',1,b'GNRL',[r'Sound\FX\Creature\Step.wav'])
            requested=['Meshes/Loose.nif','Meshes/Actors/Creature/Body.nif','Textures/Actors/Creature/Body_D.dds','Sound/FX/Creature/Step.wav','Meshes/Missing.nif']
            self.assertEqual(package.missing_dependencies(requested,data),['Meshes/Missing.nif'])

    def test_invalid_archive_never_supplies_a_found_name(self):
        with tempfile.TemporaryDirectory() as folder:
            data=Path(folder);name=b'Meshes/Creature/Body.nif';good=struct.pack('<H',len(name))+name
            # A later malformed entry invalidates the entire lookup, including an earlier matching name.
            (data/'Broken.ba2').write_bytes(struct.pack('<4sI4sIQ',b'BTDX',8,b'GNRL',2,24)+good+b'\x03\x00\xffaa')
            self.assertEqual(package.missing_dependencies([name.decode()],data),[name.decode()])
            (data/'Broken.ba2').write_bytes(struct.pack('<4sI4sIQ',b'BTDX',7,b'DX10',1,999999)+good)
            self.assertEqual(package.missing_dependencies([name.decode()],data),[name.decode()])
            with self.assertRaises(ValueError):package.missing_dependencies(['../escape.nif'],data)

    def test_subset_update_retains_untouched_ownership_and_protects_edited_esp(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);data=root/'stage';data.mkdir();game=root/'game';stable=root/'installation-package.json'
            plugin=data/'Creature.esp';mesh=data/'Body.nif'
            def stage(version,assets_only=False):
                plugin.write_bytes(packed(record(b'TES4',[(b'CNAM',zstr('version'+str(version)))])))
                mesh.write_bytes(('mesh'+str(version)).encode())
                spec=root/('spec'+str(version)+'.json');spec.write_text(json.dumps({'data_root':'stage','files':['Body.nif'] if assets_only else ['Creature.esp','Body.nif']}))
                report=package.stage(spec,root/('package'+str(version)));stable.write_text(json.dumps(report));return report
            with patch('test_session.running_games',return_value=[]):
                stage(1);package.install(stable,game);installed_plugin=game/'Data/Creature.esp';first=installed_plugin.read_bytes()
                stage(2,assets_only=True);package.install(stable,game)
                self.assertEqual(installed_plugin.read_bytes(),first);self.assertEqual((game/'Data/Body.nif').read_bytes(),b'mesh2')
                stage(3);package.install(stable,game)
                self.assertEqual(installed_plugin.read_bytes(),plugin.read_bytes());self.assertEqual((game/'Data/Body.nif').read_bytes(),b'mesh3')
                installed_plugin.write_bytes(b'Native CK authored record edits');edited=installed_plugin.read_bytes()
                stage(4,assets_only=True);package.install(stable,game)
                self.assertEqual(installed_plugin.read_bytes(),edited);self.assertEqual((game/'Data/Body.nif').read_bytes(),b'mesh4')
                stage(5)
                with self.assertRaisesRegex(ValueError,'Unowned or edited'):package.install(stable,game)
                self.assertEqual(installed_plugin.read_bytes(),edited);self.assertEqual((game/'Data/Body.nif').read_bytes(),b'mesh4')

if __name__=='__main__':unittest.main()
