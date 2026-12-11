"""Train runtime: schedule maths, VMAD, generated Papyrus and staging into a fake game root (no Blender, never live Data)."""
import json,math,struct,tempfile,unittest,zlib
from pathlib import Path
import sys
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import train_runtime as tr,object_project,installation,test_session
from object_route import Route
from game_test.plugin_records import Record,records,packed,group,sub,zstr
from pipeline import game_directory
GAME=game_directory();COMPILER=GAME/'Papyrus Compiler/PapyrusCompiler.exe';ESM=GAME/'Data/Fallout4.esm'
ROUTE={'path_m':[[0,-40,0],[60,-40,0],[60,40,0],[-60,40,0],[-60,-40,0]],'route_type':'loop','stations_m':[0,140],
       'station_dwell_s':[10,12],'station_doors':['left','right'],'speed_m_s':10,'max_accel_m_s2':1.0}
SCHEDULE={'first_departure':'06:00','every_minutes':60,'last_departure':'23:00'}
STOPS=[{'station':0,'arrive_s':0,'depart_s':10},{'station':1,'arrive_s':40,'depart_s':50},{'station':2,'arrive_s':80,'depart_s':90}]

class ScheduleTests(unittest.TestCase):
    def test_clock_parsing_and_formatting(self):
        self.assertEqual(tr.clock_minutes('06:30'),390);self.assertEqual(tr.clock_minutes('0:05'),5)
        for bad in ('24:00','12:60','6.30',None):
            with self.assertRaisesRegex(ValueError,'HH:MM'):tr.clock_minutes(bad)
        self.assertEqual(tr.clock_text(390.9),'06:30');self.assertEqual(tr.clock_text(1440+65),'01:05');self.assertEqual(tr.clock_text(0),'00:00')

    def test_slots_service_hours_and_cycle_validation(self):
        plan=tr.schedule(SCHEDULE,120)
        self.assertEqual(len(plan['slots']),18);self.assertEqual((plan['slots'][0],plan['slots'][-1]),(360,1380))
        self.assertIn('TimeScale 30.0',plan['warnings'][0])  # 60 game min * 60 / 120 s
        self.assertEqual(tr.schedule({**SCHEDULE,'every_minutes':45,'last_departure':'08:00'},60)['slots'],[360,405,450])
        with self.assertRaisesRegex(ValueError,'shorter than the loop'):tr.schedule({**SCHEDULE,'every_minutes':30},120)  # 120 s = 40 game min
        tr.schedule({**SCHEDULE,'every_minutes':40},120)
        for bad,message in (({**SCHEDULE,'last_departure':'05:00'},'before first'),({**SCHEDULE,'every_minutes':0},'positive'),
                            ({'first_departure':'06:00'},'exactly'),({**SCHEDULE,'extra':1},'exactly')):
            with self.assertRaisesRegex(ValueError,message):tr.schedule(bad,60)

    def test_next_slot_and_grace(self):
        plan=tr.schedule(SCHEDULE,120)
        for now,wait in ((0,360),(330,30),(360,0),(361,59),(1380,0),(1381,1440+360-1381),(1430,370)):
            self.assertAlmostEqual(tr.next_slot_minutes(plan,now),wait,msg=now)
        grace=tr.game_minutes(tr.SLOT_GRACE_S,20)
        self.assertAlmostEqual(tr.slot_wait(plan,360.25,20),-.25)  # a slot that began 0.75 real s ago is still due
        self.assertAlmostEqual(tr.slot_wait(plan,360+grace+.1,20),60-grace-.1)
        self.assertAlmostEqual(tr.slot_wait(plan,10,20),350)
        self.assertAlmostEqual(tr.minute_of_day(12.25),360)

    def test_next_departure_and_wait_text(self):
        self.assertEqual(tr.next_departure(STOPS,120,1,phase=20),(30,2))
        self.assertEqual(tr.next_departure(STOPS,120,0,phase=20),(110,1))  # continuous: next cycle
        self.assertEqual(tr.next_departure(STOPS,120,0,phase=20,slot_seconds=300),(310,1))  # scheduled: after the next slot
        self.assertEqual(tr.next_departure(STOPS,120,2,phase=-1.0,slot_seconds=15),(105,0))  # parked
        self.assertEqual([tr.wait_text(s) for s in (0.2,59.1,119.5,121)],['1 s','60 s','2 min','3 min'])

    def test_board_departures_cross_midnight_and_service_hours(self):
        plan=tr.schedule({'first_departure':'06:00','every_minutes':60,'last_departure':'23:00'},120)
        # depart_s 90 at TimeScale 20 is 30 game minutes after the slot.
        self.assertEqual(tr.board_departures(STOPS,2,plan,600,20),[(630,0),(690,0),(750,0)])
        late=tr.board_departures(STOPS,2,plan,1395,20)
        self.assertEqual([(tr.clock_text(t),n) for t,n in late],[('23:30',0),('06:30',0),('07:30',0)])
        plan=tr.schedule({'first_departure':'23:00','every_minutes':60,'last_departure':'23:00'},120)
        self.assertEqual(tr.board_departures(STOPS,2,plan,1435,20),[(1440+1410,0)])  # one slot a day: tomorrow's
        # 360 s after yesterday's 23:00 slot is 01:00 today (120 game minutes at TimeScale 20).
        self.assertEqual([t for t,_ in tr.board_departures([{**s,'depart_s':s['depart_s']*4} for s in STOPS],2,plan,5,20)],[60,1500,2940])

