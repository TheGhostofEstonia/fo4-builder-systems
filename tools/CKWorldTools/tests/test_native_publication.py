"""Offline publisher admission/transaction tests; no CK/game/Blender launch."""
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent
TOOLS=ROOT.parent if (ROOT.parent/'lighting_lab').is_dir() else Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\CKWorldTools')
sys.path.insert(0,str(TOOLS))
from lighting_lab import build_native_publish as publication, build_native_queue as queue
from game_test.plugin_records import Record, packed, group, sub, zstr
import installation

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def record(kind,form,fields):
    return packed(Record(kind.encode(),form,0,b''.join(sub(name,value) for name,value in fields),b'\0\0\0\0\x83\0\0\0'))
def plugin(label):
    header=record('TES4',0,[('HEDR',struct.pack('<fII',1.,3,0x803)),('CNAM',zstr('Owned publication test')),
        ('SNAM',zstr(label)),('MAST',zstr('Fallout4.esm')),('DATA',bytes(8))])
    stat=record('STAT',0x01000801,[('EDID',zstr('PublicationCube')),
        ('MODL',zstr('CKWorldTools\\AutoPrevisCube\\Cube.nif'))])
    cell=record('CELL',0x01000800,[('EDID',zstr('PublicationCell')),('DATA',struct.pack('<H',1))])
    ref=record('REFR',0x01000802,[('EDID',zstr('PublicationCubeRef')),('NAME',struct.pack('<I',0x01000801)),
        ('DATA',struct.pack('<6f',0,0,70,0,0,0))])
    children=group(struct.pack('<I',0x01000800),6,group(struct.pack('<I',0x01000800),9,ref))
    cells=group(b'CELL',0,group(struct.pack('<I',8),2,group(struct.pack('<I',4),3,cell+children)))
    return header+group(b'STAT',0,stat)+cells

