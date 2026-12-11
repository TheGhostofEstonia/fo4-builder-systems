"""Route plans and one-call train setup: contract shapes, geometry, validation, project conversion, the mocked setup chain,
ground tiles in a staged plugin (fake game root) and one real Blender setup of a tiny plan. Never touches live Data."""
import copy,json,math,struct,tempfile,threading,unittest
from pathlib import Path
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
import route_plan as rp,train_setup as ts,object_project,installation,test_session,train_runtime as tr
from object_route import Route
from game_test.plugin_records import Record,records,packed,group,sub,zstr
from pipeline import game_directory,PipelineError
COMPILER=game_directory()/'Papyrus Compiler/PapyrusCompiler.exe'
RECT=[[0,0,0],[100,0,0],[100,50,0],[0,50,0]]
REAL_GAME=game_directory();EMPTY=tempfile.TemporaryDirectory();EMPTY_GAME=Path(EMPTY.name)
_ROOT_PATCH=patch.object(rp,'_game_root',lambda game=None:Path(game) if game is not None else EMPTY_GAME)

def setUpModule():_ROOT_PATCH.start()  # validate's placement check reads an empty game unless a test passes game=
def tearDownModule():_ROOT_PATCH.stop();EMPTY.cleanup()

def rect_plan(**extra):
    plan=rp.new_plan('Rect');plan.update(points=copy.deepcopy(RECT),corner_radius_m=0,crossings=[],signals='none',
        stations=[{'at_m':0.0,'name':'A','doors':'left','dwell_s':10},{'at_m':150.0,'name':'B','doors':'right','dwell_s':12}]);plan.update(extra);return plan

def messages(plan):return [p['message'] for p in rp.validate(plan) if p['severity']=='error']

def fake_game(root,source_plugin='FAPAnimationLab.esp',cell='FAPtraintest'):
    """Fallout4.esm with the default sounds, a source ESP defining an interior cell, and one loose board mesh."""
    data=root/'game/Data';data.mkdir(parents=True)
    sndr=[Record(b'SNDR',0x100+i,0,sub('EDID',zstr(e))) for i,e in enumerate(tr.DEFAULT_SOUNDS.values())]
    npcs=[Record(b'NPC_',0x300+i,0,sub('EDID',zstr(e))) for i,e in enumerate(tr.DEFAULT_COMMUTER_TEMPLATES)]
    (data/'Fallout4.esm').write_bytes(packed(Record(b'TES4',0,1,sub('HEDR',struct.pack('<fII',1,len(sndr)+1,0x800))))+group(b'SNDR',0,b''.join(map(packed,sndr)))
        +group(b'NPC_',0,b''.join(map(packed,npcs))))
    record=Record(b'CELL',0x01000800,0,sub('EDID',zstr(cell))+sub('DATA',struct.pack('<H',1)))
    (data/source_plugin).write_bytes(packed(Record(b'TES4',0,0,sub('HEDR',struct.pack('<fII',1,1,0x801))+sub('MAST',zstr('Fallout4.esm'))+sub('DATA',b'\0'*8)))+group(b'CELL',0,packed(record)))
    mesh=data/'Meshes'/tr.BOARD_MESHES[1][0].replace('\\','/');mesh.parent.mkdir(parents=True);mesh.write_bytes(b'nif')
    return data

class ContractTests(unittest.TestCase):
    def test_every_function_has_the_contracted_shape(self):
        plan=rp.new_plan()
        self.assertEqual(plan['name'],'MyLine');self.assertEqual((plan['version'],plan['closed'],plan['train']['cars'],plan['train']['trains'],len(plan['stations'])),(1,True,2,1,2))
        for key in ('points','corner_radius_m','stations','crossings','signals','train','speed_m_s','max_accel_m_s2','max_lateral_m_s2','schedule','options','placement'):self.assertIn(key,plan)
        self.assertEqual(rp.validate(plan),[])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'MyLine.routeplan.json';self.assertIsNone(rp.save(plan,path));self.assertEqual(rp.load(path),plan)
            with self.assertRaisesRegex(ValueError,'JSON'):rp.save({**plan,'speed_m_s':math.nan},path)
            self.assertEqual(rp.load(path),plan)  # a refused save leaves the file alone
            project=rp.write_project(plan,path);self.assertIsInstance(project,str);self.assertEqual(Path(project),Path(tmp)/'MyLine.project.json')
            config=object_project.project_config(project);self.assertEqual(config['output'],str(Path(tmp).resolve()/'MyLine-build'))
            self.assertIsInstance(Route(config),Route)
            path.write_text(json.dumps({'name':'Old','points':RECT}));old=rp.load(path)
            self.assertEqual(old['options'],rp.OPTION_DEFAULTS);self.assertEqual(old['placement']['identifier'],'Old')
        self.assertIsInstance(rp.route(plan),Route);self.assertAlmostEqual(rp.length(plan),rp.route(plan).length)
        line=rp.polyline(plan,2.0);self.assertTrue(all(isinstance(p,tuple) and len(p)==3 for p in line));self.assertAlmostEqual(math.dist(line[0],line[-1]),0,places=6)
        at,off=rp.nearest(plan,0,-40);self.assertIsInstance(at,float);self.assertIsInstance(off,float)
        self.assertEqual(len(rp.point_at(plan,10)),4);self.assertIsInstance(rp.insert_index(plan,50,-41),int)
        self.assertIsInstance(rp.rescale_marks(plan,copy.deepcopy(plan)),dict);self.assertIsInstance(rp.to_project(plan,'x/MyLine.routeplan.json'),dict)
        s=rp.summary(plan);self.assertEqual(set(s),{'length_m','cycle_s','consist_length_m','stations','crossings','signals','problems'})
        self.assertEqual((s['stations'],s['crossings'],s['consist_length_m']),(2,1,25.0));self.assertGreater(s['cycle_s'],0);self.assertEqual(s['problems'],[])
        bad=rp.summary({'points':[]});self.assertIsNone(bad['length_m']);self.assertIsNone(bad['cycle_s']);self.assertTrue(bad['problems'])
        for problem in rp.validate({'points':'x'}):self.assertEqual(set(problem)-{'where'},{'severity','message'})
        self.assertEqual(rp.length({'points':[[0,0,0]]}),0.0);self.assertEqual(rp.polyline({'points':[]}),[])
        with self.assertRaises(ValueError):rp.route({'points':[[0,0,0],[0,0,0],[1,1,0]]})

    def test_cli_new_and_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'Harbour.routeplan.json';result=rp.cli(['new',str(path)])
            self.assertEqual(result['status'],'created');self.assertEqual(rp.load(path)['name'],'Harbour')
            with self.assertRaises(SystemExit):rp.cli(['new',str(path)])
            self.assertEqual(rp.cli(['check',str(path)])['status'],'ok')
            plan=rp.load(path);plan['stations']=[];rp.save(plan,path);self.assertEqual(rp.cli(['check',str(path)])['status'],'errors')