class VmadTests(unittest.TestCase):
    def test_round_trip_all_property_kinds(self):
        scripts=[('FAPTrain_Demo',[('DoorChime','object',0x0009B557),('Name','string','Central'),('StationIndex','int',-3),
                  ('Radius','float',1050.5),('Scheduled','bool',True),('Boards','object[]',[0x01000801,0x01000802])]),('Other',[])]
        raw=tr.vmad(scripts);self.assertEqual(raw[:6],struct.pack('<HHH',6,2,2))
        self.assertEqual(tr.decode_vmad(raw),scripts)
        # Same bytes as the hand-written object property in FAPTrainDemo/build_plugin.py.
        self.assertTrue(tr.vmad([('S',[('P','object',0x11)])]).endswith(b'\x01\x00P\x01\x01'+struct.pack('<HhI',0,-1,0x11)))

class RuntimeFixture:
    def runtime(self,schedule=None,**extra):
        config={**ROUTE,**extra}
        if schedule:config['schedule']=schedule
        return tr.settings(config,Route(config))

class ScriptTests(RuntimeFixture,unittest.TestCase):
    def test_settings_validate_names_radius_and_sounds(self):
        runtime=self.runtime(station_names=['North','South'],announce_radius_m=20,sounds={'doors':'X'})
        self.assertEqual(runtime['station_names'],['North','South']);self.assertEqual(runtime['sounds']['doors'],'X')
        self.assertEqual(runtime['sounds']['arrival'],tr.DEFAULT_SOUNDS['arrival'])
        stop=runtime['stops'][0];self.assertAlmostEqual(stop['door_close_s'],1.2+3);self.assertTrue(stop['doors'])
        self.assertEqual(self.runtime()['station_names'],['Station 1','Station 2'])
        for extra,message in (({'station_names':['One']},'one name per station'),({'station_names':['A"','B']},'quotes'),
                              ({'announce_radius_m':0},'announce_radius_m'),({'sounds':{'whistle':'X'}},'sounds maps'),({'sound_events':'no'},'sound_events')):
            with self.assertRaisesRegex(ValueError,message):self.runtime(**extra)

    @unittest.skipUnless(COMPILER.is_file(),'Papyrus compiler not installed')
    def test_generated_scripts_compile_scheduled_and_continuous(self):
        from production_authoring import compile_script
        with tempfile.TemporaryDirectory() as tmp:
            for label,schedule in (('Loop',None),('Timed',SCHEDULE)):
                runtime=self.runtime(schedule,station_names=['North','South'])
                for name,text in tr.sources(label,runtime):
                    self.assertIn('Scriptname '+name,text)
                    path=Path(tmp)/(name+'.psc');path.write_text(text);compiled=compile_script(path,Path(tmp))
                    self.assertEqual(compiled.read_bytes()[:4],bytes.fromhex('dec057fa'))
            full=self.runtime(SCHEDULE,station_names=['North','South'],commuters={'per_platform':2});route=Route({**ROUTE,'commuters':{}})
            cycle=full['cycle_seconds'];places=tr.platforms(route,{},70)
            tr.features(full,{**ROUTE,'commuters':{'per_platform':2}},route,{'crossings':[crossing(cycle)],'trains':2,'depot':DEPOT},places,[20,20])
            self.assertTrue(full['events'] and full['depot'] and full['commuters'])
            for name,text in tr.sources('Full',full):
                path=Path(tmp)/(name+'.psc');path.write_text(text);self.assertEqual(compile_script(path,Path(tmp)).read_bytes()[:4],bytes.fromhex('dec057fa'))
            controller=tr.controller_source('Timed',runtime)
            self.assertIn('Bool Property Depot = false',controller);self.assertIn('SoundTime = new Float[0]',controller)
            for expected in ('Bool Property Scheduled = true','Float Property EveryMinutes = 60.0000','FAP_TRAIN|arrive|','FAP_TRAIN|depart|',
                             'PlayGamebryoAnimation("FAPObjectParked"','GetFormFromFile(0x3A, "Fallout4.esm")','StationNames[1] = "South"'):
                self.assertIn(expected,controller)

