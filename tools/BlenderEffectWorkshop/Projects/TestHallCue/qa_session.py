"""Disposable FX playback session. A 'finish' file ends the owned session."""
import shutil,json,os,sys,subprocess,time,uuid
from pathlib import Path
here=Path(__file__).resolve().parent
game=here.parents[3]
sys.path[:0]=[str(game/'Tools/FalloutAnimationPipeline'),str(game/'Tools/CKWorldTools')]
from installation import transact,rollback,digest
from production_authoring import compile_script
from f4se_test import Process
from quest_live import LiveQuest
import test_session

out=Path(sys.argv[1]).resolve()
out.mkdir(parents=True,exist_ok=False)
name='UPTFXTimedCue'
original=game/'Data/Scripts/Source/User'/(name+'.psc')
src=original.read_text()
needle='origin.PlaceAtMe(Bursts[i])'
assert src.count(needle)==1
# Trace the return from the same engine call, leaving sequence inputs intact.
src=src.replace(needle,'''ObjectReference spawned = origin.PlaceAtMe(Bursts[i])
            Debug.OpenUserLog("UPTFXCueQA")
            Debug.TraceUser("UPTFXCueQA", "step=" + i + " time=" + Utility.GetCurrentRealTime() + " effect=" + Bursts[i] + " spawned=" + spawned + " origin=" + origin)''')
# Observe the actual spawned form and coordinates, then the disabled state
# immediately before deletion. Only the disposable test PEX contains this trace.
trace = 'Debug.TraceUser("UPTFXCueQA", "start step=" + i + " t=" + Utility.GetCurrentRealTime() + " effect=" + effect + " ref=" + spawned + " marker=" + origin + " xyz=" + spawned.GetPositionX() + "," + spawned.GetPositionY() + "," + spawned.GetPositionZ())'
src=src.replace('\n        origin.PlaceAtMe(effect)\n','\n        ObjectReference spawned = origin.PlaceAtMe(effect)\n        Debug.OpenUserLog("UPTFXCueQA")\n        '+trace+'\n')
src=src.replace('                origin.PlaceAtMe(effect)', '                ObjectReference burst = origin.PlaceAtMe(effect)\n                Debug.TraceUser("UPTFXCueQA", "burst at=" + at + " t=" + Utility.GetCurrentRealTime() + " active=" + active + " ref=" + burst + " effect=" + effect)')
src=src.replace('        emitter.Enable()', '        emitter.Enable()\n        Debug.TraceUser("UPTFXCueQA", "on t=" + Utility.GetCurrentRealTime() + " ref=" + emitter + " effect=" + effect + " origin=" + origin)')
src=src.replace('    emitter.Delete()', '    Debug.TraceUser("UPTFXCueQA", "off t=" + Utility.GetCurrentRealTime() + " ref=" + emitter + " disabled=" + emitter.IsDisabled())\n    emitter.Delete()')
src=src.replace('    GoToState("Playing")', '    GoToState("Playing")\n    Debug.OpenUserLog("UPTFXCueQA")\n    Debug.TraceUser("UPTFXCueQA", "accepted t=" + Utility.GetCurrentRealTime() + " cue=" + Self)')
src=src.replace('        GoToState("")','        Debug.TraceUser("UPTFXCueQA", "rearmed t=" + Utility.GetCurrentRealTime())\n        GoToState("")')
src=src.replace('        stopRequested = True', '        stopRequested = True\n        Debug.TraceUser("UPTFXCueQA", "shutoff t=" + Utility.GetCurrentRealTime() + " switch=" + akSender + " actor=" + akActionRef)')
source=out/(name+'.psc'); source.write_text(src)
probe=compile_script(source,out)
dev=Path.home()/'source/fo4-roadmap-work/devbench/build/fallout4/windows/x64/releasedbg/devbench.dll'
assert digest(dev)=='27c2cbc2dfc62c6985a6f8ae5a7b36af7672c8bcb098b9d0e23a386427097e0b'
config=game/'Data/F4SE/Plugins/devbench/config.json'
config_bytes=(game/'Tools/CKWorldTools/quest-devbench.json').read_bytes()
profile=receipt=process=client=None
staged={}
if '--controls' in sys.argv:
    import struct
    from game_test.plugin_records import records,Record,packed,group,replace_subs,zstr
    lib=game/'Data/UPTFX_VariationLab.esp'
    base=next(r for r in records(lib,{b'EXPL'}) if r.editor_id.endswith('IonFlash'))
    donor=next(r for r in records(game/'Data/Fallout4.esm',{b'EXPL'}) if r.form_id==0x4a196)
    header=next(records(lib))
    cases=[]
    for i,(model,mode) in enumerate([(donor,'zero'),(base,'radius'),(base,'donor'),(donor,'radius'),(base,'flag'),(base,'light')]):
        d=bytearray(84)
        if mode=='donor':
            d[:]=dict(donor.subs())[b'DATA']
            d[24:32]=bytes(8)
        if mode=='radius':struct.pack_into('<f',d,36,256.)
        if mode=='flag':struct.pack_into('<I',d,48,0x43)
        if mode=='light':d[:4]=dict(donor.subs())[b'DATA'][:4]
        fields=replace_subs(base,{b'EDID':zstr('UPTCueControl'+str(i)),b'MODL':dict(model.subs())[b'MODL'],b'DATA':d})
        cases.append(packed(Record(b'EXPL',0x01000800+i,0,fields,base.tail)))
    h=replace_subs(header,{b'HEDR':struct.pack('<fII',1,len(cases),0x800+len(cases))})
    diag=out/'UPTCueInternalQA.esp'
    diag.write_bytes(packed(Record(b'TES4',0,0,h,header.tail))+group(b'EXPL',0,b''.join(cases)))
    staged[diag.name]=diag
