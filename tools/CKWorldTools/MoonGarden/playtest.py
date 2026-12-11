"""Open an isolated Moon Garden session and restore its temporary profile after capture."""
from pathlib import Path
import os
import sys
import time
import json
import uuid
import subprocess
here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path[:0]=[str(here.parent),str(game/'Tools/FalloutAnimationPipeline')]
from f4se_test import Process
from installation import transact,rollback
from quest_live import LiveQuest
from quest_session import diagnostics, PLUGINS
import test_session

def run(out,motion=False,start_cell='MoonGarden',wind=False,ring_study=False):
    out.mkdir(parents=True,exist_ok=False)
    changes={p:b for p,b in diagnostics(False).items() if p in (PLUGINS/'devbench.dll',PLUGINS/'devbench/config.json')}
    if motion:
        for probe in ('MoonGardenMotionProbe.pex','MoonGardenGustProbe.pex','MoonGardenRiverProbe.pex'):
            changes[game/'Data/Scripts'/probe]=(here/'motion-test'/probe).read_bytes()
    pose=PLUGINS/'MoonGardenWindPose.txt'
    ripple_pose=PLUGINS/'MoonGardenRipplePose.txt'
    telemetry=PLUGINS/'MoonGardenWind.csv'
    if wind:
        changes[PLUGINS/'MoonGardenWindProbe.flag']=b''
        changes[pose]=b'natural'
        changes[ripple_pose]=b'natural'
    staged={}
    if ring_study:
        study=here/'motion-test/ring-study'
        esp=study/'MoonGardenRippleStudy.esp'
        staged[esp.name]=esp
        changes[game/'Data'/esp.name]=esp.read_bytes()
        changes[game/'Data/Meshes/MoonGardenQA/RippleStudy.nif']=(study/'RippleStudy.nif').read_bytes()
        for asset in (study/'Data').rglob('*'):
            if asset.is_file():changes[game/'Data'/asset.relative_to(study/'Data')]=asset.read_bytes()
    profile=receipt=process=client=None
    try:
        profile=test_session.prepare(start_cell,['MoonGarden.esp',*staged],history=out/'profile',staged=staged,
            save_subdir='QuestQA_'+uuid.uuid4().hex,pin_test_plugins=True)
        if wind and telemetry.is_file():telemetry.replace(out/'previous-wind.csv')
        receipt=transact(changes,history=out/'diagnostics',label='Moon garden test')['receipt']
        process=Process([],cwd=game,env=dict(os.environ,SteamAppId='377160',SteamGameId='377160'),creationflags=subprocess.CREATE_NO_WINDOW)
        deadline=time.monotonic()+210
        while time.monotonic()<deadline:
            if process.poll() is not None:raise RuntimeError('Test process exited during loading')
            try:
                client=LiveQuest(None,None)
                if int(client.instance.split('-')[0])==process.pid:
                    scene=client.call('inspect',kind='scene')
                    cell=scene.get('cell') or {}
                    if start_cell=='MoonGarden' and cell.get('name')=='Garden of the Moon':break
                    if start_cell=='QASmoke' and cell.get('formId')==0x1F7A9:break
            except (OSError,ValueError,RuntimeError):pass
            time.sleep(.6)
        else:raise TimeoutError(f'{start_cell} did not load')
        (out/'ready.json').write_text(json.dumps({'instance':client.instance,'scene':scene},indent=2))
        deadline=time.monotonic()+1500
        while time.monotonic()<deadline and process.poll() is None and not (out/'finish').exists():time.sleep(.4)
        if process.poll() is not None and not (out/'finish').exists():
            (out/'terminated.json').write_text(json.dumps(process.lifecycle_info(),indent=2))
            raise RuntimeError(f'Game exited during observation, status {process.returncode}')
    finally:
        try:
            if process:
                try:
                    if client and process.pid==int(client.instance.split('-')[0]):client.console('qqq')
                except (OSError,RuntimeError):pass
                try:process.wait(timeout=12)
                except subprocess.TimeoutExpired:process.terminate();process.wait(timeout=30)
                process.close()
        finally:
            try:
                if receipt:
                    if wind:
                        if telemetry.is_file():telemetry.replace(out/'shared-wind.csv')
                        if pose.read_bytes().strip() in (b'still',b'strong',b'natural'):pose.write_bytes(changes[pose])
                        if ripple_pose.read_bytes().strip() in (b'show',b'hide',b'natural'):
                            ripple_pose.write_bytes(changes[ripple_pose])
                    cfg=PLUGINS/'devbench/config.json'
                    if json.loads(cfg.read_bytes())==json.loads(changes[cfg]):cfg.write_bytes(changes[cfg])
                    rollback(receipt)
            finally:
                if wind and (out/'previous-wind.csv').is_file():(out/'previous-wind.csv').replace(telemetry)
                if profile:test_session.restore(profile['journal'])

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    parser.add_argument('--motion',action='store_true',help='Temporarily enable the read-only cherry and river transform probe.')
    parser.add_argument('--start-cell',choices=['MoonGarden','QASmoke'],default='MoonGarden')
    parser.add_argument('--wind',action='store_true',help='Collect opt-in wind telemetry and allow test poses.')
    parser.add_argument('--ring-study',action='store_true',help='Temporarily place the ring material comparison beside the river.')
    args=parser.parse_args()
    run(args.out.resolve(),args.motion,args.start_cell,args.wind,args.ring_study)