BASE={'route_type':'loop','stations_m':[0,100],'station_dwell_s':[10,10],'station_doors':['left','left'],'speed_m_s':10,'max_accel_m_s2':1.0}
TIGHT={**BASE,'path_m':[[0,-40,0],[60,-40,0],[60,40,0],[-60,40,0],[-60,-40,0]],'corner_radius_m':20}
GENTLE={**BASE,'path_m':[[0,-250,0],[250,-250,0],[250,250,0],[-250,250,0],[-250,-250,0]],'corner_radius_m':120}
DEPOT={'path_m':[[0,-40,0],[0,-80,0]],'slots':[{'train':0,'offset_m':0}],'to_sequence':'FAPObjectToDepot','from_sequence':'FAPObjectFromDepot',
       'stabled_sequence':'FAPObjectStabled','to_seconds':30.0,'from_seconds':40.0,'junction_m':5.0}

def crossing(cycle):
    # Fabricated like the exporter's crossings[]: two passes, the second lowered interval wrapping the cycle seam.
    return {'name':'FAPCrossing01','at_m':70.0,'warning_s':15.0,'lowered_intervals_s':[[20.0,40.0],[cycle-5.0,cycle]],'bell_empty':'FAPCrossing01_Bell'}

class EventTrackTests(unittest.TestCase):
    def track(self,config,manifest):
        route=Route(config);runtime=tr.settings(config,route)
        return route,runtime,tr.event_track(config,route,manifest,runtime['stops'],runtime['cycle_seconds'],len(route.stations))

    def test_horn_bell_and_rolling_pairs(self):
        route=Route(TIGHT);cycle=route.timetable()['cycle_seconds']
        _,runtime,(events,speakers,channels)=self.track(TIGHT,{'crossings':[crossing(cycle)]})
        horn=[e for e in events if e[2]==1];bell=[e for e in events if e[2]==2]
        # The horn sounds at the start of each lowered interval: warning_s before the train reaches the crossing.
        self.assertEqual([round(e[0],6) for e in horn],[20.0,round(cycle-5.0,6)]);self.assertTrue(all(e[1]==tr.PLAY for e in horn))
        self.assertEqual([(round(e[0],6),e[1]) for e in bell],[(20.0,tr.START),(40.0,tr.STOP),(round(cycle-5,6),tr.START),(round(cycle,6),tr.STOP)])
        self.assertEqual(speakers[2][0],'Crossing01');self.assertEqual(speakers[2][1],route.point(70.0)[0]);self.assertEqual(channels,2)
        # With occupied intervals the horn leads the train by warning_s.
        _,_,(events,_,_)=self.track(TIGHT,{'crossings':[{**crossing(cycle),'occupied_intervals_s':[[35.0,38.0]]}]})
        self.assertEqual([e[0] for e in events if e[2]==1],[20.0])
        # Rolling: per leg start at departure (speaker of the station left), hand over mid-leg, stop at arrival.
        rolling=[e for e in events if e[2]==0];stops=runtime['stops'];self.assertEqual(len(rolling),4*len(stops))
        for i,stop in enumerate(stops):
            arrive=stops[i+1]['arrive_s'] if i+1<len(stops) else cycle;middle=(stop['depart_s']+arrive)/2;there=stops[(i+1)%len(stops)]['station']
            for want in ((stop['depart_s'],tr.START,stop['station']),(middle,tr.STOP,stop['station']),(middle,tr.START,there),(arrive,tr.STOP,there)):
                self.assertTrue(any(abs(e[0]-want[0])<1e-6 and e[1]==want[1] and e[3]==want[2] for e in rolling),want)
        # Same-time events stop before they start, so a hand-over never leaves two loops on one channel.
        for a,b in zip(events,events[1:]):
            if abs(a[0]-b[0])<1e-6 and a[4]==b[4]>=0:self.assertLessEqual(a[1]!=tr.STOP,b[1]!=tr.STOP)

    def test_second_train_is_shifted_and_split_at_the_seam(self):
        route=Route(TIGHT);cycle=route.timetable()['cycle_seconds']
        _,_,(one,_,_)=self.track(TIGHT,{});_,_,(two,_,channels)=self.track(TIGHT,{'trains':2})
        self.assertEqual(channels,2);second=[e for e in two if e[2]==0 and e[4]==1]
        self.assertGreaterEqual(len(second),4*2);self.assertTrue(all(0<=e[0]<=cycle for e in two))
        starts=sum(e[1]==tr.START for e in second);self.assertEqual(starts,sum(e[1]==tr.STOP for e in second))
        first=next(e for e in one if e[2]==0 and e[1]==tr.START)[0];self.assertTrue(any(abs(e[0]-((first-cycle/2)%cycle))<1e-6 and e[1]==tr.START for e in second))

    def test_squeal_on_tight_curves_only(self):
        route,_,(events,speakers,_)=self.track(TIGHT,{})
        squeal=[e for e in events if e[2]==3];self.assertEqual(len(squeal),4)
        for e in squeal:self.assertTrue(speakers[e[3]][0].startswith('Squeal'))
        # The first curve starts 40 m along the 60 m first side (20 m corner radius).
        self.assertAlmostEqual(tr.squeal_entries(route)[0][1],40,delta=1);self.assertEqual(speakers[2][1],route.point(tr.squeal_entries(route)[0][1])[0])
        _,_,(events,speakers,_)=self.track(GENTLE,{});self.assertFalse([e for e in events if e[2]==3]);self.assertEqual(len(speakers),2)
        _,_,(events,_,_)=self.track({**TIGHT,'squeal_radius_m':10},{});self.assertFalse([e for e in events if e[2]==3])

    def test_depot_settings_and_load_state(self):
        plan=tr.schedule(SCHEDULE,120);self.assertIsNone(tr.depot_settings({'depot':DEPOT},None));self.assertIsNone(tr.depot_settings({},plan))
        self.assertEqual(tr.depot_settings({'depot':DEPOT},plan)['to_seconds'],30.0)
        with self.assertRaisesRegex(ValueError,'FAP'):tr.depot_settings({'depot':{**DEPOT,'to_sequence':'Bad Name'}},plan)
        with self.assertRaisesRegex(ValueError,'positive'):tr.depot_settings({'depot':{**DEPOT,'from_seconds':0}},plan)
        # 100 real s at TimeScale 20 is 33.3 game minutes: 05:00 is stabled, 05:30 already inside the from-depot window.
        self.assertEqual(tr.depot_state_on_load(plan,300,20,40),'stabled');self.assertEqual(tr.depot_state_on_load(plan,330,20,40),'parked')
        self.assertEqual(tr.depot_state_on_load(plan,700,20,40),'parked');self.assertEqual(tr.depot_state_on_load(plan,1420,20,40),'stabled')

    def test_commuter_settings_and_layout(self):
        self.assertIsNone(tr.commuter_settings({}));self.assertEqual(tr.commuter_settings({'commuters':{}}),(2,list(tr.DEFAULT_COMMUTER_TEMPLATES)))
        self.assertEqual(tr.commuter_settings({'commuters':{'per_platform':3,'template':'X'}}),(3,['X']))
        for bad in ({'per_platform':0},{'per_platform':True},{'template':''},{'colour':1}):
            with self.assertRaises(ValueError):tr.commuter_settings({'commuters':bad})
        places=[(0.0,0.0,70.0,0.0,'left'),(700.0,0.0,70.0,math.pi,'right')];people=tr.commuter_layout(places,[20,20],2,70)
        self.assertEqual([p['home'] for p in people],[0,0,1,1]);self.assertEqual([p['boards'] for p in people],[True,False,True,False])
        # Spread along the platform (local +Y at yaw 0), 3 m apart, facing the track (+X for a left platform at yaw 0).
        self.assertAlmostEqual(people[0]['position'][1],-105);self.assertAlmostEqual(people[1]['position'][1],105);self.assertAlmostEqual(people[0]['yaw'],-math.pi/2)
        self.assertAlmostEqual(people[2]['offsets'][1][1],105,places=5);self.assertEqual(len(people[0]['offsets']),2)
        with self.assertRaisesRegex(ValueError,'Papyrus array'):tr.commuter_layout(places*10,[20]*20,8,70)