class GeometryTests(unittest.TestCase):
    def test_nearest_point_at_and_insert_index_on_a_rectangle(self):
        plan=rect_plan();self.assertAlmostEqual(rp.length(plan),300)
        for (x,y),(at,off) in (((50,-3),(50,3)),((103,25),(125,3)),((50,50),(200,0)),((-2,25),(275,2)),((0,0),(0,0))):
            got=rp.nearest(plan,x,y);self.assertAlmostEqual(got[0],at);self.assertAlmostEqual(got[1],off)
        for want,got in zip((100,25,0,0),rp.point_at(plan,125)):self.assertAlmostEqual(got,want)
        self.assertAlmostEqual(rp.point_at(plan,50)[3],-math.pi/2);self.assertAlmostEqual(rp.point_at(plan,350)[0],50)  # loops wrap
        self.assertEqual([rp.insert_index(plan,*p) for p in ((50,-1),(101,25),(50,51),(-1,25))],[1,2,3,4])
        shuttle=rect_plan(closed=False,points=[[0,0,0],[100,0,0],[100,50,0]],stations=[{'at_m':0,'name':'A','dwell_s':10},{'at_m':150,'name':'B','dwell_s':10}])
        self.assertEqual([rp.insert_index(shuttle,*p) for p in ((-10,0),(50,1),(101,25),(100,60))],[0,1,2,3])
        self.assertAlmostEqual(rp.point_at(shuttle,400)[1],50)  # a shuttle clamps
        rounded=rect_plan(corner_radius_m=10);self.assertLess(rp.length(rounded),300)
        self.assertAlmostEqual(rp.nearest(rounded,100,0)[1],10*(math.sqrt(2)-1),places=2)

    def test_rescale_marks_keeps_world_positions(self):
        plan=rect_plan(crossings=[{'at_m':125,'warning_s':15,'road_width_m':6}],signals=[200])
        moved=copy.deepcopy(plan);moved['points'][0]=[-20,0,0]
        out=rp.rescale_marks(plan,moved);self.assertIsNot(out,moved)
        self.assertAlmostEqual(out['stations'][1]['at_m'],170);self.assertAlmostEqual(out['crossings'][0]['at_m'],145);self.assertAlmostEqual(out['signals'][0],220)
        self.assertEqual(out['stations'][0]['at_m'],20.0);self.assertEqual(moved['signals'],[200])
        split=copy.deepcopy(plan);split['points'].insert(1,[50,0,0])
        self.assertEqual([s['at_m'] for s in rp.rescale_marks(plan,split)['stations']],[0,150])
        # Reordering geometry re-sorts the stations with their attributes.
        flipped=copy.deepcopy(plan);flipped['points']=[[100,50,0],[0,50,0],[0,0,0],[100,0,0]]
        out=rp.rescale_marks(plan,flipped);self.assertEqual([s['name'] for s in out['stations']],['B','A']);self.assertEqual(out['stations'][0]['doors'],'right')
        self.assertEqual(rp.rescale_marks({'points':[]},plan),plan)

class ValidationTests(unittest.TestCase):
    def test_each_message(self):
        base=rp.new_plan();missing=str(Path(tempfile.gettempdir())/'no-such-train.blend')
        def edit(**changes):
            plan=copy.deepcopy(base)
            for path,value in changes.items():
                target=plan;keys=path.split('__')
                for k in keys[:-1]:target=target[int(k)] if isinstance(target,list) else target[k]
                target[int(keys[-1]) if isinstance(target,list) else keys[-1]]=value
            return plan
        cases=[(edit(points=[[0,0,0],[10,0,0]]),'needs at least 3 points'),(edit(points__1=[0,-40,0]),'same place'),
            (edit(stations=[]),'at least one station'),
            (edit(closed=False,stations=base['stations'][:1]),'at least two stations'),
            (edit(stations__1__at_m=9999),'route is only'),(edit(crossings__0__at_m=9999),'route is only'),(edit(signals=[9999]),'Signal 1 is at'),
            (edit(stations__1__at_m=10),'apart, less than the 25.0 m train'),(edit(stations__1__at_m=510),'apart around the loop'),
            (edit(crossings__0__at_m=2),'under the train'),(edit(crossings__0__at_m=8.5,crossings__0__road_width_m=2),'inside the platform'),
            (edit(train__trains=16),'loop holds'),(edit(closed=False,train__trains=2),'only have one train'),
            (edit(schedule={'first_departure':'06:00','every_minutes':10,'last_departure':'23:00'}),'one round trip takes'),
            (edit(train__source=missing),'does not exist'),(edit(train__body=[]),'Train body'),(edit(train__wheels=['']),'Train wheels'),
            (edit(placement__identifier='1bad'),'plugin identifier'),(edit(placement__cell='bad cell'),'interior cell'),
            (edit(placement__source_plugin='..\\x.esp'),'source plugin'),(edit(stations__0__dwell_s=3),'too short for the doors'),
            (edit(signals=[30,30]),'Two signals share a position'),(edit(speed_m_s=0.01),'cannot be timed'),
            (edit(crossings__0__warning_s=2),'warning time'),(edit(stations__0__name='Say "hi"'),'plain characters'),(edit(options__commuters=9),'0-8')]
        for plan,expected in cases:
            found=messages(plan);self.assertTrue(any(expected in m for m in found),f'{expected!r} not in {found}')
        self.assertEqual(messages(edit(stations__0__doors='none',stations__0__dwell_s=3)),[])
        self.assertEqual(rp.validate('nope')[0]['severity'],'error');self.assertTrue(messages({}))
        where={p.get('where') for p in rp.validate(edit(stations__1__at_m=9999))};self.assertIn('stations[1]',where)

    def test_operations_findings_are_warnings(self):
        plan=rp.new_plan();plan['crossings'][0]['warning_s']=5
        problems=rp.validate(plan);self.assertFalse([p for p in problems if p['severity']=='error'])
        self.assertTrue(any(p['message'].startswith('Operations') and 'booms' in p['message'] for p in problems),problems)
        self.assertEqual(rp.validate(plan,operations=False),[])

class ProjectTests(unittest.TestCase):
    def test_to_project_maps_every_option(self):
        plan=rp.new_plan('Opt');plan['stations']=[{'at_m':258.5,'name':'Fens','doors':'right','dwell_s':25},{'at_m':0.0,'name':'Park Street','doors':'both','dwell_s':20}]
        plan['schedule']={'first_departure':'06:00','every_minutes':60,'last_departure':'23:00'};plan['options'].update(commuters=2,moving_collision=True,ground={'margin_m':5})
        c=rp.to_project(plan,'D:/lines/Opt.routeplan.json')
        self.assertEqual(c['output'],str(Path('D:/lines/Opt-build').resolve()));self.assertEqual(c['source'],str(rp.DEFAULT_SOURCE))
        self.assertEqual((c['stations_m'],c['station_names'],c['station_doors'],c['station_dwell_s']),([0.0,258.5],['Park Street','Fens'],['both','right'],[20,25]))
        for key,value in (('route_type','loop'),('corner_radius_m',25.0),('speed_m_s',12),('max_accel_m_s2',1.0),('max_lateral_m_s2',0.8),('car_count',2),
                          ('coupler_gap_m',1.0),('trains',1),('min_headway_m',20.0),('units_per_meter',70),('source_units_per_meter',1),('fps',30),('reduce_keys',True),
                          ('track',{}),('platforms',{}),('lights',{}),('signals',{}),('sound_events',True),('commuters',{'per_platform':2}),
                          ('moving_collision',True),('door_collision',True),('ground',{'margin_m':5}),('schedule',plan['schedule'])):
            self.assertEqual(c[key],value,key)
        self.assertEqual(c['crossings'],[{'at_m':140.0,'warning_s':15,'road_width_m':6,'flashers':True}]);self.assertEqual(c['path_m'],plan['points'])
        self.assertEqual((c['body'],c['doors'],len(c['wheels'])),(['trainbody'],['door'],8))
        plan.update(signals='none',schedule=None,closed=False,crossings=[]);plan['options'].update(commuters=0,flashers=False,track=False,platforms=False,lights=False,sounds=False,moving_collision=False,ground=False)
        c=rp.to_project(plan,'Opt.routeplan.json')
        for key in ('signals','schedule','commuters','crossings','track','platforms','lights','ground'):self.assertNotIn(key,c)
        self.assertEqual((c['route_type'],c['sound_events'],c['moving_collision']),('shuttle',False,False))
        plan['signals']=[20,200];plan['crossings']=[{'at_m':100}];self.assertEqual(rp.to_project(plan,'x.json')['signals'],{'positions_m':[20,200]})
        self.assertNotIn('flashers',rp.to_project(plan,'x.json')['crossings'][0])
        shuttle=rect_plan(closed=False,points=[[0,0,0],[200,0,0]],stations=[{'at_m':20,'name':'A','dwell_s':10},{'at_m':180,'name':'B','dwell_s':10}],signals='auto')
        self.assertEqual(rp.validate(shuttle),[]);Route(rp.to_project(shuttle,'s.json'))

    def test_default_plan_is_accepted_by_the_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan=rp.new_plan();project=rp.write_project(plan,Path(tmp)/'MyLine.routeplan.json');config=object_project.project_config(project)
            route=Route(config);runtime=tr.settings(config,route);self.assertEqual(runtime['station_names'],['Park Street','Fens'])
            self.assertEqual(route.kind,'loop');self.assertEqual(len(route.stations),2)

