"""Network staging binds exactly one global controller and all service stations."""
from pathlib import Path
import copy,json,struct,sys,tempfile,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
import network_project,object_project,installation
import test_train_runtime as fixtures
from train_runtime import decode_vmad
from rail_network import Network
from game_test.plugin_records import records

class NetworkStageTests(unittest.TestCase):
    def fixture(self,d):
        data,project,out,_=fixtures.StagingTests().fixture(Path(d));config=json.loads(project.read_text())
        raw=json.loads((ROOT/'examples/PassingLoop.network.json').read_text());config['network']=raw
        project.write_text(json.dumps(config),encoding='utf-8');manifest=json.loads((out/'object-manifest.json').read_text())
        net=Network(raw,config).schedule(4,4);built=net.report();built['service_configs']=[net.service_config(k) for k in range(2)]
        built['station_bindings']=[{'service':k,'station':i,'global_station':2*k+i} for k in range(2) for i in range(2)]
        manifest.update(network=built,extent_units=15000,config_sha256=installation.digest(project))
        (out/'object-manifest.json').write_text(json.dumps(manifest),encoding='utf-8');return data,project,out

    def test_one_starter_and_all_service_markers_with_light_ids(self):
        with tempfile.TemporaryDirectory() as d:
            data,p,out=self.fixture(d)
            with patch.object(object_project,'GAME',data.parent):plan=network_project.stage(p,data/'Parent.esp','FAPTestCell','Network',(100,200,300),light=True)
            rr=list(records(plan['plugin']));header=rr[0];body=rr[1:];self.assertTrue(header.flags&0x200)
            acti=next(r for r in body if r.signature==b'ACTI')
            self.assertEqual(decode_vmad(dict(acti.subs())[b'VMAD']),[('FAPNetwork_Network',[])])
            markers=[r for r in body if r.editor_id.endswith('Marker')]
            self.assertEqual(len(markers),4);self.assertEqual(len(plan['network']['markers']),4)
            self.assertEqual(plan['network']['services'],['East','West']);self.assertEqual(len(plan['scripts']),1)
            self.assertEqual([s['name'] for s in plan['scripts']],['FAPNetwork_Network'])
            self.assertEqual(struct.unpack('<fII',dict(header.subs())[b'HEDR'])[1],len(body))
            self.assertFalse(any(r.signature in (b'NPC_',b'ACHR') or 'Board' in r.editor_id for r in body))
            moving=next(r for r in body if r.editor_id=='NetworkObjectRef');self.assertTrue(moving.flags&0x400);self.assertEqual(moving.groups[-1][1],8)
            self.assertTrue((out/'object-plan.json').is_file());self.assertFalse((data/'FAPObj_Network.esp').exists())
    def test_wrong_binding_and_unsupported_features_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            data,p,out=self.fixture(d);manifest=json.loads((out/'object-manifest.json').read_text());manifest['network']['station_bindings'].pop()
            (out/'object-manifest.json').write_text(json.dumps(manifest))
            with patch.object(object_project,'GAME',data.parent),self.assertRaisesRegex(ValueError,'station bindings'):network_project.stage(p,data/'Parent.esp','FAPTestCell','Network')
            self.assertFalse((out/'FAPObj_Network.esp').exists())
        with tempfile.TemporaryDirectory() as d:
            data,p,out=self.fixture(d);c=json.loads(p.read_text());c['commuters']={'per_platform':1};p.write_text(json.dumps(c));m=json.loads((out/'object-manifest.json').read_text());m['config_sha256']=installation.digest(p);(out/'object-manifest.json').write_text(json.dumps(m))
            with patch.object(object_project,'GAME',data.parent),self.assertRaisesRegex(ValueError,'single-route features.*commuters'):network_project.stage(p,data/'Parent.esp','FAPTestCell','Network')

if __name__=='__main__':unittest.main()
