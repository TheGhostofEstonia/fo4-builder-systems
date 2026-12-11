from pathlib import Path
import copy,json,sys,tempfile,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from network_designer import GraphEditor,save_network,Designer
from rail_network import Network,write_reports

def sample():return json.loads((ROOT/'examples/PassingLoop.network.json').read_text(encoding='utf-8'))

class EditorTests(unittest.TestCase):
    def test_drag_updates_edge_endpoints_and_undo_restores_everything(self):
        e=GraphEditor(sample());original=copy.deepcopy(e.data);e.move_node('L',[-25,0,3])
        self.assertEqual(e.data['edges']['Upper']['path_m'][0],[-25,0,3]);self.assertEqual(e.data['nodes']['L'],[-25,0,3])
        self.assertTrue(e.undo());self.assertEqual(e.data,original);self.assertTrue(e.redo());self.assertEqual(e.data['nodes']['L'][2],3)
    def test_splitting_a_rail_rewrites_both_forward_and_reverse_services(self):
        e=GraphEditor(sample());original=copy.deepcopy(e.data);node=e.split_edge('AL',0,.5)
        self.assertEqual(e.data['nodes'][node],[-60,0,0]);self.assertNotIn('AL',e.data['edges'])
        forward=e.data['services'][0]['edges'][:2];backward=e.data['services'][1]['edges'][-2:]
        self.assertEqual([p['edge'] for p in backward],list(reversed(forward)));self.assertTrue(all(p['reverse'] for p in backward))
        e.validate();self.assertTrue(e.undo());self.assertEqual(e.data,original)
    def test_branch_construction_is_undoable_and_valid(self):
        e=GraphEditor(sample());junction=e.split_edge('AL',0,.5);terminal=e.add_node([-60,30,0]);edge=e.connect(junction,terminal)
        n=e.validate();self.assertIn(junction,n.junctions);self.assertEqual(e.data['edges'][edge]['to'],terminal)
        self.assertTrue(e.undo());self.assertNotIn(edge,e.data['edges']);self.assertTrue(e.redo());self.assertIn(edge,e.data['edges'])
    def test_missing_service_edge_is_reported_before_save(self):
        e=GraphEditor(sample());e.delete('edges','Upper')
        with self.assertRaisesRegex(ValueError,'Unknown service edge'):e.validate()
        e.undo();e.validate()
    def test_save_has_backup_and_refuses_data_and_invalid_json(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'line.network.json';data=sample();self.assertIsNone(save_network(data,p,root/'Data'));before=p.read_bytes()
            data['clearance_s']=2;backup=save_network(data,p,root/'Data');self.assertEqual(Path(backup).read_bytes(),before)
            with self.assertRaisesRegex(ValueError,'outside game Data'):save_network(data,root/'Data/line.json',root/'Data')
            bad=copy.deepcopy(data);bad['services'][0]['edges']=['Missing']
            with self.assertRaises(ValueError):save_network(bad,p,root/'Data')
            self.assertEqual(json.loads(p.read_text())['clearance_s'],2)
    def test_network_report_uses_reservations_and_rejects_stale_manifest(self):
        raw=sample();config={'fps':10,'network':raw};net=Network(raw,config).schedule(4,4);manifest={'network':net.report()}
        with tempfile.TemporaryDirectory() as d:
            result=write_reports(config,manifest,d);report=json.loads(Path(result['report_json']).read_text())
            self.assertEqual(report['report_kind'],'rail_network');self.assertEqual(report['findings'],[]);self.assertFalse(report['runtime_verified'])
            self.assertEqual(len(report['services']),2);self.assertIn('reservations',report['services'][0]);self.assertTrue(Path(result['route_plan']).is_file())
            manifest['network']['frames']+=1
            with self.assertRaisesRegex(ValueError,'differs'):write_reports(config,manifest,d)

class WindowTests(unittest.TestCase):
    def test_window_opens_and_validates_without_launching_other_apps(self):
        import tkinter as tk
        root=tk.Tk();root.withdraw()
        try:
            app=Designer(root);root.update_idletasks();app.check();self.assertIn('Valid graph',app.status.get())
            self.assertEqual(app.tool.get(),'select');self.assertEqual(len(app.editor.data['services']),2)
            self.assertIn('East',app.services.get('1.0','end'))
        finally:root.destroy()

if __name__=='__main__':unittest.main()
