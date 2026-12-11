"""Place a stationary expendable target in an isolated hall test, and measure direct beam contact."""
import ctypes
import json
from pathlib import Path
import re
import sys
import time
here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path[:0]=[str(game/'Tools/CKWorldTools'),str(game/'Tools/FalloutAnimationPipeline')]
from quest_live import LiveQuest

def command(client,cmd):
    result=client.call('console',command=cmd,capture=True)
    for i in range(20):
        time.sleep(.08)
        result=client.call('console',action='read',captureId=result['captureId'])
        if result.get('lines'):return result['lines']
    return result

if __name__=='__main__':
    c=LiveQuest(None,None)
    assert c.call('inspect',kind='scene')['cell']['name']=='UPT Asset Test Hall'
    d=Path(sys.argv[1])
    print(command(c,'player.getpos x'))
    c.console('player.placeatme 00114A65 1')
    time.sleep(.6)
    refs=c.call('inspect',kind='refs',formType='ACHR',radius=2000,limit=256)
    print(str(refs)[:800])
    (d/'actors.json').write_text(json.dumps(refs,indent=2))
