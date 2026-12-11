"""Compare continuous-beam thermal lock times in an owned hall test with native tracing."""
import argparse
import json
import re
import shutil
import time
from pathlib import Path

from test_alloy import INGOT, inventory, world_bars
from test_chunks import ChunkTest
from test_smelter_fx import menus, press

log=Path(__file__).resolve().parents[3]/'Data/F4SE/Plugins/M7SeamCutter.log'


def collect_bronze(test, source):
    dest=Path(test.client.call('inspect',kind='saves')['dir'])
    assert dest.name.startswith('QuestQA_') and not list(dest.glob('*.fos'))
    for ext in ('.fos','.f4se'):
        shutil.copy2(source.with_suffix(ext),dest/(source.stem+ext))
    test.reload(source.stem)
    assert len(world_bars(test))==1 and inventory(test)[INGOT]==0
    test.face(-455,-994,180,34)
    test.key(0x12)
    time.sleep(.8)
    assert inventory(test)[INGOT]==1 and not world_bars(test)


def sustained_fire(test,label):
    test.face(-350,-850,180,5)
    test.client.console('player.drawweapon')
    time.sleep(1.4)
    assert test.user.GetForegroundWindow()==test.window
    start_offset=log.stat().st_size
    start=time.monotonic()
    test.user.mouse_event(2,0,0,0,0)
    try:
        while time.monotonic()-start<20:
            with log.open('rb') as stream:
                stream.seek(start_offset)
                lines=stream.read().decode()
            match=re.search(r'beam-end (\d+) heat 100 seconds ([\d.]+)',lines)
            if match:
                test.frame(label+'-lock')
                break
            time.sleep(.06)
        else:
            raise AssertionError(('No sustained-beam thermal lock',lines[-1000:]))
    finally:
        test.user.mouse_event(4,0,0,0,0)
    begin=re.search(r'beam-start '+match[1]+r' heat ([\d.]+) rate ([\d.]+)',lines)
    assert begin and float(begin[1])==0
    result={'startHeat':float(begin[1]),'heatPerSecond':float(begin[2]),'lockHeat':100,
            'beamSecondsToLock':float(match[2])}
    (test.out/(label+'.json')).write_text(json.dumps(result,indent=2))
    print(label,result,flush=True)
    return result


def craft_jacket(test):
    test.face(365,-835,0,24)
    before=inventory(test)[INGOT]
    assert before==1
    press(test,0x12,2.4)
    assert 'ExamineMenu' in menus(test)
    test.frame('stock-at-bench')
    press(test,0x12)  # Modify the selected cutter.
    press(test,0x1f)  # Its second slot holds the cutting head.
    press(test,0x12)
    press(test,0x1f)
    test.frame('bronze-recipe')
    press(test,0x12)
    press(test,0x1c,.65)
    press(test,0x0f)
    press(test,0x0f,.65)
    after=inventory(test)[INGOT]
    assert after==before-1
    test.frame('bronze-installed')
    press(test,0x0f,.6)
    press(test,0x1c,2)
    assert 'ExamineMenu' not in menus(test)
    return {'ingotsBefore':before,'ingotsAfter':after}


def run(evidence,source):
    test=ChunkTest(evidence)
    collect_bronze(test,source)
    stock=sustained_fire(test,'stock')
    test.key(0x13,.75)
    ingredients=craft_jacket(test)
    upgraded=sustained_fire(test,'bronze')
    assert stock['heatPerSecond']==16 and upgraded['heatPerSecond']==10
    ratio=upgraded['beamSecondsToLock']/stock['beamSecondsToLock']
    assert 1.5<ratio<1.7, ratio
    report={'cell':'UPTAssetTest','session':test.client.instance,'recipe':ingredients,
            'stock':stock,'bronze':upgraded,'durationRatio':ratio}
    (evidence/'jacket-test.json').write_text(json.dumps(report,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence',type=Path)
    parser.add_argument('source_save',type=Path)
    args=parser.parse_args()
    run(args.evidence,args.source_save)
