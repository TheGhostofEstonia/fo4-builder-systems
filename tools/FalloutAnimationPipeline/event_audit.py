"""Audit required gameplay events against decoded clip timing."""
from pathlib import Path
import argparse,json,math
from installation import digest,write
from hkx_annotations import read_annotations,duration

def audit(clip,required=(),rules=None):
    clip=Path(clip).resolve();events=read_annotations(clip);seconds=duration(clip);errors=[]
    for event in events:
        if not math.isfinite(event['time']) or not 0<=event['time']<=seconds+.0001:errors.append('Out-of-range event: '+event['text'])
    for name in required:
        if not any(e['text']==name for e in events):errors.append('Missing required event: '+name)
    for rule in rules or []:
        matching=[e for e in events if e['text']==rule['event']]
        if len(matching)!=rule.get('count',1):errors.append('Unexpected event count: '+rule['event'])
        for e in matching:
            if abs(e['time']-float(rule['time']))>float(rule.get('tolerance',.03)):errors.append('Event timing mismatch: '+rule['event'])
    report={'clip':str(clip),'sha256':digest(clip),'duration':seconds,'events':events,'errors':errors,'valid':not errors,
            'scope':'Decoded annotation presence/timing; event delivery and gameplay effects require engine testing'}
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('clip');p.add_argument('--required',nargs='*',default=[]);p.add_argument('--report');a=p.parse_args()
    result=audit(a.clip,a.required)
    if a.report:write(a.report,json.dumps(result,indent=2).encode())
    print(json.dumps(result,indent=2));raise SystemExit(0 if result['valid'] else 1)
