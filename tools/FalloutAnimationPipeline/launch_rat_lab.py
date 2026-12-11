"""Launch the installed Rat Lab with F4SE and restore the user's profile on exit."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import threading

from installation import digest, write
from pipeline import game_directory
import test_session


PERSISTENT_INDEX='Meshes/AnimTextData/AnimationOffsets/PersistantSubgraphInfoAndOffsetData.txt'


def _bounded_bytes(path,limit):
    with Path(path).open('rb') as stream:raw=stream.read(limit+1)
    if len(raw)>limit:raise ValueError('Rat Lab validation file exceeds its size limit')
    return raw


def _shared_index_preserved(delivery,current,expected):
    """Allow other creature projects to add keys without weakening asset checks."""
    from creature_metadata import persistent_keys
    report=json.loads(_bounded_bytes(delivery['metadata_report'],4*1024*1024).decode('utf-8-sig'))
    index=report.get('index_publication',{})
    if (report.get('kind')!='creature_ck_metadata' or report.get('ck_verified') is not True
            or report.get('publishable') is not True or index.get('destination')!=PERSISTENT_INDEX
            or index.get('sha256')!=expected):
        raise ValueError('Rat Lab shared index baseline is not checked metadata')
    baseline=_bounded_bytes(index['source'],1024*1024)
    if hashlib.sha256(baseline).hexdigest()!=expected:
        raise ValueError('Rat Lab shared index baseline changed')
    original=persistent_keys(baseline)
    if index.get('keys')!=len(original):
        raise ValueError('Rat Lab shared index baseline count changed')
    if not original.issubset(persistent_keys(_bounded_bytes(current,1024*1024))):
        raise ValueError('Installed shared index discarded Rat Lab metadata keys')


def verify_installation():
    path=Path(__file__).with_name('rat-lab-delivery.json')
    if not path.is_file():
        raise ValueError('Rat Lab is not installed; build and install the demonstration first')
    value=json.loads(path.read_text(encoding='utf-8-sig'))
    from asset_package import relative
    for name,sha in value['runtime_files'].items():
        source=game_directory()/'Data'/relative(name)
        if not source.is_file():
            raise ValueError('Installed Rat Lab file is missing or edited: '+name)
        if digest(source)!=sha:
            if name!=PERSISTENT_INDEX:
                raise ValueError('Installed Rat Lab file is missing or edited: '+name)
            _shared_index_preserved(value,source,sha)
    return value


def run(seconds=None,emit=print):
    if os.name=='nt':
        processes=subprocess.run(['tasklist.exe','/FI','IMAGENAME eq Vortex.exe','/FO','CSV','/NH'],
            capture_output=True,text=True,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
        if any(line.lower().startswith('"vortex.exe",') for line in processes.stdout.splitlines()):
            raise RuntimeError('Exit Vortex before an isolated Rat Lab test; it rewrites the temporary plugin list')
    verify_installation()
    from f4se_test import Process
    stop=threading.Event()
    timer=None
    if seconds is not None:
        if not 10 <= seconds <= 3600:
            raise ValueError('A bounded test must last between 10 and 3600 seconds')
        timer=threading.Timer(seconds,stop.set);timer.daemon=True;timer.start()
    def borderless(args,**kwargs):
        # prepare() has already journaled these preferences. Its existing finally
        # restores them after the tracked F4SE game exits, including launch errors.
        prefs=test_session.documents()/'My Games/Fallout4/Fallout4Prefs.ini'
        raw=prefs.read_bytes() if prefs.exists() else b''
        for key,value in (('bFull Screen','0'),('bBorderless','1')):
            raw=test_session.ini_setting(raw,'Display',key,value)
        write(prefs,raw)
        return Process(args,**kwargs)
    try:
        return test_session.run(cell='FAPRatLab',plugins=('FAPRatLab.esp',),
                                stop=stop,emit=emit,process_factory=borderless)
    finally:
        if timer:timer.cancel()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds',type=int)
    args=parser.parse_args()
    try:
        result=run(args.seconds)
        print(json.dumps(result,indent=2))
    except Exception as error:
        import sys
        if sys.stdout is None:
            from tkinter import messagebox
            messagebox.showerror('Rat Lab',str(error))
        else:raise