class NativePublication(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='ckw-publish-offline-')
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.game=self.root/'fake-game';(self.game/'Data').mkdir(parents=True)
        self.source=self.root/'source';self.source.mkdir()
        self.workspace=self.root/'queue'
        for target,name in ((queue,'GAME'),(publication,'GAME')):
            mocked=patch.object(target,name,self.game);mocked.start();self.addCleanup(mocked.stop)
        gate=patch.object(publication,'require_closed');gate.start();self.addCleanup(gate.stop)
        # The publisher trusts an already computed native validation result.
        # Non-plugin bytes are deliberately synthetic: native decoding belongs to
        # the trusted validator, not this publisher. Placement/plugin parsing,
        # snapshots, Windows sharing guards and file transactions remain real.
        fixtures={'Meshes/CKWorldTools/AutoPrevisCube/Cube.nif':b'owned input NIF fixture',
            'Materials/CKWorldTools/AutoPrevisCube/Cube.bgsm':b'owned input BGSM fixture',
            **{f'Textures/CKWorldTools/AutoPrevisCube/Cube_{suffix}.dds':('owned input DDS '+suffix).encode()
               for suffix in ('d','n','s')}}
        for name,raw in fixtures.items():
            dest=self.source/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
        self.author=self.source/'PublicationTest.esp';self.author.write_bytes(plugin('original authoring'))
        self.nif=self.source/'Meshes/CKWorldTools/AutoPrevisCube/Cube.nif'
        config={'schema':1,'kind':'native_previs_export','game':str(self.game),'source_root':str(self.source),
            'plugin':self.author.name,'plugin_sha256':sha(self.author),
            'exports':{'Meshes/CKWorldTools/AutoPrevisCube/Cube.nif':{'cells':['00000800'],'references':['00000802']}},
            'workspace':str(self.workspace)}
        self.project=self.root/'project.json';self.project.write_text(json.dumps(config))
        self.queued=queue._snapshot(self.project,self.nif)
        self.request=Path(self.queued['job'])
        request=json.loads(self.request.read_text())
        self.host=self.root/'isolated-native-host';self.host.mkdir()
        products=[('plugin','PublicationTest.esp',plugin('native completed')),
            ('precombined_mesh','Meshes/PreCombined/PublicationTest.esp/00000800_00000000_OC.NIF',b'offline native mesh product'),
            ('shared_geometry','PublicationTest - Geometry.csg',b'offline CSG product'),
            ('combined_index','PublicationTest.cdx',b'offline CDX product'),
            ('visibility','Vis/PublicationTest.esp/00000800.uvd',b'offline UVD product')]
        files=[]
        for role,name,raw in products:
            path=self.host/'Data'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
            files.append({'role':role,'path':name,'source':str(path),'size':len(raw),'sha256':sha(path)})
        self.validation={'schema':1,'state':'native_products_verified','native_build_complete':True,
            'request_signature':request['signature'],'host':str(self.host),'files':files}
    def publish(self):
        with publication.fap.lock(self.workspace/'queue.lock'):
            return publication.publish_locked(self.request,self.validation)
    def game_files(self):
        return {p.relative_to(self.game/'Data').as_posix():p.read_bytes() for p in (self.game/'Data').rglob('*') if p.is_file()}
    def sources(self):
        return {p.relative_to(self.source).as_posix():p.read_bytes() for p in self.source.rglob('*') if p.is_file()}
    def test_success_commits_source_plugin_project_and_registry_with_all_assets(self):
        result=self.publish()
        self.assertEqual(result['state'],'published')
        self.assertEqual(self.author.read_bytes(),plugin('native completed'))
        self.assertEqual((self.game/'Data/PublicationTest.esp').read_bytes(),self.author.read_bytes())
        config=json.loads(self.project.read_text());self.assertEqual(config['plugin_sha256'],sha(self.author))
        self.assertEqual(len(self.game_files()),10)
        registry=json.loads((self.workspace/'published.json').read_text())
        self.assertTrue(registry['published']);self.assertFalse(registry['runtime_verified'])
    def test_changed_source_refused_without_deliverables_or_project_changes(self):
        self.nif.write_bytes(self.nif.read_bytes()+b'changed export')
        before=self.project.read_bytes();author=self.author.read_bytes()
        with self.assertRaisesRegex(ValueError,'Authoring input changed'):self.publish()
        self.assertEqual(self.game_files(),{});self.assertEqual(self.project.read_bytes(),before)
        self.assertEqual(self.author.read_bytes(),author)
    def test_new_export_supersedes_old_immutable_job(self):
        self.nif.write_bytes(self.nif.read_bytes()+b'new export')
        queue._snapshot(self.project,self.nif)
        with self.assertRaisesRegex(ValueError,'newer export superseded'):self.publish()
        self.assertEqual(self.game_files(),{})
    def test_unowned_late_input_target_refused_before_any_prepared_output_commits(self):
        target=self.game/'Data/Textures/CKWorldTools/AutoPrevisCube/Cube_s.dds'
        target.parent.mkdir(parents=True);target.write_bytes(b'user edited unrelated target')
        before=self.game_files();project=self.project.read_bytes()
        with self.assertRaisesRegex(ValueError,'unowned or edited'):self.publish()
        self.assertEqual(self.game_files(),before);self.assertEqual(self.project.read_bytes(),project)
    def test_validated_product_change_refused(self):
        product=Path(self.validation['files'][-1]['source']);product.write_bytes(b'changed native product')
        with self.assertRaisesRegex(ValueError,'Validated native product changed'):self.publish()
        self.assertEqual(self.game_files(),{})
    def test_windows_guard_denies_blender_atomic_replacement_through_commit(self):
        real=publication.transact;attempt=[]
        def inspect_guards(*args,**kwargs):
            replacement=self.root/'new-blender-export.nif';replacement.write_bytes(b'concurrent export')
            try:os.replace(replacement,self.nif)
            except PermissionError:attempt.append('denied')
            else:self.fail('Source NIF replacement was allowed while committing')
            return real(*args,**kwargs)
        with patch.object(publication,'transact',side_effect=inspect_guards):self.publish()
        self.assertEqual(attempt,['denied'])
    def test_mid_commit_write_failure_restores_sources_project_and_all_targets(self):
        before=self.sources();project=self.project.read_bytes();trigger=[];real=installation.write
        fail=self.game/'Data/Textures/CKWorldTools/AutoPrevisCube/Cube_n.dds'
        def once(path,raw):
            if Path(path)==fail and not trigger:
                trigger.append(True);raise OSError('owned test write failure')
            return real(path,raw)
        with patch.object(installation,'write',side_effect=once):
            with self.assertRaisesRegex(OSError,'owned test write failure'):self.publish()
        self.assertEqual(self.sources(),before);self.assertEqual(self.project.read_bytes(),project)
        self.assertEqual(self.game_files(),{});self.assertFalse((self.workspace/'published.json').exists())
        receipt=next((self.workspace/'publish-history').glob('*/receipt.json'))
        self.assertEqual(json.loads(receipt.read_text())['state'],'reverted-after-failure')
    def test_game_reopened_before_commit_refuses_all_target_changes(self):
        with patch.object(publication,'require_closed',side_effect=[None,RuntimeError('game reopened')]):
            with self.assertRaisesRegex(RuntimeError,'game reopened'):self.publish()
        self.assertEqual(self.game_files(),{})
    def test_source_input_cannot_replace_a_validated_precombined_product(self):
        native=next(item for item in self.validation['files'] if item['role']=='precombined_mesh')
        overlap=self.source/native['path']
        overlap.parent.mkdir(parents=True,exist_ok=True)
        overlap.write_bytes(b'old input mesh is not the validated native output')
        queued=queue._snapshot(self.project,self.nif)
        self.request=Path(queued['job'])
        request=json.loads(self.request.read_text())
        self.validation['request_signature']=request['signature']
        with self.assertRaisesRegex(ValueError,'(?i)(overlap|duplicate|collid|product)'):
            self.publish()
        self.assertEqual(self.game_files(),{})

if __name__=='__main__':unittest.main(verbosity=2)