class StagingTests(RuntimeFixture,unittest.TestCase):
    def fixture(self,root,manifest_extra=None,**extra):
        data=root/'game/Data';data.mkdir(parents=True);(root/'studio').mkdir()
        sndr=[Record(b'SNDR',0x100+i,0,sub('EDID',zstr(e))) for i,e in enumerate((*tr.DEFAULT_SOUNDS.values(),'CustomHorn'))]
        npcs=[Record(b'NPC_',0x300+i,0,sub('EDID',zstr(e))) for i,e in enumerate((*tr.DEFAULT_COMMUTER_TEMPLATES,'CustomCommuter'))]
        squeezed=sub('EDID',zstr('PackedChime'));squeezed=struct.pack('<I',len(squeezed))+zlib.compress(squeezed)
        # packed() clears the compression flag, so the compressed record is written by hand.
        compressed=struct.pack('<4sIII',b'SNDR',len(squeezed),0x40000,0x200)+bytes(8)+squeezed
        (data/'Fallout4.esm').write_bytes(packed(Record(b'TES4',0,1,sub('HEDR',struct.pack('<fII',1,len(sndr)+1,0x800))))+group(b'SNDR',0,b''.join(map(packed,sndr))+compressed)
            +group(b'NPC_',0,b''.join(map(packed,npcs))))
        cell=Record(b'CELL',0x01000800,0,sub('EDID',zstr('FAPTestCell'))+sub('DATA',struct.pack('<H',1)))
        (data/'Parent.esp').write_bytes(packed(Record(b'TES4',0,0,sub('HEDR',struct.pack('<fII',1,1,0x801))+sub('MAST',zstr('Fallout4.esm'))+sub('DATA',b'\0'*8)))+group(b'CELL',0,packed(cell)))
        # Only the second board candidate exists (loose), so staging must fall back to it.
        mesh=data/'Meshes'/tr.BOARD_MESHES[1][0].replace('\\','/');mesh.parent.mkdir(parents=True);mesh.write_bytes(b'nif')
        source=root/'source.blend';source.write_bytes(b'blend');project=root/'project.json'
        project.write_text(json.dumps({'source':'source.blend','output':'output',**ROUTE,'station_names':['North','South'],**extra}))
        output=root/'output';output.mkdir()
        for name in ('AnimatedObject.nif','Stations.nif'):(output/name).write_bytes(name.encode())
        platform={'station':0,'side':'right','center_units':[350.0,-2800.0,40.0],'yaw_rad':0.5,'length_m':40,'top_units':70.0}
        manifest={'model':str(output/'AnimatedObject.nif'),'station_model':str(output/'Stations.nif'),'config_sha256':installation.digest(project),
                  'source_sha256':installation.digest(source),'model_sha256':installation.digest(output/'AnimatedObject.nif'),
                  'station_sha256':installation.digest(output/'Stations.nif'),'platforms':[platform],**(manifest_extra or {})}
        (output/'object-manifest.json').write_text(json.dumps(manifest))
        return data,project,output,platform

    def patches(self,data):
        return (patch.object(object_project,'GAME',data.parent),patch.object(installation,'ROOT',data.parent.parent/'studio'),
                patch.object(test_session,'running_games',return_value=[]),patch.object(object_project,'enabled_lists',return_value={}))

    @unittest.skipUnless(COMPILER.is_file(),'Papyrus compiler not installed')
    def test_stage_writes_parseable_records_and_install_guards_scripts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);data,project,output,platform=self.fixture(root,schedule=SCHEDULE,sounds={'departure':'PackedChime'})
            center=(100.0,200.0,-50.0);a,b,c,d=self.patches(data)
            with a,b,c,d:
                plan=object_project.stage(project,data/'Parent.esp','FAPTestCell','Demo',center)
                items=list(records(plan['plugin']));header=items[0];body=items[1:]
                count,next_id=struct.unpack('<fII',dict(header.subs())[b'HEDR'])[1:]
                self.assertEqual(count,len(body));ids=[r.form_id for r in body]
                self.assertEqual(len(ids),len(set(ids)));self.assertEqual(next_id,max(i&0xFFFFFF for i in ids if i>>24==2)+1)
                fields=lambda r:dict(r.subs());by_id={r.editor_id:r for r in body}
                # Masters: Fallout4.esm (index 0), Parent.esp (1); new records use index 2.
                train=by_id['DemoObject'];scripts=tr.decode_vmad(fields(train)[b'VMAD'])
                self.assertEqual(scripts[0][0],'FAPTrain_Demo');props={p:v for p,_,v in scripts[0][1]}
                self.assertEqual((props['DoorChime'],props['DepartureBell'],props['ArrivalTone']),(0x100,0x200,0x102))
                boards=[by_id[f'DemoBoard{i:02d}'] for i in range(2)];board_refs=[by_id[f'DemoBoard{i:02d}Ref'] for i in range(2)]
                self.assertEqual(props['Boards'],[r.form_id for r in board_refs])
                for i,board in enumerate(boards):
                    self.assertEqual(tr.decode_vmad(fields(board)[b'VMAD']),[('FAPTrainBoard_Demo',[('StationIndex','int',i)])])
                    self.assertEqual(fields(board)[b'MODL'].rstrip(b'\0').decode(),tr.BOARD_MESHES[1][0])
                    self.assertEqual(struct.unpack('<I',fields(board_refs[i])[b'NAME'])[0],board.form_id);self.assertTrue(board_refs[i].flags&0x400)
                markers=[by_id[f'DemoStation{i:02d}Marker'] for i in range(2)]
                for marker in markers:self.assertEqual(struct.unpack('<I',fields(marker)[b'NAME'])[0],0x34)
                place=struct.unpack('<6f',fields(markers[0])[b'DATA'])
                for got,want in zip(place,(450,-2600,20,0,0,-0.5)):self.assertAlmostEqual(got,want,places=4)
                board=struct.unpack('<6f',fields(board_refs[0])[b'DATA'])
                self.assertAlmostEqual(board[2],20+tr.BOARD_MESHES[1][2]);self.assertAlmostEqual(board[5],-(0.5-math.pi/2),places=5)
                # Station 1 has no platform entry: 3 m right of the track point (doors right), 1 m up.
                route=Route(object_project.project_config(project));(x,y,z),yaw=route.point(140)
                fallback=struct.unpack('<6f',fields(markers[1])[b'DATA'])
                for got,want in zip(fallback,((x+3*math.cos(yaw))*70+100,(y+3*math.sin(yaw))*70+200,(z+1)*70-50,0,0,-yaw)):self.assertAlmostEqual(got,want,places=2)
                self.assertEqual(plan['train']['sounds']['departure'],{'editor_id':'PackedChime','form_id':'00000200'})
                self.assertTrue(plan['warnings']);self.assertTrue((output/'vanilla-sounds.json').is_file())
                self.assertEqual([s['name'] for s in plan['scripts']],['FAPTrain_Demo','FAPTrainBoard_Demo'])
                # Publishing copies and guards the generated scripts.
                result=object_project.install(output/'object-plan.json')
                for name in ('FAPTrain_Demo','FAPTrainBoard_Demo'):
                    self.assertEqual((data/'Scripts'/(name+'.pex')).read_bytes()[:4],bytes.fromhex('dec057fa'))
                    self.assertTrue((data/'Scripts/Source/User'/(name+'.psc')).read_text().startswith('Scriptname '+name))
                installed=data/'Scripts/Source/User/FAPTrainBoard_Demo.psc';previous=installed.read_bytes();installed.write_bytes(b'user edit')
                with self.assertRaisesRegex(ValueError,'edited or is unowned'):object_project.install(output/'object-plan.json')
                installed.write_bytes(previous);compiled=output/'scripts/FAPTrain_Demo.pex';compiled.write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'playback script changed'):object_project.install(output/'object-plan.json')
                installation.rollback(result['receipt'])
                self.assertFalse((data/'Scripts/FAPTrain_Demo.pex').exists())

    def test_stage_rejects_unknown_sound(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);data,project,output,_=self.fixture(root,sounds={'doors':'NoSuchSound'});a,b,c,d=self.patches(data)
            with a,b,c,d,self.assertRaisesRegex(ValueError,'doors=NoSuchSound'):object_project.stage(project,data/'Parent.esp','FAPTestCell','Demo')
            self.assertFalse((output/'FAPObj_Demo.esp').exists())

    @unittest.skipUnless(COMPILER.is_file(),'Papyrus compiler not installed')
    def test_track_records_keep_their_form_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);data,project,output,_=self.fixture(root);manifest=json.loads((output/'object-manifest.json').read_text())
            (output/'Track.nif').write_bytes(b'track');manifest.update(track_model=str(output/'Track.nif'),track_sha256=installation.digest(output/'Track.nif'))
            (output/'object-manifest.json').write_text(json.dumps(manifest));a,b,c,d=self.patches(data)
            with a,b,c,d:plan=object_project.stage(project,data/'Parent.esp','FAPTestCell','Demo')
            ids={r.editor_id:r.form_id&0xFFFFFF for r in records(plan['plugin']) if r.signature!=b'TES4'}
            self.assertEqual([ids[k] for k in ('DemoObject','DemoStations','DemoObjectRef','DemoStationsRef','DemoTrack','DemoTrackRef')],list(range(0x800,0x806)))
            self.assertEqual(struct.unpack('<fII',dict(next(records(plan['plugin'])).subs())[b'HEDR'])[1],len(ids))

    @unittest.skipUnless(COMPILER.is_file(),'Papyrus compiler not installed')
    def test_stage_speakers_commuters_and_depot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cycle=Route(ROUTE).timetable()['cycle_seconds']
            data,project,output,platform=self.fixture(root,{'crossings':[crossing(cycle)],'trains':2,'depot':DEPOT},schedule=SCHEDULE,
                commuters={'per_platform':2},sounds={'horn':'CustomHorn'})
            a,b,c,d=self.patches(data)
            with a,b,c,d:plan=object_project.stage(project,data/'Parent.esp','FAPTestCell','Demo',(100.0,200.0,-50.0))
            items=list(records(plan['plugin']));body=items[1:];by_id={r.editor_id:r for r in body};fields=lambda r:dict(r.subs())
            count,next_id=struct.unpack('<fII',dict(items[0].subs())[b'HEDR'])[1:];self.assertEqual(count,len(body))
            self.assertEqual(next_id,max(r.form_id&0xFFFFFF for r in body if r.form_id>>24==2)+1)
            # Existing records keep their IDs (no track: ACTI, STAT, two REFRs, 2 boards, 2 board refs, 2 markers); new ones follow.
            ids={r.editor_id:r.form_id&0xFFFFFF for r in body}
            self.assertEqual([ids[k] for k in ('DemoObject','DemoStations','DemoObjectRef','DemoStationsRef','DemoBoard00','DemoBoard01',
                'DemoBoard00Ref','DemoBoard01Ref','DemoStation00Marker','DemoStation01Marker')],list(range(0x800,0x80A)))
            speakers=[r for r in body if r.editor_id.endswith('Speaker')];self.assertEqual([ids[r.editor_id] for r in speakers],list(range(0x80A,0x80A+len(speakers))))
            self.assertEqual([r.editor_id for r in speakers[:3]],['DemoStation00Speaker','DemoStation01Speaker','DemoCrossing01Speaker'])
            for r in speakers:
                self.assertEqual((r.signature,struct.unpack('<I',fields(r)[b'NAME'])[0]),(b'REFR',0x3B));self.assertTrue(r.flags&0x400)
            place=struct.unpack('<6f',fields(speakers[0])[b'DATA'])
            for got,want in zip(place[:3],(450,-2600,20)):self.assertAlmostEqual(got,want,places=3)
            route=Route(object_project.project_config(project));(x,y,z),_=route.point(70.0)
            for got,want in zip(struct.unpack('<6f',fields(speakers[2])[b'DATA'])[:3],(x*70+100,y*70+200,z*70-50)):self.assertAlmostEqual(got,want,places=2)
            npcs=[r for r in body if r.signature==b'NPC_'];actors=[r for r in body if r.signature==b'ACHR'];self.assertEqual((len(npcs),len(actors)),(4,4))
            first=0x80A+len(speakers);self.assertEqual([r.form_id&0xFFFFFF for r in npcs+actors],list(range(first,first+8)))
            for k,npc in enumerate(npcs):
                f=fields(npc);self.assertEqual(struct.unpack('<I',f[b'TPLT'])[0],0x300+k%2);self.assertEqual(struct.unpack_from('<H',f[b'ACBS'],14)[0],tr.TEMPLATE_FLAGS)
                self.assertEqual(len(f[b'ACBS']),20);self.assertEqual(struct.unpack('<I',f[b'RNAM'])[0],tr.HUMAN_RACE)
            for k,actor in enumerate(actors):
                self.assertEqual(struct.unpack('<I',fields(actor)[b'NAME'])[0],npcs[k].form_id);self.assertTrue(actor.flags&0x400)
            # Station 0 commuters stand on the manifest platform (centre 350,-2800, top 70 + placement centre), 3 m either side.
            spots=[struct.unpack('<6f',fields(a)[b'DATA']) for a in actors[:2]]
            self.assertAlmostEqual((spots[0][0]+spots[1][0])/2,450,places=3);self.assertAlmostEqual((spots[0][1]+spots[1][1])/2,-2600,places=3)
            self.assertAlmostEqual(math.dist(spots[0][:2],spots[1][:2]),3*70,places=2);self.assertAlmostEqual(spots[0][2],20,places=3)
            props={p:(k,v) for p,k,v in tr.decode_vmad(fields(by_id['DemoObject'])[b'VMAD'])[0][1]}
            self.assertEqual(props['Speakers'],('object[]',[r.form_id for r in speakers]));self.assertEqual(props['Commuters'],('object[]',[r.form_id for r in actors]))
            self.assertEqual(props['Horn'],('object',0x107));self.assertEqual(props['CrossingBell'][1],0x100+list(tr.DEFAULT_SOUNDS).index('crossing_bell'))
            self.assertEqual(props['RollingLoop'][1],0x100+list(tr.DEFAULT_SOUNDS).index('rolling'))
            controller=(output/'scripts/FAPTrain_Demo.psc').read_text()
            for expected in ('Bool Property Depot = true','"FAPObjectToDepot"','FAP_TRAIN|depot|','SoundTime[0] =','CommuterHome[3] = 1','Sound.StopInstance'):
                self.assertIn(expected,controller)
            self.assertEqual(plan['train']['commuters']['templates'][0],{'editor_id':tr.DEFAULT_COMMUTER_TEMPLATES[0],'form_id':'00000300'})
            self.assertTrue(plan['train']['depot']);self.assertTrue(any('navmesh' in w for w in plan['warnings']))
            self.assertTrue((output/'vanilla-npcs.json').is_file())

    @unittest.skipUnless(COMPILER.is_file(),'Papyrus compiler not installed')
    def test_sound_events_off_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);data,project,output,_=self.fixture(root,sound_events=False);a,b,c,d=self.patches(data)
            summary=object_project.cli(['check',str(project)])['manifest'];self.assertEqual(summary['platforms'],1);self.assertTrue(summary['up_to_date'])
            self.assertIsNone(summary['depot']);self.assertEqual(summary['crossings'],[])
            with self.assertRaises(SystemExit),patch('sys.stderr'):object_project.cli(['stage',str(project)])
            with a,b,c,d:plan=object_project.cli(['stage',str(project),str(data/'Parent.esp'),'FAPTestCell','Cli','--center','1','2','3'])
            self.assertEqual(plan['center'],[1.0,2.0,3.0]);self.assertEqual(plan['identifier'],'Cli')
            body=list(records(plan['plugin']))[1:]
            self.assertFalse([r for r in body if r.editor_id.endswith('Speaker') or r.signature in (b'NPC_',b'ACHR')])
            props=[p for p,_,_ in tr.decode_vmad(dict(next(r for r in body if r.editor_id=='CliObject').subs())[b'VMAD'])[0][1]]
            self.assertEqual(props,['ArrivalTone','DepartureBell','DoorChime','Boards'])

