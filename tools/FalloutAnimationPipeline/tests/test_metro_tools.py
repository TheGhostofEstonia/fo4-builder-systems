"""Route authoring, GUI state and generated event dispatch; never installs or launches the game."""
import copy,importlib.util,json,re,sys,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from network_designer import GraphEditor,Designer
from rail_network import Network,write_project
import train_runtime as tr
from test_network_designer import sample
from test_train_runtime import RuntimeFixture,SCHEDULE


class PathAuthoringTests(unittest.TestCase):
    def test_metro_mesh_import_does_not_leak_old_distance_speed_zones(self):
        editor=GraphEditor(sample());editor.create_service('Local',['A','B'])
        editor.remove_service('East');editor.remove_service('West')
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp);graph=directory/'graph.json';graph.write_text(json.dumps(editor.data),encoding='utf-8');target=directory/'project.json'
            before=(ROOT/'examples/metro-loop.json').read_bytes()
            result=write_project(ROOT/'examples/metro-loop.json',graph,target)
            config=json.loads(target.read_text(encoding='utf-8'))
            self.assertIn('speed_limits',result['removed_legacy_options']);self.assertNotIn('speed_limits',config)
            self.assertEqual(Network(config['network'],config).services[0]['route'].kind,'shuttle')
            self.assertEqual((ROOT/'examples/metro-loop.json').read_bytes(),before)

    def test_shortest_rail_path_respects_3d_length_and_reverse(self):
        raw=sample();raw['edges']['Upper']['path_m'][1][2]=40
        net=Network(raw)
        self.assertEqual(net.path_between('A','B'),['AL','Lower','RB'])
        self.assertEqual(net.path_between('B','A'),[{'edge':name,'reverse':True} for name in ('RB','Lower','AL')])
        raw['nodes']['Island']=[400,400,0];net=Network(raw)
        for a,b in [('A','Island'),('A','A'),('Missing','B')]:
            with self.assertRaises(ValueError):net.path_between(a,b)

    def test_guided_service_stations_follow_edited_rails_and_undo(self):
        editor=GraphEditor(sample());original=copy.deepcopy(editor.data)
        editor.create_service('Local',['A','L','B'],speed=6,dwell=12)
        service=editor.data['services'][-1];self.assertEqual(service['station_nodes'],['A','L','B'])
        self.assertNotIn('stations_m',service['config'])
        net=editor.validate();route=net.services[-1]['route']
        self.assertEqual(route.kind,'shuttle');self.assertAlmostEqual(route.stations[1],80)
        end=route.stations[-1]
        index=editor.insert_bend('RB',0,.5);editor.move_bend('RB',index,[60,10,0],record=False)
        route=editor.validate().services[-1]['route'];self.assertGreater(route.stations[-1],end)
        self.assertEqual(route.point(route.stations[-1])[0],tuple(editor.data['nodes']['B']))
        self.assertAlmostEqual(route.stations[1],80)
        self.assertTrue(editor.undo());self.assertAlmostEqual(editor.validate().services[-1]['route'].stations[-1],end)
        self.assertTrue(editor.undo());self.assertEqual(editor.data,original)

    def test_invalid_creation_is_atomic_and_preserves_history(self):
        editor=GraphEditor(sample());before=copy.deepcopy(editor.data)
        for name,stops,speed in [('East',['A','B'],8),('Local',['A'],8),('Local',['A','A'],8),('Local',['A','Missing'],8),('Local',['A','B'],float('nan'))]:
            with self.subTest(name=name,stops=stops,speed=speed),self.assertRaises(ValueError):editor.create_service(name,stops,speed)
            self.assertEqual(editor.data,before);self.assertFalse(editor.undo_stack)

    def test_bends_preserve_topology_services_height_and_endpoints(self):
        editor=GraphEditor(sample());before=copy.deepcopy(editor.data)
        index=editor.insert_bend('AL',0,.25);self.assertEqual(editor.edge_points('AL')[index],[-80,0,0])
        editor.move_bend('AL',index,[-80,4,2]);self.assertEqual(editor.edge_points('AL')[index],[-80,4,2])
        self.assertEqual(editor.data['nodes'],before['nodes']);self.assertEqual(editor.data['services'],before['services'])
        with self.assertRaises(ValueError):editor.move_bend('AL',0,[1,2,3])
        editor.delete_bend('AL',index);self.assertEqual(editor.edge_points('AL'),[before['nodes']['A'],before['nodes']['L']])


class PlannerWindowTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        self.root=tk.Tk();self.root.withdraw();self.app=Designer(self.root);self.root.update_idletasks()
    def tearDown(self):self.root.destroy()
    def test_create_via_form_highlight_undo_and_zoom_at_cursor(self):
        a=self.app;a.service_name.set('Local');a.station_nodes.insert('end','A','B')
        with patch('network_designer.messagebox.showerror',side_effect=AssertionError):self.assertTrue(a.create_service())
        self.assertEqual(a.route_service.get(),'Local');self.assertEqual(a.editor.data['services'][-1]['station_nodes'],['A','B'])
        e=SimpleNamespace(x=61,y=45,delta=120);before=a.world(e.x,e.y);a.zoom(e)
        self.assertAlmostEqual(a.world(e.x,e.y)[0],before[0]);self.assertAlmostEqual(a.world(e.x,e.y)[1],before[1])
        a.undo();self.assertEqual(len(a.editor.data['services']),2)
    def test_background_schedule_result_and_changed_dimensions_invalidate_it(self):
        a=self.app;a.front.set('4');a.rear.set('4');a.check_schedule()
        deadline=time.monotonic()+15
        while a.checking and time.monotonic()<deadline:self.root.update();time.sleep(.01)
        self.assertFalse(a.checking);self.assertIsNotNone(a.schedule_report)
        self.assertEqual(a.schedule_report['front_m'],4);self.assertIn('Planning check passed',a.timing_text.get('1.0','end'))
        a.rear.set('5');self.assertIsNone(a.schedule_report);self.assertIn('changed',a.timing_text.get('1.0','end'))
    def test_late_background_results_cannot_validate_a_changed_graph(self):
        a=self.app;raw=copy.deepcopy(a.editor.data);report=Network(raw).schedule(4,4).report()
        a.editor.move_node('B',[110,0,0]);a.front.set('4');a.rear.set('4');a.checking=True
        a.check_queue.put((raw,(4.,4.),report,None));a.poll_schedule()
        self.assertIsNone(a.schedule_report);self.assertIn('Graph changed',a.status.get())
    def test_shape_tool_drag_is_one_undo_step_and_station_order_is_editable(self):
        a=self.app;a.tool.set('shape');before=copy.deepcopy(a.editor.data)
        x,y=a.xy([-60,0,0]);a.click(SimpleNamespace(x=x,y=y));self.assertIsNotNone(a.bend_drag)
        x,y=a.xy([-60,12,0]);a.motion(SimpleNamespace(x=x,y=y));a.release(None)
        self.assertEqual(a.editor.edge_points('AL')[1],[-60,12,0]);a.undo();self.assertEqual(a.editor.data,before)
        a.station_nodes.insert('end','A','B','L');a.station_nodes.selection_set(2);a.move_stop(-1)
        self.assertEqual(a.station_nodes.get(0,'end'),('A','L','B'))


class PatchInstallerTests(unittest.TestCase):
    def test_patch_guards_live_game_later_edits_and_reverts_exact_bytes(self):
        path=ROOT/'metro_update.py'
        spec=importlib.util.spec_from_file_location('metro_patch_test',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        import installation
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp);game=directory/'game';data=game/'Data';data.mkdir(parents=True)
            plugin=data/'FAPObj_FAPMetro.esp';plugin.write_bytes(b'CK-edited plugin')
            models={}
            for name in ('AnimatedObject.nif','Stations.nif','Track.nif'):
                p=data/'Meshes/FAPObjects/FAPMetro'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(name.encode());models[name]=installation.digest(p)
            folder=directory/'patch';folder.mkdir();items=[]
            for extension,destination in [('pex',data/'Scripts/FAPTrain_FAPMetro.pex'),('psc',data/'Scripts/Source/User/FAPTrain_FAPMetro.psc')]:
                destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes(b'old '+extension.encode())
                source=folder/('FAPTrain_FAPMetro.'+extension);source.write_bytes(b'new '+extension.encode())
                items.append({'source':str(source),'destination':str(destination),'sha256':installation.digest(source),'expected_before_sha256':installation.digest(destination)})
            patch_file=folder/'patch.json';patch_file.write_text(json.dumps({'game':str(game),'plugin':plugin.name,'plugin_sha256':installation.digest(plugin),'models':models,'files':items}),encoding='utf-8')
            transact=installation.transact
            with patch.object(module,'PATCH',patch_file),patch.object(module,'game_directory',return_value=game),patch.object(module.test_session,'running_games',return_value=[123]):
                with self.assertRaisesRegex(RuntimeError,'Close Fallout'):module.apply()
            with patch.object(module,'PATCH',patch_file),patch.object(module,'game_directory',return_value=game),patch.object(module.test_session,'running_games',return_value=[]),patch.object(module.installation,'transact',side_effect=lambda changes,**kwargs:transact(changes,history=directory/'history',**kwargs)):
                first=Path(items[0]['destination']);first.write_bytes(b'user edit')
                with self.assertRaisesRegex(ValueError,'edited'):module.apply()
                self.assertEqual(Path(items[1]['destination']).read_bytes(),b'old psc')
                model=data/'Meshes/FAPObjects/FAPMetro/AnimatedObject.nif';model.write_bytes(b'user model')
                with self.assertRaisesRegex(ValueError,'model changed'):module.apply()
                model.write_bytes(b'AnimatedObject.nif')
                first.write_bytes(b'old pex');result=module.apply();self.assertEqual(module.apply()['receipt'],result['receipt'])
                self.assertEqual(first.read_bytes(),b'new pex');self.assertEqual(plugin.read_bytes(),b'CK-edited plugin')
                first.write_bytes(b'later user edit')
                with self.assertRaisesRegex(ValueError,'edited'):module.apply()
                with self.assertRaisesRegex(ValueError,'edited'):module.rollback()
                self.assertEqual(first.read_bytes(),b'later user edit');first.write_bytes(b'new pex')
                module.rollback();self.assertEqual(first.read_bytes(),b'old pex');self.assertEqual(Path(items[1]['destination']).read_bytes(),b'old psc')


