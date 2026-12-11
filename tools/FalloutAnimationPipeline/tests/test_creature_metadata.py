"""Metadata identity/coverage and dependency resolution, with no native launch."""
from pathlib import Path
import sys
import json
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import creature_metadata as metadata
from installation import digest


class MetadataTests(unittest.TestCase):
    def test_persistent_keys_are_unique_bounded_canonical_uint64(self):
        self.assertEqual(metadata.persistent_keys(b'0.txt\n18446744073709551615.txt\n'),{'0.txt','18446744073709551615.txt'})
        self.assertEqual(metadata.persistent_keys(b'1.txt\r\n2.txt\r\n'),{'1.txt','2.txt'})
        for raw in (b'',b'01.txt\n',b'1.txt\n1.txt\n',b'18446744073709551616.txt\n',b'-1.txt\n',b'1.hkx\n',b'\xff.txt\n',b'1.txt\n'*(100001),b'1.txt\v2.txt\n',b'1.txt\f2.txt\n',b'1.txt\r2.txt\r'):
            with self.subTest(raw=raw[:25]),self.assertRaises(ValueError):metadata.persistent_keys(raw)

    def test_shared_graph_uses_its_character_root_then_actor_animation_folder(self):
        available={'actors/character/behaviors/dialoguebehavior.hkx':None,
                   'actors/fapc_ratlab/animations/walkforward.hkx':None}
        self.assertEqual(metadata._resolve('Behaviors\\DialogueBehavior.hkx','actors/character/behaviors/furniture.hkx','actors/fapc_ratlab',available),
                         'actors/character/behaviors/dialoguebehavior.hkx')
        self.assertEqual(metadata._resolve('Animations\\WalkForward.hkx','actors/shared/behaviors/core.hkx','actors/fapc_ratlab',available),
                         'actors/fapc_ratlab/animations/walkforward.hkx')
        with self.assertRaises(ValueError):metadata._resolve('C:\\walk.hkx','actors/shared/graph.hkx','actors/fapc_ratlab',available)
        with self.assertRaises(ValueError):metadata._resolve('Missing.hkx','actors/shared/graph.hkx','actors/fapc_ratlab',available)

    def test_empty_or_unbound_outputs_do_not_validate_and_conflicts_are_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);data=root/'Data';base=data/'Meshes/AnimTextData';live=root/'live'
            graph='actors/shared/behaviors/core.hkx';actor='actors/fapc_ratlab';clip=actor+'\\animations\\bite.hkx'
            linkage={'projects':[actor+'/ratproject.hkx'],'subgraphs':[graph]}
            self.assertFalse(metadata.coverage(data,actor,['animations/bite.hkx'],linkage)['complete'])
            files={'AnimationFileData/new.txt':clip.encode()+b'\n',
                'AnimationOffsets/binding.txt':b'V4\n1'+graph.replace('/','\\').encode()+b'\0'+clip[:-4].encode()+b'\0',
                'ClipGeneratorData/new.txt':b'V4\n1'+graph.replace('/','\\').encode()+b'\0BiteClip\0',
                'AnimationFileData/unrelated.txt':b'actors\\character\\animations\\idle.hkx\n'}
            for relative,raw in files.items():
                path=base/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            result=metadata.coverage(data,actor,['animations/bite.hkx'],linkage,live)
            self.assertTrue(result['complete']);self.assertTrue(result['publishable'])
            self.assertEqual(len(result['selected_files']),3)
            conflict=live/'Meshes/AnimTextData/AnimationOffsets/binding.txt';conflict.parent.mkdir(parents=True);conflict.write_bytes(b'user metadata')
            result=metadata.coverage(data,actor,['animations/bite.hkx'],linkage,live)
            self.assertTrue(result['complete']);self.assertFalse(result['publishable']);self.assertEqual(len(result['existing_conflicts']),1)
            (base/'AnimationOffsets/binding.txt').unlink()
            self.assertFalse(metadata.coverage(data,actor,['animations/bite.hkx'],linkage)['complete'])

    def test_native_loop_requires_its_exact_graph_speed_companion(self):
        with tempfile.TemporaryDirectory() as directory:
            data=Path(directory);base=data/'Meshes/AnimTextData';graph='actors/shared/behaviors/ratcore.hkx';actor='actors/fapc_ratlab'
            linkage={'projects':[actor+'/project.hkx'],'subgraphs':[graph],
                'graph_contract':{'clips':{'walkforward.hkx':[{'graph':graph,'mode':'MODE_LOOPING'}]}}}
            for name,raw in {'AnimationFileData/123.txt':b'actors\\fapc_ratlab\\animations\\walkforward.hkx\n',
                             'AnimationOffsets/123.txt':b'V4\n1actors\\shared\\behaviors\\ratcore.hkx\0\0\0\0\0'}.items():
                path=base/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            self.assertFalse(metadata.coverage(data,actor,['animations/walkforward.hkx'],linkage)['complete'])
            speed=base/'AnimationSpeedInfo/123.txt';speed.parent.mkdir();speed.write_bytes(b'OtherCore.hkb/Locomotion')
            self.assertFalse(metadata.coverage(data,actor,['animations/walkforward.hkx'],linkage)['complete'])
            speed.write_bytes(b'RatCore.hkb/Locomotion')
            result=metadata.coverage(data,actor,['animations/walkforward.hkx','animations/optional.hkx'],linkage)
            self.assertTrue(result['complete']);self.assertEqual(result['unreferenced_authored_clips'],['animations/optional.hkx'])

    def test_native_index_union_retains_generated_archive_and_loose_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);data=root/'Data';live=root/'live';output=root/'output';output.mkdir()
            relative='Meshes/AnimTextData/AnimationOffsets/PersistantSubgraphInfoAndOffsetData.txt'
            generated=data/relative;generated.parent.mkdir(parents=True);generated.write_bytes(b'100.txt\n200.txt\n')
            old=live/relative;old.parent.mkdir(parents=True);old.write_bytes(b'200.txt\n400.txt\n')
            archived=b'100.txt\n300.txt\n'
            import hashlib
            comparison={'complete':True,'archives':[{'path':'fake.ba2'}],
                'collisions':[{'archive':'fake.ba2','sha256':hashlib.sha256(archived).hexdigest()}]}
            with patch.object(metadata,'archive_collisions',return_value=comparison),patch('ba2_assets.read_asset',return_value=archived):
                result=metadata.index_publication(data,{'selected_files':{}},output,live)
            self.assertEqual(Path(result['source']).read_bytes(),b'100.txt\n200.txt\n300.txt\n400.txt\n')
            self.assertEqual(result['keys'],4);self.assertTrue(result['preserves_existing_keys']);self.assertEqual(result['source_archives'],1)
            self.assertEqual(old.read_bytes(),b'200.txt\n400.txt\n');self.assertEqual(generated.read_bytes(),b'100.txt\n200.txt\n')


