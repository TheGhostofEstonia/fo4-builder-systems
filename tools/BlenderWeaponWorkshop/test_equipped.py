"""Run an inventory/equip smoke test in a disposable F4SE session."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

root=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(root/'Tools/CKWorldTools'),str(root/'Tools/FalloutAnimationPipeline')]
from game_test.plugin_records import records
from f4se_test import Process
from installation import transact,rollback
from quest_live import LiveQuest
from quest_session import diagnostics, PLUGINS
import test_session

def run(plugin,out,hold=False,vesper_display=False,hold_seconds=300,field_case=None,extra_plugins=()):
    data=root/'Data'
    weapon,=records(data/plugin,{b'WEAP'})
    if weapon.form_id!=0x01000800:raise ValueError('Expected a workshop weapon')
    out.mkdir(parents=True,exist_ok=False)
    changes={p:b for p,b in diagnostics(False).items() if p in (PLUGINS/'devbench.dll',PLUGINS/'devbench/config.json')}
    profile=receipt=process=client=None
    try:
        plugins=['000UPT_AssetTest.esp',plugin]
        if vesper_display:plugins.append('UPTW_VesperPrism_Hall.esp')
        if field_case:plugins.append(field_case[0])
        plugins.extend(extra_plugins)
        profile=test_session.prepare('UPTAssetTest',plugins,
            history=out/'profile',save_subdir='QuestQA_'+uuid.uuid4().hex,pin_test_plugins=True)
        receipt=transact(changes,history=out/'diagnostics',label='Weapon preview')['receipt']
        process=Process([],cwd=root,env=dict(os.environ,SteamAppId='377160',SteamGameId='377160'),creationflags=subprocess.CREATE_NO_WINDOW)
        deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            if process.poll() is not None:raise RuntimeError('Test game exited before the hall loaded')
            try:
                client=LiveQuest(out/'events.json','')
                if int(client.instance.split('-')[0])==process.pid and (client.call('inspect',kind='scene').get('cell') or {}).get('name')=='UPT Asset Test Hall':break
            except (OSError,ValueError,RuntimeError):pass
            time.sleep(.5)
        else:raise TimeoutError('No test hall')
        (out/'ready').touch()
        def find():
            inv=client.call('inspect',kind='inventory',formId='00000014',limit=256)
            return next((row for row in inv['items'] if row.get('editorId')==weapon.editor_id or
                (row.get('formType')=='WEAP' and row.get('name')==dict(weapon.subs())[b'FULL'][:-1].decode())),None)
        if vesper_display:
            client.console('player.setangle z 90')
            client.console('player.setangle x 29')
            time.sleep(1.5)
            mods=client.call('inspect',kind='mods')['plugins']
            index=next(p['index'] for p in mods if p['name']=='UPTW_VesperPrism_Hall.esp')
            contents=client.call('inspect',kind='inventory',formId=f'{index:02X}000802',limit=10)
            (out/'field-case.json').write_text(json.dumps(contents,indent=2))
            assert {r['editorId']:r['count'] for r in contents['items']}=={
                weapon.editor_id:1,'AmmoFusionCell':90,'c_Copper_scrap':3,'c_Glass_scrap':3}
            client.console('UPTExpRifle01FieldCaseRef.removeallitems player')
        elif field_case:
            companion, local_ref = field_case
            mods=client.call('inspect',kind='mods')['plugins']
            index=next(p['index'] for p in mods if p['name']==companion)
            fid=f'{index:02X}{int(local_ref,16):06X}'
            contents=client.call('inspect',kind='inventory',formId=fid,limit=32)
            (out/'field-case.json').write_text(json.dumps(contents,indent=2))
            weapon_index=next(p['index'] for p in mods if p['name']==plugin)
            expected=(weapon_index<<24)|(weapon.form_id&0xffffff)
            if contents.get('inventoryAvailable',True) and not any(r['formId']==expected for r in contents['items']):
                raise RuntimeError('Test weapon missing from its placed case')
            before=find()
            client.console(fid+'.removeallitems player')
            for _ in range(20):
                time.sleep(.15)
                acquired=find()
                if acquired and acquired['count']>(before or {}).get('count',0):break
            else:raise RuntimeError('Placed case did not transfer a test weapon')
        else:
            client.console('player.additem '+weapon.editor_id+' 1')
        time.sleep(1)
        item=find()
        if not item:
            raise RuntimeError('Weapon absent from inventory after acquisition')
        fid=item['formIdHex'][2:]
        client.console('player.equipitem '+fid)
        client.console('player.drawweapon')
        for _ in range(20):
            item=find()
            if item and item['equipped']:break
            time.sleep(.3)
        else:raise RuntimeError('Player did not equip the exported weapon')
        (out/'equipped.json').write_text(json.dumps(item,indent=2))
        if hold:
            deadline=time.monotonic()+hold_seconds
            while time.monotonic()<deadline and process.poll() is None and not (out/'finish').exists():time.sleep(.4)
        return item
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
                    cfg=PLUGINS/'devbench/config.json'
                    if json.loads(cfg.read_bytes())==json.loads(changes[cfg]):cfg.write_bytes(changes[cfg])
                    rollback(receipt)
            finally:
                if profile:test_session.restore(profile['journal'])

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plugin')
    parser.add_argument('evidence',type=Path)
    parser.add_argument('--hold',action='store_true',help='Keep the owned session for screenshots until finish or five minutes')
    parser.add_argument('--vesper-display',action='store_true',help='Load the hall display and acquire its placed rifle and cells')
    parser.add_argument('--hold-seconds',type=int,default=300,help='Time limit for manual or scripted workbench passes')
    parser.add_argument('--field-case',nargs=2,metavar=('HALL_PLUGIN','LOCAL_REF'),help='Acquire the weapon from this placed case')
    parser.add_argument('--extra-plugin',action='append',default=[],help='Load a companion fixture in the test hall')
    args=parser.parse_args()
    print(run(args.plugin,args.evidence.resolve(),args.hold,args.vesper_display,args.hold_seconds,args.field_case,args.extra_plugin))
