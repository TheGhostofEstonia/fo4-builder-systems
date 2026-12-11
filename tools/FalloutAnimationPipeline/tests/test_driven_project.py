"""Actual staged control/marker VMAD bindings and package construction; no gameplay proof."""
import json,struct,sys,tempfile,unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
import driven_project,carrying
import test_train_runtime as fixture
from train_runtime import decode_vmad
from game_test.plugin_records import records

class DrivenPackageTests(unittest.TestCase):
    def test_mesh_bounds_composes_geometry_parent_scale_rotation_translation(self):
        identity=((1,0,0),(0,1,0),(0,0,1));turn=((0,-1,0),(1,0,0),(0,0,1))
        def node(translation,scale,rotation=identity,parent=None):
            return SimpleNamespace(transform=SimpleNamespace(translation=translation,scale=scale,rotation=rotation),parent=parent)
        root=node((100,200,300),2,turn);parent=node((10,0,5),3,parent=root)
        shape=node((1,2,3),.5,parent=parent);shape.verts=[(0,0,0),(2,4,6)]
        # A misleading identity global transform recreates the installed reader bug.
        shape.global_transform=node((0,0,0),1).transform
        nif=SimpleNamespace(game='FO4',shapes=[shape],close=lambda:closed.append(True));closed=[]
        module=SimpleNamespace(NifFile=lambda _:nif)
        with patch.dict(sys.modules,{'pyn.pynifly':module}):
            self.assertEqual(driven_project.mesh_bounds('fixture.nif'),[75,225,327,89,233,347])
        self.assertEqual(closed,[True])
    def test_control_marker_startup_and_header_bindings(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);config=carrying.rig_config(root/'source.blend',root/'output')
            data,project,_,_=fixture.StagingTests().fixture(root,**config)
            before={str(p):p.read_bytes() for p in data.rglob('*') if p.is_file()}
            result=driven_project.stage(project,data/'Parent.esp',root/'driver','FAPTestCell','Unit',(100,200,0),experimental=True,game=data.parent,startup_quest=True)
            rows=list(records(result['plugin']));body=rows[1:];by_name={r.editor_id:r for r in body};fields=lambda r:dict(r.subs())
            count,next_id=struct.unpack('<fII',fields(rows[0])[b'HEDR'])[1:]
            self.assertEqual(count,len(body));self.assertEqual(next_id,max(r.form_id&0xffffff for r in body if r.form_id>>24==2)+1)
            driver=dict((n,v) for n,k,v in decode_vmad(fields(by_name['UnitCarBase'])[b'VMAD'])[0][1])
            self.assertEqual(driver['ParkedSequence'],'');self.assertEqual(len(driver['RouteMarkers']),len(result['markers']))
            for label,command in zip(('Power','Coast','Brake','NextStop'),range(1,5)):
                prop=dict((n,v) for n,k,v in decode_vmad(fields(by_name['Unit'+label+'Base'])[b'VMAD'])[0][1])
                self.assertEqual(prop['Vehicle'],by_name['UnitCarRef'].form_id);self.assertEqual(prop['Command'],command)
            for item in result['markers']:
                record=next(r for r in body if r.form_id==int(item['reference'],16));self.assertTrue(record.flags&0x400);self.assertEqual(record.groups[-1][1],8)
            quest=next(r for r in body if r.signature==b'QUST');qf=fields(quest);self.assertEqual(struct.unpack_from('<H',qf[b'DNAM'])[0],0x11)
            qp=dict((n,v) for n,k,v in decode_vmad(qf[b'VMAD'])[0][1]);self.assertEqual(qp['Target'],by_name['UnitCarRef'].form_id);self.assertFalse(qp['ActivateTarget'])
            self.assertEqual({str(p):p.read_bytes() for p in data.rglob('*') if p.is_file()},before)
            self.assertTrue(Path(result['package']).is_file());self.assertTrue(result['unoccupied_test_only'])
    def test_unverified_boarding_and_wrong_location_refused_before_writes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaisesRegex(ValueError,'Boarding staging is gated'):
                driven_project.stage(root/'none.json',root/'none.esp',root/'out',experimental=True,boarding_binding={})
            self.assertFalse((root/'out').exists())
    def test_wrong_sequence_model_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);data,project,_,_=fixture.StagingTests().fixture(root,**carrying.rig_config(root/'source.blend',root/'output'))
            wrong=root/'wrong.nif';wrong.write_bytes(b'not the required vehicle')
            with self.assertRaisesRegex(ValueError,'required sequences'):
                driven_project.stage(project,data/'Parent.esp',root/'driver','FAPTestCell',experimental=True,game=data.parent,model=wrong)
            self.assertFalse((root/'driver').exists())

if __name__=='__main__':unittest.main()