class MetadataInstallTests(unittest.TestCase):
    """Exercise publication ownership after the native audit boundary succeeds."""
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.game=self.root/'game';(self.game/'Data').mkdir(parents=True);self.work=self.root/'metadata';self.work.mkdir()
        self.registry=self.root/'project/metadata-owned.json';self.path=self.work/'metadata.json';self.path.write_text('{}')
        self.report=dict(actor='actors/newanimal',work=str(self.work));self.build=dict(directory=str(self.root/'build'),inputs={});self.selected={}
        self.addCleanup(patch.stopall)
        patch.object(metadata,'game_directory',return_value=self.game).start()
        patch.object(metadata,'_checked_metadata',side_effect=lambda *args:(self.report,self.build,self.selected)).start()
        patch('test_session.running_games',return_value=[]).start()
    def stage(self,name,raw):
        path=self.work/'Data'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
        self.selected[name]=dict(sha256=digest(path),bytes=len(raw));return path
    def publish(self):return metadata.install(self.path,self.registry,emit=lambda _:None)
    def test_owned_metadata_updates_and_identical_shared_files_are_safe(self):
        name='Meshes/AnimTextData/AnimationFileData/new.txt';self.stage(name,b'first')
        result=self.publish();target=self.game/'Data'/name;self.assertEqual(target.read_bytes(),b'first');self.assertFalse(result['activation_changed'])
        self.stage(name,b'second');self.publish();self.assertEqual(target.read_bytes(),b'second')
        self.assertEqual(json.loads(self.registry.read_text())['files'][name],digest(target))
    def test_unowned_or_later_edited_metadata_is_preserved(self):
        name='Meshes/AnimTextData/AnimationOffsets/new.txt';self.stage(name,b'generated');target=self.game/'Data'/name
        target.parent.mkdir(parents=True);target.write_bytes(b'user metadata')
        with self.assertRaisesRegex(ValueError,'unowned or edited'):self.publish()
        self.assertEqual(target.read_bytes(),b'user metadata');self.assertFalse(self.registry.exists())
        target.write_bytes(b'generated');self.publish()  # Identical unowned bytes are safe.
        target.write_bytes(b'later edit');self.stage(name,b'updated')
        with self.assertRaisesRegex(ValueError,'unowned or edited'):self.publish()
        self.assertEqual(target.read_bytes(),b'later edit')
    def test_global_index_union_preserves_unowned_existing_keys(self):
        name=metadata.PERSISTENT_INDEX;source=self.stage(name,b'100.txt\n200.txt\n');target=self.game/'Data'/name
        target.parent.mkdir(parents=True);target.write_bytes(b'100.txt\n')
        self.report['index_publication']=dict(source=str(source),existing_loose_sha256=digest(target))
        self.publish();self.assertEqual(target.read_bytes(),b'100.txt\n200.txt\n');self.publish()
    def test_global_index_changed_since_generation_cannot_be_overwritten(self):
        name=metadata.PERSISTENT_INDEX;source=self.stage(name,b'100.txt\n200.txt\n');target=self.game/'Data'/name
        target.parent.mkdir(parents=True);target.write_bytes(b'100.txt\n')
        self.report['index_publication']=dict(source=str(source),existing_loose_sha256=digest(target))
        target.write_bytes(b'100.txt\n300.txt\n')
        with self.assertRaisesRegex(ValueError,'index changed'):self.publish()
        self.assertEqual(target.read_bytes(),b'100.txt\n300.txt\n')
    def test_matching_index_snapshot_still_cannot_discard_a_key(self):
        name=metadata.PERSISTENT_INDEX;source=self.stage(name,b'200.txt\n');target=self.game/'Data'/name
        target.parent.mkdir(parents=True);target.write_bytes(b'100.txt\n')
        self.report['index_publication']=dict(source=str(source),existing_loose_sha256=digest(target))
        with self.assertRaisesRegex(ValueError,'discard existing'):self.publish()
        self.assertEqual(target.read_bytes(),b'100.txt\n')
    def test_registry_and_metadata_destinations_cannot_escape_scope(self):
        with self.assertRaisesRegex(ValueError,'outside game Data'):
            metadata.install(self.path,self.game/'Data/ownership.json')
        self.selected['Scripts/Unrelated.pex']=dict(sha256='0'*64)
        with self.assertRaisesRegex(ValueError,'only Meshes'):self.publish()
        self.assertFalse(self.registry.exists())


class MetadataAuditTests(unittest.TestCase):
    def test_success_flag_cannot_bypass_changed_generator_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'metadata.json';path.write_text(json.dumps(dict(kind='creature_ck_metadata',version=1,
                ck_verified=True,exit_code=0,state='validated-metadata',generator_inputs={'old':'0'*64})))
            with patch.object(metadata,'_generator_inputs',return_value={'current':'1'*64}):
                with self.assertRaisesRegex(ValueError,'tools/code changed'):metadata._checked_metadata(path,Path(tmp))


if __name__=='__main__':unittest.main()