def dispatcher_from_generated_source(source,scope,signature='Function FireDue(Float phase)'):
    """Execute this small generated nonlatent fragment as Python, rather than copy its algorithm.

    Papyrus syntax is translated only for declarations/blocks/operators. Compiler
    tests separately validate real PEX; this is not a Papyrus VM/runtime proof.
    """
    body=source.split(signature,1)[1].split('EndFunction',1)[0]
    lines=['def dispatch(phase):','    global running, depotState, startDays, lastSlot'];indent=1
    for raw in body.splitlines():
        text=raw.split(';',1)[0].strip()
        if not text:continue
        if text.startswith('Debug.Trace('):continue  # diagnostic concatenation uses Papyrus implicit string casts
        text=text.replace('&&',' and ').replace('||',' or ')
        text=re.sub(r'!(?!=)','not ',text);text=re.sub(r'\btrue\b','True',text);text=re.sub(r'\bfalse\b','False',text)
        if text in ('EndIf','EndWhile'):indent-=1;continue
        if text=='Else':indent-=1;lines.append('    '*indent+'else:');indent+=1;continue
        if text.startswith(('If ','While ')):
            word,expression=text.split(' ',1);text=('if' if word=='If' else 'while')+' '+expression+':'
            lines.append('    '*indent+text);indent+=1;continue
        text=re.sub(r'^(Int|Float|Bool) ', '',text)
        if text=='Return':text='return'
        lines.append('    '*indent+text)
    exec('\n'.join(lines),scope)
    return scope['dispatch']


class MetroDispatchTests(unittest.TestCase):
    def test_delayed_tick_departs_before_later_arrival_once_in_timestamp_order(self):
        runtime=RuntimeFixture().runtime();source=tr.controller_source('Order',runtime)
        tracks=[[(10,1)],[(0,1)],[(0,0),(10,1)],[(2,0)],[(3,0)],[(5,0)],[(2,0),(4,0)]]
        events=[];rider={'riding':False,'station':0}
        def fire(kind,index):
            events.append((tracks[kind][index][0],kind))
            if kind==5:rider.update(riding=True,station=None)
            elif kind==0 and rider['riding']:rider.update(riding=False,station=1)
        scope={'running':True,'Cursor':[0]*7,'Count':lambda k:len(tracks[k]),'Due':lambda k,i:tracks[k][i][0],
               'EventStop':lambda k,i:i,'Fire':fire,'FireSound':lambda i:fire(6,i)}
        dispatch=dispatcher_from_generated_source(source,scope);dispatch(15)
        self.assertEqual([time for time,_ in events],sorted(time for time,_ in events))
        self.assertEqual(rider,{'riding':False,'station':1});self.assertEqual(len(events),sum(map(len,tracks)))
        before=list(events);dispatch(20);self.assertEqual(events,before)
        scope['running']=False;scope['Cursor']=[0]*7;dispatch(20);self.assertEqual(events,before)

    def test_rejected_loop_calls_sleep_and_never_sets_running(self):
        # Exercise the actual generated failure branch with a false animation result.
        source=tr.controller_source('Reject',RuntimeFixture().runtime())
        failed=[];reset=[];scope={'running':False,'PlayGamebryoAnimation':lambda *args:False,
            'AnimationFailed':failed.append,'Debug':SimpleNamespace(Trace=lambda *args:None),
            'Utility':SimpleNamespace(GetCurrentRealTime=lambda:1,GetCurrentGameTime=lambda:2),
            'Depot':False,'ResetCursors':lambda:reset.append(True)}
        start=dispatcher_from_generated_source(source,scope,'Function StartLoop()');start(0)
        self.assertEqual(failed,['FAPObjectLoop']);self.assertFalse(scope['running']);self.assertEqual(reset,[])
        scope['PlayGamebryoAnimation']=lambda *args:True;start(0)
        self.assertTrue(scope['running']);self.assertEqual(scope['startDays'],2);self.assertEqual(reset,[True])

if __name__=='__main__':unittest.main()
