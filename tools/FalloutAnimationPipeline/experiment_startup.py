"""Minimal start-enabled quest for isolated editor experiments, derived from vanilla SystemPowerArmorQuest."""
import re,struct
from pathlib import Path
from game_test.plugin_records import Record,sub,zstr
from train_runtime import vmad
from installation import write
from production_authoring import compile_script

def build(identifier,fid,target_fid,output,tail=bytes(8),activate=True,offset=(0,0,25)):
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,18}',identifier):raise ValueError('Use an experiment identifier of at most 19 characters (Papyrus script-name limit)')
    if len(offset)!=3 or not all(type(v) in (int,float) and __import__('math').isfinite(v) for v in offset):raise ValueError('Finite startup offset required')
    output=Path(output).resolve()
    from pipeline import game_directory
    if output.is_relative_to((game_directory()/'Data').resolve()):raise ValueError('Compile startup quests outside game Data')
    output.mkdir(parents=True,exist_ok=True);name='FAPExperimentStart_'+identifier;source=SOURCE.replace('{name}',name)
    psc=output/(name+'.psc');write(psc,source.encode());pex=compile_script(psc,output)
    properties=[('Target','object',target_fid),('ActivateTarget','bool',bool(activate))]+[(n,'float',float(v)) for n,v in zip(('OffsetX','OffsetY','OffsetZ'),offset)]
    # Same 12-byte DNAM layout/0x11 flags and empty NEXT/ANAM as installed SystemPowerArmorQuest (0001FA20).
    fields=[('EDID',zstr(identifier+'Startup')),('VMAD',vmad([(name,properties)])),
        ('FULL',zstr(identifier+' isolated startup')),('DNAM',struct.pack('<HBBfB3s',0x11,0,0,0,0,bytes(3))),('NEXT',b''),('ANAM',struct.pack('<I',0))]
    record=Record(b'QUST',fid,0,b''.join(sub(k,v) for k,v in fields),tail)
    return record,{'name':name,'psc':str(psc),'pex':str(pex),'scope':'Waits for loaded target and player 3D, requests one configured entry placement, then optionally activates on a later timer tick. The session owns loading the cell. No controls disabled; actual placement requires runtime verification.'}

SOURCE="""Scriptname {name} extends Quest
ObjectReference Property Target Auto Const
Bool Property ActivateTarget = true Auto Const
Float Property OffsetX Auto Const
Float Property OffsetY Auto Const
Float Property OffsetZ = 25.0 Auto Const
Bool queued = false
Bool placedAfterLoad = false
Int attempts = 0
Function QueueStart()
    If !queued
        queued = true
        Debug.Trace("FAP_EXPERIMENT_START|{name}|queued")
        StartTimer(3.0, 1)
    EndIf
EndFunction
Event OnQuestInit()
    QueueStart()
EndEvent
Event OnTimer(Int timerID)
    If timerID != 1 || !IsRunning() || Target == None
        Return
    EndIf
    Actor player = Game.GetPlayer()
    attempts += 1
    Debug.Trace("FAP_EXPERIMENT_START|{name}|3D=" + Target.Is3DLoaded())
    If Target.Is3DLoaded() && player.Is3DLoaded()
        If !placedAfterLoad
            placedAfterLoad = true
            Debug.Trace("FAP_EXPERIMENT_START|{name}|requested offset|" + OffsetX + "|" + OffsetY + "|" + OffsetZ + "|target=" + Target.GetPositionX() + "," + Target.GetPositionY() + "," + Target.GetPositionZ())
            player.MoveTo(Target, OffsetX, OffsetY, OffsetZ, false)
            Debug.Trace("FAP_EXPERIMENT_START|{name}|placed after 3D|" + player.GetPositionX() + "|" + player.GetPositionY() + "|" + player.GetPositionZ())
            StartTimer(2.0, 1)
            Return
        EndIf
        Debug.Trace("FAP_EXPERIMENT_START|{name}|settled before activation|" + Game.GetPlayer().GetPositionX() + "|" + Game.GetPlayer().GetPositionY() + "|" + Game.GetPlayer().GetPositionZ() + "|sit=" + Game.GetPlayer().GetSitState())
        If ActivateTarget
            Bool accepted = Target.Activate(Game.GetPlayer())
            Debug.Trace("FAP_EXPERIMENT_START|{name}|activation=" + accepted)
        EndIf
        Stop()
    ElseIf placedAfterLoad
        Debug.Trace("FAP_EXPERIMENT_START|{name}|3D lost after placement; cancelling instead of teleporting again")
        Stop()
    ElseIf attempts < 30
        StartTimer(1.0, 1)
    Else
        Debug.Trace("FAP_EXPERIMENT_START|{name}|3D load timeout")
        Stop()
    EndIf
EndEvent
"""