try:
    profile=test_session.prepare('UPTAssetTest',['UPTFX_TestHallCue.esp',*staged],history=out/'profile',staged=staged,
        pin_test_plugins=True,save_subdir='QuestQA_'+uuid.uuid4().hex)
    changes={game/'Data/Scripts'/probe.name:probe.read_bytes(),game/'Data/F4SE/Plugins/devbench.dll':dev.read_bytes(),config:config_bytes}
    if '--production' in sys.argv:
        changes.pop(game/'Data/Scripts'/probe.name)
    changes.update({game/'Data'/n:p.read_bytes() for n,p in staged.items()})
    receipt=transact(changes,history=out/'diagnostics',label='Temporary FX activation telemetry')['receipt']
    process=Process([],cwd=game,env=dict(os.environ,SteamAppId='377160',SteamGameId='377160'),creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(300):
        if process.poll() is not None: raise RuntimeError('Test game exited during startup')
        try:
            client=LiveQuest(out/'events.json','')
            if process.pid==int(client.instance.split('-')[0]):
                row=client.call('inspect',kind='scene')
                if (row.get('cell') or {}).get('name')=='UPT Asset Test Hall':
                    (out/'ready.json').write_text(json.dumps(row,indent=2))
                    break
        except (OSError,ValueError,RuntimeError):pass
        time.sleep(1)
    else: raise TimeoutError('No test hall')
    for _ in range(900):
        if (out/'finish').exists() or process.poll() is not None:break
        time.sleep(1)
finally:
    try:
        if process:
            try:
                if client and process.pid==int(client.instance.split('-')[0]):client.console('qqq')
            except (OSError,RuntimeError):pass
            try:process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                process.terminate();process.wait(timeout=35)
            process.close()
    finally:
        try:
            if receipt:
                if config.exists() and json.loads(config.read_bytes())==json.loads(config_bytes):config.write_bytes(config_bytes)
                rollback(receipt)
        finally:
            if profile:test_session.restore(profile['journal'])