@unittest.skipUnless(ESM.is_file(),'Fallout4.esm not installed')
class VanillaTests(unittest.TestCase):
    def test_default_sounds_resolve_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)/'sounds.json';found=tr.sound_forms(ESM,tr.DEFAULT_SOUNDS,cache)
            self.assertEqual({k:v[1] for k,v in found.items()},{'doors':0x9B557,'departure':0xFF134,'arrival':0xE7410,
                'rolling':0x238C94,'horn':0xDBDEE,'crossing_bell':0xA7984,'squeal':0x189B3C})
            with patch.object(tr,'top_records',side_effect=AssertionError('cache ignored')):tr.sound_forms(ESM,tr.DEFAULT_SOUNDS,cache)
            with self.assertRaisesRegex(ValueError,'arrival=Nope'):tr.sound_forms(ESM,{'arrival':'Nope'},cache)

    def test_commuter_templates_and_race_resolve(self):
        with tempfile.TemporaryDirectory() as tmp:
            found=tr.npc_forms(ESM,list(tr.DEFAULT_COMMUTER_TEMPLATES),Path(tmp)/'npcs.json')
            self.assertEqual(found,[('POIWastelanderMale01',0x1C88A5),('POIWastelanderFemale01',0x1C88A7)])
            with self.assertRaisesRegex(ValueError,'NoSuchNPC'):tr.npc_forms(ESM,['NoSuchNPC'],Path(tmp)/'npcs.json')
            self.assertEqual(tr.edid_index(ESM,Path(tmp)/'races.json',b'RACE')['HumanRace'],tr.HUMAN_RACE)
            self.assertEqual(tr.edid_index(ESM,Path(tmp)/'stat.json',b'STAT')['XMarker'],tr.XMARKER)

    def test_first_board_mesh_is_in_the_vanilla_archive(self):
        self.assertEqual(tr.board_mesh(GAME/'Data')[0],tr.BOARD_MESHES[0][0])

if __name__=='__main__':unittest.main()
