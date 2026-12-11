"""Bounded native-room control; no FAP plugins or asset installation."""
import json,shutil,sys,threading,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import test_session,installation
from f4se_test import Process
from installation import write
from game_test.plugin_records import records,Record,packed,group,sub,zstr
import struct

def main():
    copy_cell='--cell-copy' in sys.argv
    cell='FAPtraintest' if '--train-cell' in sys.argv or copy_cell else 'qasmoke'
    output=ROOT/('test-output/support-followup-20261113/cell-copy-control' if copy_cell else 'test-output/support-followup-20261113/train-cell-control-2' if cell=='FAPtraintest' else 'test-output/support-followup-20261113/vanilla-room')
    if output.exists():raise ValueError('Preserve the previous control')
    output.mkdir(parents=True);stop=threading.Event();deadline=None
    def tick(data):
        nonlocal deadline
        if data.get('state')=='running' and data.get('pid'):
            if deadline is None:deadline=time.monotonic()+150
            if time.monotonic()>=deadline or (output/'stop.requested').exists():stop.set()
    plugins=['FAPAnimationLab.esp'] if cell=='FAPtraintest' else ['Fallout4.esm'];receipt=None
    if copy_cell:
        source=test_session.GAME/'Data/FAPAnimationLab.esp'
        record=next(r for r in records(source,{b'CELL'}) if r.editor_id==cell)
        fields=[('HEDR',struct.pack('<fII',1,1,0x800)),('MAST',zstr('Fallout4.esm')),('DATA',bytes(8)),('MAST',zstr(source.name)),('DATA',bytes(8))]
        header=Record(b'TES4',0,0,b''.join(sub(k,v) for k,v in fields),record.tail)
        blob=packed(header)+group(b'CELL',0,group(struct.pack('<I',(record.form_id&0xffffff)%10),2,group(struct.pack('<I',(record.form_id&0xffffff)//10%10),3,packed(record))))
        target=test_session.GAME/'Data/FAPCellCopyControl.esp'
        if target.exists():raise ValueError('Control plugin already exists')
        write(output/target.name,blob);receipt=installation.transact({target:blob},label='Identical cell-only control')
        write(output/'install.json',json.dumps(receipt,indent=2).encode('utf-8'));plugins=[target.name]
    try:session=test_session.run(cell,plugins,stop=stop,on_tick=tick,process_factory=Process,dlls=['HighFPSPhysicsFix.dll'])
    finally:
        if receipt and not test_session.running_games() and not test_session.LOCK.exists():installation.rollback(receipt['receipt'])
    write(output/'session.json',json.dumps(session,indent=2).encode('utf-8'))
    path=test_session.documents()/'My Games/Fallout4/Logs/Script/Papyrus.0.log'
    if path.exists():shutil.copy2(path,output/'Papyrus.log')
    for name in ('f4se.log','HighFPSPhysicsFix.log'):
        path=test_session.documents()/'My Games/Fallout4/F4SE'/name
        if path.exists():shutil.copy2(path,output/name)

if __name__=='__main__':main()