class GroundTests(unittest.TestCase):
    def test_layout_scale_cap_and_height(self):
        config={'path_m':[[-100,-40,0],[100,-40,0],[100,40,0],[-100,40,0]],'route_type':'loop','ground':True};route=Route(config)
        g=object_project.ground_layout(config,route,{})
        self.assertEqual(g['grid'],[4,2]);self.assertEqual(len(g['tiles']),8);self.assertLessEqual(g['scale'],object_project.GROUND_MAX_SCALE)
        self.assertAlmostEqual(g['scale'],(200+20)*70/(4*512));self.assertAlmostEqual(g['size_units'],512*g['scale'])
        xs=sorted({round(t[0],3) for t in g['tiles']});self.assertAlmostEqual(xs[1]-xs[0],g['size_units'],places=3)  # tiles abut
        self.assertLessEqual(xs[0]-g['size_units']/2,-110*70+1e-6);self.assertGreaterEqual(xs[-1]+g['size_units']/2,110*70-1e-6)
        self.assertAlmostEqual(g['top_units'],-object_project.GROUND_GAP_UNITS)
        track={'track_model':'Track.nif','track':{'rail_top_offset_units':14.0,'settings':{'rail_height_m':.15,'sleeper_height_m':.15}}}
        self.assertAlmostEqual(object_project.ground_layout(config,route,track)['top_units'],14-.3*70-1)  # just under the sleepers
        small=object_project.ground_layout({**config,'ground':{'margin_m':0}},route,{});self.assertEqual(small['grid'],[3,2])
        self.assertIsNone(object_project.ground_layout({**config,'ground':False},route,{}))
        with self.assertRaisesRegex(ValueError,'floor tiles'):object_project.ground_layout({**config,'ground':{'margin_m':500}},route,{})
        for bad in ({'margin':1},'yes',{'margin_m':-1}):
            with self.assertRaisesRegex(ValueError,'ground'):object_project.ground_layout({**config,'ground':bad},route,{})

    @unittest.skipUnless(COMPILER.is_file(),'Papyrus compiler not installed')
    def test_staged_plugin_has_ground_tiles_after_every_other_record(self):
        import test_train_runtime as ttr
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);data,project,output,_=ttr.StagingTests.fixture(None,root,ground={'margin_m':10})
            a,b,c,d=ttr.StagingTests.patches(None,data);center=(100.0,200.0,-50.0)
            with a,b,c,d:plan=object_project.stage(project,data/'Parent.esp','FAPTestCell','Demo',center)
            items=list(records(plan['plugin']));body=items[1:];fields=lambda r:dict(r.subs())
            self.assertEqual(struct.unpack('<fII',fields(items[0])[b'HEDR'])[1],len(body))
            tiles=[r for r in body if r.editor_id.startswith('DemoGround')];others=[r for r in body if r not in tiles]
            g=plan['ground'];self.assertEqual(len(tiles),g['tiles']);self.assertEqual(g['base'],'0012DC30');self.assertGreater(g['tiles'],0)
            self.assertGreater(min(r.form_id&0xFFFFFF for r in tiles),max(r.form_id&0xFFFFFF for r in others if r.signature!=b'CELL'))
            ids={r.editor_id:r.form_id&0xFFFFFF for r in others};self.assertEqual(ids['DemoObject'],0x800);self.assertEqual(ids['DemoStation01Marker'],0x809)
            spots=[]
            for r in tiles:
                f=fields(r);self.assertEqual(r.signature,b'REFR');self.assertEqual(struct.unpack('<I',f[b'NAME'])[0],object_project.GROUND_BASE)
                self.assertAlmostEqual(struct.unpack('<f',f[b'XSCL'])[0],g['scale'],places=5);self.assertEqual(r.groups[-1][1],9)  # temporary
                spots.append(struct.unpack('<6f',f[b'DATA']))
            self.assertEqual([k for k,_ in tiles[0].subs()],[b'EDID',b'NAME',b'XSCL',b'DATA'])
            self.assertTrue(all(abs(s[2]-(center[2]-1))<1e-4 for s in spots))  # no track: 1 unit under the rail-top line
            size=512*g['scale'];xs=sorted({round(s[0],2) for s in spots})
            for a_,b_ in zip(xs,xs[1:]):self.assertAlmostEqual(b_-a_,size,places=1)
            self.assertLessEqual(min(xs)-size/2,center[0]-70*70+1);self.assertGreaterEqual(max(xs)+size/2,center[0]+70*70-1)

class SetupChainTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name);self.game=root/'game';(self.game/'Data').mkdir(parents=True)
        (self.game/'Data/FAPAnimationLab.esp').write_bytes(b'esp');(root/'train.blend').write_bytes(b'blend')
        plan=rect_plan(name='Line');plan['train']['source']=str(root/'train.blend');plan['placement'].update(identifier='Line',center=[1000,2000,300])
        self.plan_path=root/'lines/Line.routeplan.json';self.plan_path.parent.mkdir();rp.save(plan,self.plan_path);self.calls=[]
        self.platforms=[{'station':0,'side':'left','center_units':[100.0,200.0,30.0],'top_units':70.0,'yaw_rad':0}]
    def tearDown(self):self.tmp.cleanup()

    def build(self,project,emit=print):
        self.calls.append('build');output=Path(object_project.project_config(project)['output']);output.mkdir(parents=True,exist_ok=True)
        report=output/'operations-report.json'
        report.write_text(json.dumps({'findings':[{'severity':'error','message':'Train 1 passes FAPSignal01 at danger.'},{'severity':'warning','message':'Booms late.'},{'severity':'info','message':'fine'}]}))
        emit('Operations error: Train 1 passes FAPSignal01 at danger.');emit('object-build...')
        return {'operations':{'report_json':str(report),'route_plan':str(output/'route-plan.svg')},'platforms':self.platforms}
    def stage(self,project,source,cell,identifier,center):
        self.calls.append(('stage',Path(source),cell,identifier,tuple(center)));output=Path(object_project.project_config(project)['output'])
        return {'plugin':str(output/'FAPObj_Line.esp'),'warnings':['Navmesh it.'],'ground':{'tiles':4,'scale':5.0}}
    def install(self,plan_path):
        self.calls.append('install');receipt=Path(self.tmp.name)/f'receipt{len(self.calls)}.json';receipt.write_text(json.dumps({'state':'installed'}));return {'receipt':str(receipt)}

    def run_setup(self,install=False,stop=None,**patches):
        lines=[]
        with patch.object(object_project,'GAME',self.game),patch.object(object_project,'build',patches.get('build',self.build)),\
             patch.object(object_project,'stage',patches.get('stage',self.stage)),patch.object(object_project,'install',patches.get('installer',self.install)):
            return ts.setup(self.plan_path,emit=lines.append,install=install,stop=stop),lines

    def test_steps_result_and_batch_only_on_install(self):
        result,lines=self.run_setup()
        self.assertEqual([c if isinstance(c,str) else c[0] for c in self.calls],['build','stage'])
        self.assertEqual(self.calls[1][1:],(self.game/'Data/FAPAnimationLab.esp','FAPtraintest','Line',(1000.0,2000.0,300.0)))
        self.assertLessEqual({'project','manifest','plan','plugin','operations','errors','warnings','installed','receipt','teleport'},set(result))
        self.assertEqual(result['errors'],['Train 1 passes FAPSignal01 at danger.']);self.assertEqual(result['warnings'],['Booms late.','Navmesh it.'])
        self.assertEqual((result['installed'],result['receipt']),(False,None));self.assertEqual(result['teleport'],{'cell':'FAPtraintest','x':1100.0,'y':2200.0,'z':380.0,'bat':'Line'})
        self.assertTrue(Path(result['project']).is_file());self.assertEqual(result['operations']['route_plan'].endswith('route-plan.svg'),True)
        self.assertFalse((self.game/'Line.txt').exists())
        steps=[l for l in lines if l[:2] in ('1/','2/','3/','4/','5/')];self.assertEqual([l[0] for l in steps],list('12345'))
        self.assertIn('  Problem: Train 1 passes FAPSignal01 at danger.',lines);self.assertEqual(sum('FAPSignal01' in l for l in lines),1)  # not doubled
        self.assertIn('object-build...',lines);self.assertTrue(any('Ground: 4' in l for l in lines))
        state=json.loads((self.plan_path.parent/'Line.setup.json').read_text());self.assertEqual(state['receipts'],[])
        result,lines=self.run_setup(install=True);self.assertTrue(result['installed']);self.assertTrue(Path(result['receipt']).is_file())
        self.assertEqual((self.game/'Line.txt').read_text(),'coc FAPtraintest\nplayer.setpos x 1100.0\nplayer.setpos y 2200.0\nplayer.setpos z 380.0\n')
        self.assertTrue(any('bat Line' in l for l in lines))
        # A later setup without install keeps the install receipts for uninstall.
        self.run_setup();self.assertEqual(len(json.loads((self.plan_path.parent/'Line.setup.json').read_text())['receipts']),1)

    def test_teleport_falls_back_to_the_track_point(self):
        self.platforms=[];result,_=self.run_setup()
        self.assertEqual(result['teleport'],{'cell':'FAPtraintest','x':1000.0,'y':2000.0,'z':300.0+70+10,'bat':'Line'})

    def test_failures_become_setup_errors(self):
        def broken_build(project,emit=print):raise PipelineError('object-build failed (1). See log.')
        def broken_stage(*a):raise ValueError('Choose an interior cell defined in the source plugin')
        with self.assertRaisesRegex(ts.SetupError,'Blender build failed: object-build failed'):self.run_setup(build=broken_build)
        with self.assertRaisesRegex(ts.SetupError,'Staging failed: Choose an interior cell'):self.run_setup(stage=broken_stage)
        for error,expected in ((RuntimeError('Close Fallout 4 before publishing object files'),'Close the game'),
                               (ValueError('Installed plugin was changed outside the builder; preserve it before updating'),'changed outside this tool'),
                               (ValueError('Enable the required master first: Other.esp'),'Enable Other.esp')):
            def refuse(plan_path,error=error):raise error
            with self.assertRaisesRegex(ts.SetupError,expected):self.run_setup(install=True,installer=refuse)
        self.assertFalse((self.game/'Line.txt').exists())
        stop=threading.Event();stop.set();self.calls=[]
        with self.assertRaisesRegex(ts.SetupError,'stopped'):self.run_setup(stop=stop)
        self.assertEqual(self.calls,[])
        plan=rp.load(self.plan_path);plan['stations']=[];rp.save(plan,self.plan_path)
        with self.assertRaisesRegex(ts.SetupError,'Fix the route plan first'):self.run_setup()
        with self.assertRaisesRegex(ts.SetupError,'does not exist'):ts.setup(self.plan_path.with_name('none.routeplan.json'))

    def test_missing_source_plugin(self):
        (self.game/'Data/FAPAnimationLab.esp').unlink()
        with self.assertRaisesRegex(ts.SetupError,'not in the game Data folder'):self.run_setup()
        self.assertEqual(self.calls,[])

    def test_playtest_and_uninstall(self):
        with patch.object(object_project,'GAME',self.game):
            with self.assertRaisesRegex(ts.SetupError,'Install the line first'):ts.playtest(self.plan_path)
            with self.assertRaisesRegex(ts.SetupError,'Nothing to uninstall'):ts.uninstall(self.plan_path)
        self.run_setup(install=True);self.run_setup(install=True);(self.game/'Data/FAPObj_Line.esp').write_bytes(b'esp')
        with patch.object(object_project,'GAME',self.game),patch.object(test_session,'run',return_value={'state':'restored'}) as run:
            (self.game/'Line.txt').unlink();session=ts.playtest(self.plan_path,emit=lambda l:None)
            self.assertEqual(session['state'],'restored');self.assertEqual(session['report']['departures'],0)
            self.assertEqual(run.call_args.args,('FAPtraintest',['FAPObj_Line.esp']));self.assertTrue((self.game/'Line.txt').is_file())
        with patch.object(object_project,'GAME',self.game),patch.object(test_session,'running_games',return_value=[1]):
            with self.assertRaisesRegex(ts.SetupError,'Close the game'):ts.uninstall(self.plan_path)
        rolled=[]
        with patch.object(object_project,'GAME',self.game),patch.object(test_session,'running_games',return_value=[]),patch.object(installation,'rollback',side_effect=rolled.append):
            result=ts.uninstall(self.plan_path,emit=lambda l:None)
        self.assertEqual(len(rolled),2);self.assertEqual(rolled,result['rolled_back']);self.assertGreater(rolled[0],rolled[1])  # newest first
        self.assertFalse((self.game/'Line.txt').exists());self.assertEqual(json.loads((self.plan_path.parent/'Line.setup.json').read_text())['receipts'],[])
        with patch.object(object_project,'GAME',self.game),patch.object(test_session,'run',side_effect=RuntimeError('Close Fallout 4 before starting an isolated test')):
            self.run_setup(install=True)
            with self.assertRaisesRegex(ts.SetupError,'already running'):ts.playtest(self.plan_path,emit=lambda l:None)

@unittest.skipUnless(COMPILER.is_file() and rp.DEFAULT_SOURCE.is_file(),'Papyrus compiler or the default train source is missing')
class RealSetupTests(unittest.TestCase):
    def test_setup_builds_stages_installs_and_uninstalls_a_tiny_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);data=fake_game(root);(root/'studio').mkdir()
            plan=rp.new_plan('Tiny');plan.update(points=[[0,-10,0],[30,-10,0],[30,10,0],[-30,10,0],[-30,-10,0]],corner_radius_m=6,crossings=[],signals='none',
                speed_m_s=6,max_accel_m_s2=1.0,stations=[{'at_m':0.0,'name':'North','doors':'left','dwell_s':8},{'at_m':80.0,'name':'South','doors':'left','dwell_s':8}])
            plan['train'].update(cars=1);plan['options'].update(lights=False,flashers=False);plan['placement'].update(identifier='Tiny',center=[10,20,30])
            self.assertEqual([p for p in rp.validate(plan) if p['severity']=='error'],[])
            path=root/'Tiny.routeplan.json';rp.save(plan,path);lines=[]
            with patch.object(object_project,'GAME',data.parent),patch.object(installation,'ROOT',root/'studio'),\
                 patch.object(test_session,'running_games',return_value=[]),patch.object(object_project,'enabled_lists',return_value={}):
                result=ts.setup(path,emit=lines.append,install=True)
                for key in ('project','manifest','plan','plugin'):self.assertTrue(Path(result[key]).is_file(),key)
                for key in ('report_json','report_md','route_plan','timetable_diagram','speed_profile'):self.assertTrue(Path(result['operations'][key]).is_file(),key)
                self.assertEqual(Path(result['plugin']).name,'FAPObj_Tiny.esp');self.assertTrue((data/'FAPObj_Tiny.esp').is_file())
                staged=json.loads(Path(result['plan']).read_text());self.assertGreater(staged['ground']['tiles'],0)
                tiles=[r for r in records(result['plugin']) if r.editor_id.startswith('TinyGround')];self.assertEqual(len(tiles),staged['ground']['tiles'])
                manifest=json.loads(Path(result['manifest']).read_text());self.assertTrue(manifest.get('track_model'))
                settings=manifest['track']['settings'];top=manifest['track']['rail_top_offset_units']-(settings['rail_height_m']+settings['sleeper_height_m'])*70-1+30
                self.assertAlmostEqual(struct.unpack('<6f',dict(tiles[0].subs())[b'DATA'])[2],top,places=3)
                platform=next(p for p in manifest['platforms'] if p['station']==0)
                self.assertAlmostEqual(result['teleport']['z'],round(platform['top_units']+30+10,1),places=1)
                self.assertTrue((data.parent/'Tiny.txt').is_file());self.assertEqual(result['errors'],[])
                ts.uninstall(path,emit=lines.append)
                self.assertFalse((data/'FAPObj_Tiny.esp').exists());self.assertFalse((data.parent/'Tiny.txt').exists())
            self.assertTrue(any(l.startswith('2/5') for l in lines))

