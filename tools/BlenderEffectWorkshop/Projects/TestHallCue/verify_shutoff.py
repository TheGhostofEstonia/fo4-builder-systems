"""Verify both endings and their in-game replays from qa_session.py's Papyrus trace."""
import re
import sys
from pathlib import Path

lines = Path(sys.argv[1]).read_text().splitlines()
runs = []
for line in lines:
    event = line.partition('] ')[2]
    if event.startswith('accepted '):
        assert 'UPTTestIgnitionCueRef' in event
        runs.append([])
    if runs and event.split(' ', 1)[0] in ('accepted','on','off','shutoff','burst','rearmed'):
        runs[-1].append(event)

assert len(runs) == 4, 'Expected both endings, then a replay of each.'
fire='UPTFX_TestHall_SplitLogFire'
smoke='SmokeSaugusFoundry'
first_cooling=any(row.startswith('shutoff ') for row in runs[0])
for events, cooling in zip(runs, (first_cooling,not first_cooling)*2):
    # The remote activation and playback stacks can flush their logs out of order.
    events.sort(key=lambda row: float(re.search(r'\bt=([\d.]+)', row).group(1)))
    assert events[0].startswith('accepted ') and events[-1].startswith('rearmed ')
    live={}
    history=[]
    for row in events[1:-1]:
        kind=row.split()[0]
        if kind in ('on','off'):
            ref=re.search(r'ref=.*?\(([0-9A-F]+)\)',row).group(1)
            if kind=='on':
                assert ref not in live and 'UPTTestIgnitionSource' in row
                name=re.search(r'effect=\[Form <(\w+)',row).group(1)
                live[ref]=name
            else:
                assert 'disabled=True' in row
                name=live.pop(ref)
            history.append((kind,name))
        elif kind=='shutoff':
            assert set(live.values())=={fire,smoke}
            assert 'UPTTestIgnitionShutoffRef' in row and 'playerRef' in row
            history.append('shutoff')
        else:
            assert kind=='burst' and 'IonFlash' in row and not live
            history.append('explosion')
    common=[('on','Sparks02Large'),('on',fire),('off','Sparks02Large'),('on',smoke)]
    expected=common+(['shutoff'] if cooling else [])+[('off',fire),('off',smoke)]
    if cooling:
        expected+=[('on','FXSteamVent01'),('on','MistWaterSteamMini01Half'),
                   ('off','FXSteamVent01'),('off','MistWaterSteamMini01Half')]
    else:
        expected+=['explosion',('on','UPTHallSmolderingEmbers'),('on',smoke),
                   ('off',smoke),('off','UPTHallSmolderingEmbers')]
    assert history==expected and not live, history
    print(('Cooling' if cooling else 'Smoking embers')+' played, cleared and rearmed.')
