"""Exercise the published candidate in a disposable Fallout 4 process and roll it back."""
from pathlib import Path
import math
import csv, ctypes, json, os, shutil, subprocess, sys, time
from uuid import uuid4

HERE=Path(__file__).resolve().parent
GAME=HERE.parents[3];DATA=GAME/'Data'
sys.path.insert(0,str(GAME/'Tools/CKWorldTools'))
import quest_session as qa
from quest_live import LiveQuest
from installation import transact,rollback
from f4se_test import Process
import test_session
PLUGIN='UPTGAZ51Drive.esp'
files=['Meshes/Actors/Character/Animations/GAZ51Drive/GAZ51Entry.hkx','UPTGAZ51Drive.esp','Scripts/UPTGAZ51Entry.pex','Scripts/Source/User/UPTGAZ51Entry.psc','F4SE/Plugins/UPTGAZ51Drive.dll','Meshes/000UPT/GAZ51Drive/GAZ51Drive.nif','Meshes/000UPT/GAZ51Drive/GAZ51Seat.nif','materials/000UPT/GAZ51Drive/Windscreen.bgsm','Scripts/UPTGAZ51Board.pex','Scripts/UPTGAZ51Seat.pex','Scripts/Source/User/UPTGAZ51Seat.psc','Scripts/Source/User/UPTGAZ51Board.psc']
def assets():return {DATA/f:(HERE/'Data'/f).read_bytes() for f in files}
def play(road=False):
    run=HERE/'test-output'/time.strftime('%Y%m%d-%H%M%S')
    run.mkdir(parents=True)
    trace=DATA/'F4SE/Plugins/UPTGAZ51Drive.csv'
    if trace.exists():raise ValueError('Previous telemetry still present')
    import road_course
    extras=road_course.fixture(HERE) if road else {}
    staged={PLUGIN:HERE/'Data'/PLUGIN,**{k:v for k,v in extras.items() if k.endswith('.esp')}}
    profile=test_session.prepare('SanctuaryExt',list(staged),history=run/'profile',save_subdir='QuestQA_'+uuid4().hex,pin_test_plugins=True,staged=staged)
    game=client=receipt=None
    try:
        extra=qa.diagnostics(True);extra.update(assets());extra.update({DATA/k:v.read_bytes() for k,v in extras.items()});extra[DATA/'F4SE/Plugins/UPTGAZ51Drive.trace']=b'QA'
        receipt=transact(extra,history=run/'install',label='Test GAZ51 driving')['receipt']
        game=Process([],cwd=GAME,env=dict(os.environ,SteamAppId='377160',SteamGameId='377160'),creationflags=subprocess.CREATE_NO_WINDOW)
        deadline=time.monotonic()+145
        while time.monotonic()<deadline:
            if game.poll() is not None:raise RuntimeError('Game exited at startup')
            try:
                candidate=LiveQuest(run/'session.json','')
                if game.pid and int(candidate.instance.split('-')[0])==game.pid and 'HUDMenu' in candidate.call('menu',action='list')['openMenus']:
                    client=candidate;break
            except (OSError,ValueError,RuntimeError):pass
            time.sleep(.5)
        if not client:raise TimeoutError('No game HUD')
        def inspect(**args):
            for attempt in range(8):
                try:return client.call('inspect',**args)
                except RuntimeError as err:
                    if attempt==7 or not any(code in str(err) for code in ('HTTP 504','HTTP 503')):raise
                    time.sleep(1)
        prefix=next(m['loadIndex'] for m in inspect(kind='mods')['plugins'] if m['name'].lower()==PLUGIN.lower())<<24
        truck=f'{prefix|0x801:08X}';seat=f'{prefix|0x803:08X}'
        def snapshot(name):
            r=inspect(kind='ckw.physics',formId=truck)
            (run/(name+'.json')).write_text(json.dumps(r,indent=2));return r
        time.sleep(1)
        (run/'parked-seat.json').write_text(json.dumps(inspect(kind='ckw.physics',formId=seat),indent=2))
        r=snapshot('before')
        x,y,z=r['position'];client.console(f'player.setpos x {x+100}');client.console(f'player.setpos y {y+10}');client.console(f'player.setpos z {z+65}')
        time.sleep(1)
        def rows():
            if not trace.exists():return []
            return [r for r in csv.DictReader(trace.read_text().splitlines()) if r.get('num8') is not None]
        # Send ordinary keyboard input only while the owned game is the foreground window.
        user=ctypes.windll.user32;pid=ctypes.c_ulong()
        def focus():
            hwnd=user.FindWindowW(None,'Fallout4') or user.FindWindowW(None,'Fallout 4')
            if not hwnd:return False
            user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            if pid.value!=game.pid:return False
            for _ in range(10):
                active=user.GetForegroundWindow()
                if active==hwnd:return True
                owner=user.GetWindowThreadProcessId(active,None) if active else 0
                caller=ctypes.windll.kernel32.GetCurrentThreadId()
                attached=bool(owner and owner!=caller and user.AttachThreadInput(caller,owner,True))
                try:
                    if user.IsIconic(hwnd):user.ShowWindow(hwnd,9)
                    user.BringWindowToTop(hwnd)
                    user.SetForegroundWindow(hwnd)
                finally:
                    if attached:user.AttachThreadInput(caller,owner,False)
                time.sleep(.10)
            return user.GetForegroundWindow()==hwnd
        def hold(keys,seconds):
            if not focus():raise RuntimeError('Test game lacks keyboard focus')
            try:
                for key in keys:user.keybd_event(key,user.MapVirtualKeyW(key,0),0,0)
                time.sleep(min(.45,seconds))
                try:
                    if ord('A') in keys:snapshot('steering')
                    with (run/'inputs.jsonl').open('a') as f:f.write(json.dumps({'keys':keys,'ms':ctypes.windll.kernel32.GetTickCount64(),'menus':client.call('menu',action='list')['openMenus']})+'\n')
                finally:time.sleep(max(0,seconds-.45))
            finally:
                for key in keys:user.keybd_event(key,user.MapVirtualKeyW(key,0),2,0)
        if road:
            for _ in range(25):
                r=snapshot('before')
                if r['nodes'] and rows():
                    break
                time.sleep(.4)
            if not r['nodes'] or not rows():
                raise RuntimeError('Test course chassis did not attach')
            road_course.exercise(client,inspect,hold,rows,snapshot,run,r['nodes'][0]['worldPosition'])
            return
        client.console('cgf "Game.ForceFirstPerson"')
        client.console(f'player.setpos x {x+135}')
        client.console('player.setangle z 270')
        # A level sightline at the front of the window used to miss the handle.
        client.console(f'player.setpos y {y-34}')
        client.console('player.setangle x 0')
        time.sleep(.65)
        client.call('capture',kind='native',checkpointId='door-level-approach',allowNative=True,excludeUi=False,outDir=str(run),timeoutMs=6000)
        client.console('player.setangle x -12')
        time.sleep(.7)
        client.call('capture',kind='native',checkpointId='door-window-prompt',allowNative=True,excludeUi=False,outDir=str(run),timeoutMs=6000)
        hold([ord('E')],.14)
        for _ in range(50):
            rr=rows()
            if rr and rr[-1]['drive']=='1':break
            time.sleep(.2)
        else:raise RuntimeError('Truck activation did not seat player')
        client.console('cgf "Game.ForceThirdPerson"')
        time.sleep(.4)
        if not focus():raise RuntimeError('Test game lost focus')
        for _ in range(10):
            user.mouse_event(0x0800,0,0,-120,0)
            time.sleep(.065)
        time.sleep(1.0)
        actor=inspect(kind='ckw.physics',formId='00000014')
        (run/'driver.json').write_text(json.dumps({k:actor.get(k) for k in ('nodes','player','position')},indent=2))
        def capture(name):
            client.call('capture',kind='native',checkpointId=name,allowNative=True,excludeUi=False,outDir=str(run),timeoutMs=6000)
        (run/'parked-camera.json').write_text(json.dumps(client.call('camera',action='get'),indent=2))
        client.call('camera',action='freecam',on=True)
        try:
            client.console('tm')
            client.call('camera',action='drive',x=x+320,y=y-460,z=z+175,pitch=.17,yaw=math.atan2(-300,465))
            time.sleep(.45)
            capture('truck')
            client.call('camera',action='drive',x=x+42,y=y-202,z=z+115,pitch=-.07,yaw=math.atan2(-12,216))
            time.sleep(.3)
            capture('cab')
            seen=inspect(kind='ckw.physics',formId='00000014')
            (run/'outside-driver.json').write_text(json.dumps({k:seen.get(k) for k in ('nodes','position')},indent=2))
        finally:
            client.console('tm')
            client.call('camera',action='freecam',on=False)
        head=next(n for n in actor['nodes'] if n['name']=='Head')['worldPosition']
        roof_gap=(z+2.117*69.99125-head[2])/69.99125
        if abs(head[0]-x)>80 or abs(head[1]-y)>75:raise ValueError('Head is outside the driver cab')
        client.console('cgf "Game.ForceFirstPerson"')
        time.sleep(.65)
        hold([ord('W')],2);hold([ord('W'),ord('A')],2);hold([0x65],2.0);hold([ord('S')],3.2);hold([0x65],.6);hold([0x67],.3)
        snapshot('driving')
        capture('driver-view')
        cab_camera=client.call('camera',action='get')
        hold([0x69],.2)
        time.sleep(.35)
        capture('chase-view')
        chase_camera=client.call('camera',action='get')
        hold([0x60],.35);time.sleep(3)
        restored_camera=client.call('camera',action='get')
        (run/'cameras.json').write_text(json.dumps(dict(cab=cab_camera,chase=chase_camera,exited=restored_camera),indent=2))
        rows_=rows()
        parked=snapshot('parked')['nodes'][0]
        origin=parked['worldPosition']
        left,aft=parked['worldRotation'][:2]
        client.console('cgf "Game.ForceFirstPerson"')
        for k,axis in enumerate('xy'):
            client.console(f'player.setpos {axis} {origin[k]+135*left[k]-12*aft[k]}')
        client.console(f'player.setpos z {origin[2]+65}')
        client.console(f'player.setangle z {math.degrees(math.atan2(-left[0],-left[1]))%360}')
        client.console('player.setangle x 34')
        time.sleep(1)
        capture('door-panel-prompt')
        hold([ord('E')],.14)
        for _ in range(60):
            if rows()[-1]['drive']=='1':break
            time.sleep(.2)
        else:raise RuntimeError('Could not reboard the parked truck with Activate')
        hold([0x60],.35)
        time.sleep(2)
        if rows()[-1]['mounted']!='0':raise RuntimeError('Second exit did not release furniture')
        drive=[r for r in rows_ if r['drive']=='1']
        actual=max(((float(r['x'])-float(drive[0]['x']))**2+(float(r['y'])-float(drive[0]['y']))**2)**.5 for r in drive)
        proof=dict(activation_key='E',reboarded=True,head_joint_to_roof_m=roof_gap,distance_game_units=actual,forward=any(r['throttle']=='1' for r in drive),reverse=any(r['throttle']=='-1' for r in drive),turn=any(r['turn']=='1' for r in drive),wheel_spin=max(abs(float(r['spin'])) for r in drive),steering=max(abs(float(r['steer'])) for r in drive),contacts=max(int(r['contacts']) for r in drive),dismounted=rows_[-1]['mounted']=='0')
        signed=[]
        for a,b in zip(drive,drive[1:]):
            dt=(float(b['ms'])-float(a['ms']))/1000
            heading=float(a['heading'])
            ds=(float(b['x'])-float(a['x']))*math.sin(heading)+(float(b['y'])-float(a['y']))*math.cos(heading)
            if dt>0:signed.append((int(a['throttle']),ds/(69.99125*dt)))
        powered=[r for r in drive if int(r['throttle'])]
        proof.update(traction_fraction=sum(int(r['contacts'])>=2 for r in powered)/max(1,len(powered)),
            vertical_range_m=(max(float(r['z']) for r in drive)-min(float(r['z']) for r in drive))/69.99125,
            forward_mps=max([v for t,v in signed if t==1]+[0]),reverse_mps=min([v for t,v in signed if t==-1]+[0]),
            independent_travel_m=max(max(float(r[k]) for k in ('fl','fr','rl','rr'))-min(float(r[k]) for k in ('fl','fr','rl','rr')) for r in drive),
            passenger_door=max(float(r['passenger']) for r in drive),driver_door=max(float(r['door']) for r in rows_))
        def node_rotations(name):
            state=json.loads((run/(name+'.json')).read_text())
            return {n['name']:n['localRotation'] for n in state['nodes']}
        rest=node_rotations('before')
        def change(a,b):
            return max(abs(i-j) for rowa,rowb in zip(a,b) for i,j in zip(rowa,rowb))
        turn_pose=node_rotations('steering')
        proof['steered_nodes']={name:change(rest[name],turn_pose[name]) for name in ('FrontL','FrontR','Handwheel')}
        proof['spun_nodes']={name:change(rest[name],turn_pose[name]) for name in ('FrontLSpin','FrontRSpin','RearLSpin','RearRSpin')}
        proof['passenger_hinge']=change(rest['DoorR'],node_rotations('driving')['DoorR'])
        turning=[r for r in drive if int(r['turn']) and int(r['contacts'])>=2]
        proof['turn_degrees']=max([abs(math.degrees(math.remainder(float(r['heading'])-float(turning[0]['heading']),2*math.pi))) for r in turning]+[0])
        poses=min(*proof['steered_nodes'].values(),*proof['spun_nodes'].values(),proof['passenger_hinge'])
        # The controller keeps the camera on the driver (no free camera): cab is
        # first person, chase is third person, and stepping out returns to first.
        proof['camera_returned']=bool(not any(c['freeCam'] for c in (cab_camera,chase_camera,restored_camera))
            and cab_camera['pov']=='first' and chase_camera['pov']=='third' and restored_camera['pov']=='first')
        proof['camera_separation_m']=math.dist([cab_camera[k] for k in ('camX','camY','camZ')],[chase_camera[k] for k in ('camX','camY','camZ')])/69.99125
        passed=(proof['camera_returned'] and proof['camera_separation_m']>1.5 and .18<roof_gap<.55 and poses>.03 and proof['driver_door']>.75 and proof['turn_degrees']>3 and proof['independent_travel_m']>.01
                and proof['vertical_range_m']<=1.0 and proof['traction_fraction']>=.75 and proof['forward_mps']>.3
                and proof['reverse_mps']<-.15 and actual>15 and all(proof[k] for k in ('forward','reverse','turn','dismounted')))
        proof['passed']=passed
        (run/'result.json').write_text(json.dumps(proof,indent=2));print(proof,flush=True)
        if not passed:raise ValueError('Driving assertions failed')
    finally:
        if game:
            try:
                if client and game.poll() is None:client.console('qqq')
            except (OSError,RuntimeError):pass
            try:game.wait(timeout=12)
            except subprocess.TimeoutExpired:game.terminate();game.wait(timeout=25)
            game.close()
        if trace.exists():shutil.move(str(trace),str(run/'drive.csv'))
        if receipt:rollback(receipt)
        test_session.restore(profile['journal'])
        print(run,flush=True)
if __name__=='__main__':play(road='--road' in sys.argv)