# ---- v2 contract ------------------------------------------------------------------------------------------------
DEPOT=[[30,-43,0],[60,-52,0],[135,-52,0]];SCHEDULE={'first_departure':'06:00','every_minutes':60,'last_departure':'23:00'}
BLENDER=(json.loads(Path(ROOT/'config.json').read_text(encoding='utf-8-sig')).get('blender') if (ROOT/'config.json').is_file() else None)

def problems(plan,where=None,text=None,severity=None):
    return [p for p in rp.validate(plan) if (where is None or p.get('where')==where) and (text is None or text in p['message']) and (severity is None or p['severity']==severity)]

def esp(path,masters,content):
    header=sub('HEDR',struct.pack('<fII',1,1,0x900))+b''.join(sub('MAST',zstr(m))+sub('DATA',b'\0'*8) for m in masters)
    path.write_bytes(packed(Record(b'TES4',0,0,header))+content)

def refr(fid,base,x,y,z=0.0,scale=None,edid=''):
    fields=(sub('EDID',zstr(edid)) if edid else b'')+sub('NAME',struct.pack('<I',base))+(sub('XSCL',struct.pack('<f',scale)) if scale else b'')+sub('DATA',struct.pack('<6f',x,y,z,0,0,0))
    return packed(Record(b'REFR',fid,0,fields))

def in_cell(cell,refs):label=struct.pack('<I',cell);return group(label,6,group(label,9,b''.join(refs)))

def placement_game(root,other='FAPObj_Other.esp'):
    """Source plugin with FAPtraintest and one 10x floor tile at the origin; another route (a 2000-unit STAT at 5000, 0);
    FAPTrainDemo.esp markers on a 3000-unit circle around (20000, 0)."""
    data=root/'Data';data.mkdir(parents=True);cell=0x01000800
    record=Record(b'CELL',cell,0,sub('EDID',zstr('FAPtraintest'))+sub('DATA',struct.pack('<H',1)))
    esp(data/'FAPAnimationLab.esp',['Fallout4.esm'],group(b'CELL',0,packed(record)+in_cell(cell,[refr(0x01000801,rp.GROUND_BASE,0,0,0,10.0,'Floor')])))
    stat=Record(b'STAT',0x02000801,0,sub('EDID',zstr('OtherTrack'))+sub('OBND',struct.pack('<6h',-1000,-1000,0,1000,1000,10)))
    esp(data/other,['Fallout4.esm','FAPAnimationLab.esp'],group(b'STAT',0,packed(stat))+in_cell(cell,[refr(0x02000802,0x02000801,5000,0)]))
    marks=[refr(0x02000900+k,0x34,20000+3000*math.cos(k*math.tau/12),3000*math.sin(k*math.tau/12)) for k in range(12)]
    esp(data/rp.DEMO_PLUGIN,['Fallout4.esm','FAPAnimationLab.esp'],in_cell(cell,marks))
    return root

class V2ContractTests(unittest.TestCase):
    def test_every_v2_function_has_the_contracted_shape(self):
        plan=rp.new_plan()
        sig=rp.signal_positions(plan);self.assertTrue(sig);self.assertTrue(all(set(s)=={'at_m','auto','station'} and s['auto'] is True for s in sig))
        self.assertEqual(rp.signal_positions({**plan,'signals':'none'}),[]);self.assertEqual(rp.signal_positions({'points':[]}),[])
        self.assertTrue(all(s['auto'] is False for s in rp.signal_positions({**plan,'signals':[100,300]})))
        spans=rp.straight_spans(plan);self.assertTrue(spans and all(isinstance(s,tuple) and len(s)==2 and s[1]-s[0]>=29 for s in spans))
        self.assertGreater(len(rp.straight_spans(plan,1)),0);self.assertEqual(rp.straight_spans(plan,1000),[]);self.assertEqual(rp.straight_spans({'points':[]}),[])
        auto=rp.auto_stations(plan,3);self.assertIsNot(auto,plan);self.assertEqual(len(auto['stations']),3);self.assertEqual(len(plan['stations']),2)
        self.assertEqual([s['name'] for s in auto['stations']],['Park Street','Fens','Station 3'])
        self.assertIsNone(rp.suggest_fix(plan,{'severity':'error','message':'Something unknown'}));self.assertIsNone(rp.suggest_fix(plan,'nope'))
        ids=[t['id'] for t in rp.templates()];self.assertTrue(all(set(t)=={'id','name','description'} for t in rp.templates()))
        self.assertLessEqual({'oval','rounded_rectangle','l_shape','long_straight','shuttle'},set(ids))
        self.assertEqual([p for p in rp.validate(rp.from_template('oval')) if p['severity']=='error'],[])
        with self.assertRaises(ValueError):rp.from_template('nope')
        self.assertEqual(rp.grades(plan),[]);self.assertEqual(rp.depot_polyline(plan),[])
        self.assertEqual(rp.placement_conflicts(plan),[]);self.assertEqual(rp.free_center(plan),{'center':[0.0,0.0,0.0],'moved':False,'conflicts':[]})
        with self.assertRaisesRegex(ValueError,'does not exist'):rp.scan_blend(Path(tempfile.gettempdir())/'no-such-train.blend')
        with self.assertRaisesRegex(ValueError,'not an object project'):rp.import_project({'name':'x'})
        for key in ('bank_max_deg','speed_zones','depot'):self.assertNotIn(key,rp.new_plan())  # optional keys: old plans stay valid

class AutoStationTests(unittest.TestCase):
    def gaps(self,plan):
        L=rp.length(plan);ats=sorted(s['at_m'] for s in plan['stations']);return [(b-a)%L for a,b in zip(ats,ats[1:]+ats[:1])]
    def test_even_on_straights_and_clean(self):
        for base,count in ((rp.new_plan(),2),(rp.new_plan(),4),(rp.from_template('oval',cars=1),4),(rect_plan(),2)):
            plan=rp.auto_stations(base,count);L=rp.length(plan);self.assertEqual(len(plan['stations']),count)
            self.assertEqual([p for p in rp.validate(plan) if p['severity']=='error'],[]);self.assertFalse(problems(plan,text='on a bend'))
            self.assertGreaterEqual(min(self.gaps(plan)),.6*L/count,(count,self.gaps(plan)))
        two=rp.auto_stations(rp.new_plan(),2);self.assertAlmostEqual(self.gaps(two)[0],rp.length(two)/2,delta=rp.length(two)*.1)  # opposite each other
        shuttle=rect_plan(closed=False,points=[[0,0,0],[200,0,0]],signals='auto');out=rp.auto_stations(shuttle,3)
        ats=[s['at_m'] for s in out['stations']];self.assertLess(ats[0],40);self.assertGreater(ats[-1],160);self.assertEqual(problems(out,severity='error'),[])
        with self.assertRaisesRegex(ValueError,'at least two'):rp.auto_stations(shuttle,1)
    def test_cannot_fit_message(self):
        plan=rp.new_plan();plan['train']['cars']=3
        with self.assertRaisesRegex(ValueError,r'^Only \d+ stations? fits? on straight track with a 3-car train; shorten the train or add longer straights\.$'):rp.auto_stations(plan,9)
        tiny=rect_plan(points=[[0,0,0],[20,0,0],[20,20,0],[0,20,0]])
        with self.assertRaisesRegex(ValueError,'No station fits'):rp.auto_stations(tiny,1)
        with self.assertRaisesRegex(ValueError,'at least one'):rp.auto_stations(plan,0)
    def test_avoids_crossings(self):
        plan=rp.new_plan();plan['crossings']=[{'at_m':250,'warning_s':15,'road_width_m':6}]
        out=rp.auto_stations(plan,2);self.assertFalse(problems(out,text='crossing'.capitalize()));self.assertEqual(problems(out,severity='error'),[])

class SuggestFixTests(unittest.TestCase):
    def fixed(self,plan,text,where=None):
        found=problems(plan,where,text);self.assertTrue(found,f'{text!r} not raised: {rp.validate(plan)}');before=copy.deepcopy(plan)
        fix=rp.suggest_fix(plan,found[0]);self.assertIsNotNone(fix,found[0]);label,new=fix
        self.assertIsInstance(label,str);self.assertTrue(label);self.assertEqual(plan,before)  # the input is untouched
        left=[p for p in rp.validate(new) if text in p['message'] and (where is None or p.get('where')==where)]
        self.assertEqual(left,[],(label,left));return new
    def test_each_repair_clears_its_problem(self):
        base=rp.new_plan()
        def edit(fn):plan=copy.deepcopy(base);fn(plan);return plan
        self.fixed(edit(lambda p:p['stations'][0].update(at_m=95.0)),'on a bend')
        self.fixed(edit(lambda p:p['stations'][1].update(at_m=10.0)),'apart, less than')
        self.fixed(edit(lambda p:p['stations'][1].update(at_m=510.0)),'apart around the loop')
        self.fixed(edit(lambda p:p['stations'][1].update(at_m=9999.0)),'route is only','stations[1]')
        self.fixed(edit(lambda p:p['crossings'][0].update(at_m=2.0)),'under the train')
        self.fixed(edit(lambda p:p['crossings'][0].update(at_m=8.5,road_width_m=2)),'inside the platform')
        self.fixed(edit(lambda p:p['crossings'][0].update(at_m=9999.0)),'route is only','crossings[0]')
        self.fixed(edit(lambda p:p.update(signals=[9999])),'route is only','signals[0]')
        self.fixed(edit(lambda p:p['train'].update(trains=16)),'loop holds')
        self.fixed(edit(lambda p:p.update(closed=False) or p['train'].update(trains=2)),'only have one train')
        new=self.fixed(edit(lambda p:p['stations'][0].update(dwell_s=3)),'too short for the doors');self.assertEqual(new['stations'][0]['dwell_s'],6)
        self.fixed(edit(lambda p:p['crossings'][0].update(warning_s=2)),'warning time')
        new=self.fixed(edit(lambda p:p.update(schedule={**SCHEDULE,'every_minutes':10})),'one round trip takes');self.assertEqual(new['schedule']['every_minutes']%5,0)
        self.fixed(edit(lambda p:p.update(speed_zones=[{'from_m':500,'to_m':900,'speed_m_s':5}])),'route is only','speed_zones[0]')
        self.assertIsNone(rp.suggest_fix(base,{'severity':'error','message':'The route shape is invalid: x','where':'points'}))
    def test_placement_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=placement_game(Path(tmp))
            with patch.object(rp,'_game_root',lambda game=None:root):
                new=self.fixed(rect_plan(),'overlaps something already placed','placement')
                self.assertEqual(new['placement']['center'][2],0.0);self.assertNotEqual(new['placement']['center'][:2],[0,0])

class TemplateTests(unittest.TestCase):
    def test_every_template_is_clean_for_cars_and_stations(self):
        for t in rp.templates():
            sizes={}
            for cars in (1,2,3,4):
                for stations in ((2,3,4) if t['id']=='shuttle' else (1,2,3,4)):
                    plan=rp.from_template(t['id'],'T',cars=cars,stations=stations)
                    found=[p for p in rp.validate(plan) if p['severity']=='error' or 'bend' in p['message'] or 'too close together' in p['message']]
                    self.assertEqual(found,[],(t['id'],cars,stations));self.assertEqual(len(plan['stations']),stations)
                    sizes[cars,stations]=rp.length(plan)
            self.assertGreaterEqual(sizes[4,4],sizes[1,2])
        big=rp.from_template('oval',cars=4,stations=6);small=rp.from_template('oval',cars=1,stations=2);self.assertGreater(rp.length(big),rp.length(small))  # scaled up
        self.assertEqual(rp.from_template('shuttle',stations=1,trains=3)['train']['trains'],1)
        two=rp.from_template('rounded_rectangle',cars=2,stations=2,trains=3);self.assertEqual(problems(two,severity='error'),[]);self.assertEqual(two['train']['trains'],3)

class ImportTests(unittest.TestCase):
    def test_metro_loop_imports_and_validates(self):
        plan=rp.import_project(ROOT/'examples/metro-loop.json');config=json.loads((ROOT/'examples/metro-loop.json').read_text())
        self.assertEqual([p for p in rp.validate(plan) if p['severity']=='error'],[])
        self.assertEqual(plan['points'],config['path_m']);self.assertTrue(plan['closed']);self.assertEqual(plan['corner_radius_m'],25)
        self.assertEqual([(s['at_m'],s['name'],s['doors'],s['dwell_s']) for s in plan['stations']],[(0,'Park Street','left',20),(258.6,'Fens','left',20)])
        self.assertEqual(plan['crossings'],[{'at_m':140,'warning_s':15,'road_width_m':6}]);self.assertEqual(plan['signals'],[11,95,180,269.6,355,440])
        self.assertEqual((plan['train']['cars'],plan['train']['trains'],plan['train']['wheels'][-1]),(2,2,'wheel8'));self.assertTrue(Path(plan['train']['source']).is_absolute())
        self.assertEqual((plan['speed_m_s'],plan['max_accel_m_s2'],plan['max_lateral_m_s2'],plan['schedule']),(12,1.0,0.8,config['schedule']))
        self.assertEqual(plan['depot'],{'points':DEPOT,'from_station':0});self.assertEqual(plan['speed_zones'],config['speed_limits'])
        self.assertEqual((plan['bank_max_deg'],plan['bank_speed_m_s']),(4,10))
        o=plan['options'];self.assertEqual((o['track'],o['platforms'],o['lights'],o['flashers'],o['commuters'],o['moving_collision'],o['ground']),(True,True,True,True,2,True,False))
        c=rp.to_project(plan,'x/metro.routeplan.json')
        for key in ('follow_grade','bank_max_deg','bank_speed_m_s','speed_limits','schedule','trains','stations_m'):self.assertEqual(c[key],config[key] if key!='stations_m' else [0,258.6],key)
        self.assertEqual(c['depot'],config['depot']);Route(c)
        with self.assertRaisesRegex(ValueError,'not an object project'):rp.import_project(rp.new_plan())
        with self.assertRaisesRegex(ValueError,'does not exist'):rp.import_project(ROOT/'examples/no-such.json')

class GradeDepotZoneTests(unittest.TestCase):
    def test_grades_and_follow_grade(self):
        plan=rect_plan(points=[[0,0,0],[100,0,0],[100,50,5],[0,50,5]]);g=rp.grades(plan,5);at=lambda m:min(g,key=lambda q:abs(q[0]-m))[1]
        self.assertAlmostEqual(at(125),10,delta=.2);self.assertAlmostEqual(at(275),-10,delta=.2);self.assertAlmostEqual(at(50),0)
        self.assertTrue(problems(plan,'points','climbs 10.0%',severity='warning'));self.assertTrue(rp.to_project(plan,'x.json')['follow_grade'])
        self.assertNotIn('follow_grade',rp.to_project(rect_plan(),'x.json'));self.assertEqual(rp.grades(rect_plan()),[])
        gentle=rect_plan(points=[[0,0,0],[100,0,0],[100,50,1],[0,50,1]]);self.assertFalse(problems(gentle,text='climbs'))
        banked=rect_plan(bank_max_deg=4);c=rp.to_project(banked,'x.json');self.assertEqual((c['bank_max_deg'],c['bank_speed_m_s']),(4.0,12));Route(c)
        self.assertTrue(problems(rect_plan(bank_max_deg=9),'bank_max_deg',severity='error'));self.assertNotIn('bank_max_deg',rp.to_project(rect_plan(bank_max_deg=0),'x.json'))
    def test_speed_zones(self):
        plan=rect_plan(speed_zones=[{'from_m':60,'to_m':120,'speed_m_s':3}]);c=rp.to_project(plan,'x.json')
        self.assertEqual(c['speed_limits'],[{'from_m':60,'to_m':120,'speed_m_s':3}]);self.assertEqual(problems(plan,severity='error'),[])
        self.assertGreater(Route(c).frames,Route(rp.to_project(rect_plan(),'x.json')).frames)  # the slow zone lengthens the trip
        for zone,text in (({'from_m':120,'to_m':60,'speed_m_s':3},'start before'),({'from_m':60,'to_m':999,'speed_m_s':3},'route is only'),
                          ({'from_m':60,'to_m':120,'speed_m_s':0},'positive'),({'from_m':60},'needs from_m')):
            self.assertTrue(problems(rect_plan(speed_zones=[zone]),'speed_zones[0]',text,'error'),text)
        moved=copy.deepcopy(plan);moved['points'][0]=[-20,0,0];self.assertAlmostEqual(rp.rescale_marks(plan,moved)['speed_zones'][0]['from_m'],80)
    def test_depot(self):
        plan=rp.new_plan();plan['train']['trains']=2;plan.update(depot={'points':copy.deepcopy(DEPOT),'from_station':0},schedule=SCHEDULE)
        self.assertEqual(problems(plan,severity='error'),[]);self.assertFalse(problems(plan,'depot'))
        line=rp.depot_polyline(plan);self.assertGreater(len(line),3);self.assertTrue(all(len(p)==3 for p in line))
        self.assertLess(rp.nearest(plan,*line[0][:2])[1],.01);self.assertAlmostEqual(math.dist(line[-1],DEPOT[-1]),0,places=6)  # junction on the loop, ends at the last point
        self.assertEqual(rp.to_project(plan,'x.json')['depot'],{'path_m':DEPOT,'from_station':0});self.assertNotIn('depot',rp.to_project(rp.new_plan(),'x.json'))
        self.assertTrue(problems({**plan,'schedule':None},'depot','never used','warning'))
        short={**plan,'depot':{'points':[[30,-43,0],[50,-46,0]],'from_station':0}};self.assertTrue(problems(short,'depot','Depot:','error'));self.assertEqual(rp.depot_polyline({**plan,'depot':None}),[])
        self.assertTrue(problems({**plan,'depot':{'points':DEPOT,'from_station':5}},'depot','branch off','error'))
        self.assertTrue(problems({**plan,'closed':False,'train':{**plan['train'],'trains':1}},'depot','needs a loop','error'))
        self.assertTrue(problems({**plan,'depot':{'points':[],'from_station':0}},'depot','corner point','error'))

@unittest.skipUnless(BLENDER and Path(BLENDER).is_file() and rp.DEFAULT_SOURCE.is_file(),'Blender is not configured or the UserTrain source is missing')
class ScanBlendTests(unittest.TestCase):
    def test_user_train_roles_and_cache(self):
        import time
        with tempfile.TemporaryDirectory() as tmp,patch.object(rp,'SCAN_CACHE',Path(tmp)/'scans'):
            lines=[];result=rp.scan_blend(rp.DEFAULT_SOURCE,emit=lines.append);self.assertTrue(lines)
            self.assertEqual(result['roles'],{'body':['trainbody'],'doors':['door'],'wheels':[f'wheel{i}' for i in range(1,9)]})
            self.assertAlmostEqual(result['car_length_m'],12,delta=.5);self.assertEqual(len(result['meshes']),10)
            self.assertTrue(all(set(m)=={'name','size_m','center_m'} and len(m['size_m'])==3 for m in result['meshes']))
            start=time.monotonic();self.assertEqual(rp.scan_blend(rp.DEFAULT_SOURCE),result);self.assertLess(time.monotonic()-start,.5)  # cached by file hash
    def test_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            text=Path(tmp)/'train.txt';text.write_text('x')
            with self.assertRaisesRegex(ValueError,'not a .blend'):rp.scan_blend(text)
            config=Path(tmp)/'config.json';config.write_text('{}');fake=Path(tmp)/'t.blend';fake.write_bytes(b'BLENDER')
            import pipeline
            with patch.object(pipeline,'CONFIG',config),patch.object(rp,'SCAN_CACHE',Path(tmp)/'scans'):
                with self.assertRaisesRegex(ValueError,'Blender is not configured'):rp.scan_blend(fake)

class GuessRoleTests(unittest.TestCase):
    def test_unnamed_meshes(self):
        meshes=[{'name':'Cube','size_m':[2.4,14,3],'center_m':[0,0,1.5]},{'name':'Plane','size_m':[.05,1.2,2],'center_m':[1.22,2,1.4]},
                {'name':'Plane.001','size_m':[.05,1.2,2],'center_m':[1.22,-2,1.4]},{'name':'Roof','size_m':[2,10,.4],'center_m':[0,0,3.1]}]
        meshes+=[{'name':f'Cylinder.{k:03d}','size_m':[.1,.8,.8],'center_m':[1,y,.4]} for k,y in enumerate((-5,-4,4,5))]
        g=rp.guess_roles(meshes);self.assertEqual(g['roles'],{'body':['Cube','Roof'],'doors':['Plane','Plane.001'],'wheels':[f'Cylinder.{k:03d}' for k in range(4)]})
        self.assertAlmostEqual(g['car_length_m'],14)

class PlacementTests(unittest.TestCase):
    def test_fabricated_plugins(self):
        with tempfile.TemporaryDirectory() as tmp:
            game=placement_game(Path(tmp));plan=rect_plan()
            found={c['plugin']:c['reason'] for c in rp.placement_conflicts(plan,game)}
            self.assertEqual(set(found),{'FAPObj_Other.esp','FAPAnimationLab.esp'});self.assertIn('floor',found['FAPAnimationLab.esp'])
            plan['options']['ground']=False;self.assertEqual([c['plugin'] for c in rp.placement_conflicts(plan,game)],['FAPObj_Other.esp'])  # builds on the floor
            plan['placement']['identifier']='Other';self.assertEqual(rp.placement_conflicts(plan,game),[])  # its own earlier install
            demo=rect_plan();demo['options']['ground']=False;demo['placement']['center']=[20000,-1000,0]
            self.assertEqual([c['plugin'] for c in rp.placement_conflicts(demo,game)],[rp.DEMO_PLUGIN])
            shape=next(s for n,s,_ in rp._others(demo,game) if n==rp.DEMO_PLUGIN);self.assertEqual(shape[0],'circle')
            self.assertAlmostEqual(shape[1][0],20000,delta=1);self.assertAlmostEqual(shape[1][2],3000+rp.DEMO_MARGIN_UNITS,delta=1)
            plan=rect_plan();free=rp.free_center(plan,game);self.assertTrue(free['moved']);self.assertEqual(free['conflicts'],[])
            moved=copy.deepcopy(plan);moved['placement']['center']=free['center'];self.assertEqual(rp.placement_conflicts(moved,game),[]);self.assertEqual(free['center'][2],0.0)
            self.assertEqual(rp.free_center(moved,game),{'center':free['center'],'moved':False,'conflicts':[]})
            with patch.object(rp,'_game_root',lambda game=None:Path(game) if game else Path(tmp)):
                self.assertTrue(problems(rect_plan(),'placement',severity='warning'));self.assertFalse(problems(moved,'placement'))
            (game/'Data/FAPAnimationLab.esp').unlink();self.assertEqual(rp.placement_conflicts(rect_plan(),game),[])  # tolerates missing plugins
            self.assertEqual(rp.placement_conflicts(rect_plan(),Path(tmp)/'none'),[])

    @unittest.skipUnless((REAL_GAME/'Data/FAPObj_FAPMetro.esp').is_file() and (REAL_GAME/'Data'/rp.DEMO_PLUGIN).is_file() and (REAL_GAME/'Data/FAPAnimationLab.esp').is_file(),
                         'FAPMetro, FAPTrainDemo or FAPAnimationLab is not installed')
    def test_installed_metro_and_demo(self):
        plan=rp.new_plan('Probe');plan['options']['ground']=False
        shape=next(s for n,s,_ in rp._others(plan,REAL_GAME) if n==rp.DEMO_PLUGIN);cx,cy,r=shape[1]
        self.assertAlmostEqual(cx,-65,delta=100);self.assertAlmostEqual(cy,5000,delta=100);self.assertTrue(6900<r<7600,r)  # path markers at 7000 plus the station lights beside them
        self.assertIn(rp.DEMO_PLUGIN,[c['plugin'] for c in rp.placement_conflicts(plan,REAL_GAME)])
        plan['placement']['center']=[-65,-9000,0];self.assertIn('FAPObj_FAPMetro.esp',[c['plugin'] for c in rp.placement_conflicts(plan,REAL_GAME)])
        free=rp.free_center(plan,REAL_GAME);self.assertTrue(free['moved']);plan['placement']['center']=free['center']
        self.assertEqual(rp.placement_conflicts(plan,REAL_GAME),[])
        metro=rp.import_project(ROOT/'examples/metro-loop.json');self.assertNotIn('FAPObj_FAPMetro.esp',[c['plugin'] for c in rp.placement_conflicts(metro,REAL_GAME)])

SAMPLE_LOG='''[11/11/2026 - 10:00:00AM] Papyrus log opened (PC)
[11/11/2026 - 10:00:05AM] FAP_TRAIN|depart|0|0|12.5
[11/11/2026 - 10:00:30AM] FAP_TRAIN|arrive|1|1|40.0
[11/11/2026 - 10:00:50AM] FAP_TRAIN|depart|1|1|60.0
[11/11/2026 - 10:01:20AM] FAP_TRAIN|arrive|0|0|95.5
[11/11/2026 - 10:01:25AM] FAP_TRAIN|park|Line|3|100.0
[11/11/2026 - 10:01:26AM] error: Cannot call Play() on a None object, aborting function call
stack:
	[FAPObj_Line (0E000800)].FAPTrain_Line.OnTimer() - "FAPTrain_Line.psc" Line 120
[11/11/2026 - 10:01:27AM] error: Unrelated vanilla problem
stack:
	[Item 1 in container].WorkshopScript.Foo() - "WorkshopScript.psc" Line 9
[11/11/2026 - 10:02:00AM] Log closed
'''

class ReportTests(unittest.TestCase):
    def test_papyrus_report(self):
        r=ts.parse_papyrus(SAMPLE_LOG,'Line',exit_code=0)
        self.assertEqual(set(r),{'seconds','departures','arrivals','parked','errors','crashed','lines'})
        self.assertEqual((r['departures'],r['arrivals'],r['parked'],r['crashed'],r['seconds']),(2,2,1,False,87.5))
        self.assertEqual(len(r['errors']),1);self.assertIn('Cannot call Play()',r['errors'][0]);self.assertEqual(r['lines'][0],'FAP_TRAIN|depart|0|0|12.5')
        self.assertTrue(ts.parse_papyrus(SAMPLE_LOG.replace('Log closed','x'),'Line')['crashed']);self.assertTrue(ts.parse_papyrus(SAMPLE_LOG,'Line',exit_code=3)['crashed'])
        lines=ts.report_summary(r);self.assertEqual(len(lines),2);self.assertIn('2 departure',lines[0]);self.assertIn('1 script error',lines[1])
        self.assertEqual(ts.parse_papyrus('','Line')['departures'],0)

class StatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name);self.game=root/'game';(self.game/'Data').mkdir(parents=True)
        (self.game/'Data/FAPAnimationLab.esp').write_bytes(b'esp');(root/'train.blend').write_bytes(b'blend');self.calls=[]
        self.plan=rect_plan(name='Line');self.plan['train']['source']=str(root/'train.blend');self.plan['placement'].update(identifier='Line',center=[1000,2000,300])
        self.plan_path=root/'lines/Line.routeplan.json';self.plan_path.parent.mkdir();self.settings=root/'settings'
        log=self.settings/'Logs/Script/Papyrus.0.log';log.parent.mkdir(parents=True);log.write_text(SAMPLE_LOG)
        ts._GAME_CHECK['at']=-1e9
    def tearDown(self):self.tmp.cleanup();ts._GAME_CHECK['at']=-1e9
    def build(self,project,emit=print):
        self.calls.append('build');output=Path(object_project.project_config(project)['output']);output.mkdir(parents=True,exist_ok=True)
        (output/'object-manifest.json').write_text(json.dumps({'config_sha256':installation.digest(project)}));return {'platforms':[]}
    def stage(self,project,source,cell,identifier,center):
        self.calls.append('stage');output=Path(object_project.project_config(project)['output']);plugin=output/f'FAPObj_{identifier}.esp';plugin.write_bytes(b'esp')
        (output/'object-plan.json').write_text(json.dumps({'plugin':str(plugin),'identifier':identifier,'cell':cell,'center':list(center),'source_plugin':str(source)}))
        return {'plugin':str(plugin),'warnings':[]}
    def install(self,plan_path):
        self.calls.append('install');(self.game/'Data/FAPObj_Line.esp').write_bytes(b'esp')
        receipt=Path(self.tmp.name)/f'receipt{len(self.calls)}.json';receipt.write_text(json.dumps({'state':'installed'}));return {'receipt':str(receipt)}
    def patches(self):
        session={'state':'restored','settings':str(self.settings),'started':0,'restored_at':120.0,'exit_code':0}
        return (patch.object(object_project,'GAME',self.game),patch.object(object_project,'build',self.build),patch.object(object_project,'stage',self.stage),
                patch.object(object_project,'install',self.install),patch.object(test_session,'running_games',return_value=[]),patch.object(test_session,'run',return_value=session))
    def test_status_transitions_and_playtest(self):
        empty={'saved':False,'built':False,'staged':False,'installed':False,'stale':False,'game_running':False,'plugin':None,'teleport':None,'build_folder':None}
        a,b,c,d,e,f=self.patches()
        with a,b,c,d,e,f:
            self.assertEqual(ts.status(self.plan_path),empty);self.assertEqual(ts.status(None),empty)
            rp.save(self.plan,self.plan_path);s=ts.status(self.plan_path);self.assertEqual(set(s),set(empty));self.assertTrue(s['saved']);self.assertFalse(s['built'])
            ts.setup(self.plan_path,emit=lambda l:None);s=ts.status(self.plan_path)
            self.assertEqual((s['built'],s['staged'],s['installed'],s['stale']),(True,True,False,False));self.assertTrue(s['plugin'].endswith('FAPObj_Line.esp'))
            self.assertTrue(Path(s['build_folder']).is_dir());self.assertEqual(s['teleport']['bat'],'Line')
            changed=rp.load(self.plan_path);changed['speed_m_s']=10;rp.save(changed,self.plan_path);self.assertTrue(ts.status(self.plan_path)['stale'])
            rp.save(self.plan,self.plan_path);self.assertFalse(ts.status(self.plan_path)['stale'])
            moved=rp.load(self.plan_path);moved['placement']['center']=[0,0,0];rp.save(moved,self.plan_path);self.assertTrue(ts.status(self.plan_path)['stale'])  # needs restaging
            rp.save(self.plan,self.plan_path);self.calls=[];lines=[]
            result=ts.setup(self.plan_path,emit=lines.append,playtest=True);self.assertEqual(self.calls,['build','stage','install'])
            self.assertTrue(result['installed']);report=result['playtest']['report'];self.assertEqual((report['departures'],report['arrivals'],report['seconds']),(2,2,120.0))
            self.assertTrue(any(l.startswith('Playtest: 120 s') for l in lines));self.assertTrue(ts.status(self.plan_path)['installed'])
            self.calls=[];again=ts.setup(self.plan_path,emit=lambda l:None,playtest=True);self.assertEqual(self.calls,[])  # installed and fresh: no rebuild
            self.assertEqual(again['playtest']['report']['parked'],1)
            self.plan_path.write_text('{broken');self.assertEqual(ts.status(self.plan_path),empty)

if __name__=='__main__':unittest.main()
