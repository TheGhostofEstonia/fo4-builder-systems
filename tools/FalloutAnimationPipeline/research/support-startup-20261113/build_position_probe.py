"""Stage an isolated native placement comparison without changing production startup."""
import json,sys
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
import carrying,experiment_startup,train_runtime

def main():
    assets=json.loads((Path(__file__).parent/'vanilla-control-assets.json').read_text(encoding='utf-8'))
    original='''            Debug.Trace("FAP_EXPERIMENT_START|{name}|placed after 3D|" + player.GetPositionX() + "|" + player.GetPositionY() + "|" + player.GetPositionZ())'''
    extra='''
            player.SetPosition(Target.GetPositionX() + OffsetX, Target.GetPositionY() + OffsetY, Target.GetPositionZ() + OffsetZ)
            Debug.Trace("FAP_POSITION_PROBE|absolute requested|" + (Target.GetPositionZ() + OffsetZ) + "|actual=" + player.GetPositionX() + "," + player.GetPositionY() + "," + player.GetPositionZ() + "|player3D=" + player.Is3DLoaded())'''
    assert experiment_startup.SOURCE.count(original)==1
    marker='--marker' in sys.argv
    source=experiment_startup.SOURCE.replace(original,original+extra)
    if marker:
        source=source.replace('Bool queued = false','ObjectReference spawnMarker\nBool queued = false')
        source=source.replace(original+extra,original+extra+f'''
            spawnMarker = player.PlaceAtMe(Game.GetFormFromFile({train_runtime.XMARKER}, "Fallout4.esm"))
            spawnMarker.SetPosition(Target.GetPositionX() + OffsetX, Target.GetPositionY() + OffsetY, Target.GetPositionZ() + OffsetZ)
            Debug.Trace("FAP_POSITION_PROBE|marker requested|" + spawnMarker.GetPositionX() + "," + spawnMarker.GetPositionY() + "," + spawnMarker.GetPositionZ())
            player.MoveTo(spawnMarker, 0.0, 0.0, 0.0, false)
            Debug.Trace("FAP_POSITION_PROBE|marker move|" + player.GetPositionX() + "," + player.GetPositionY() + "," + player.GetPositionZ())''')
        source=source.replace('        Stop()','''        If spawnMarker
            spawnMarker.Disable()
            spawnMarker.Delete()
        EndIf
        Stop()''')
    with patch.object(experiment_startup,'SOURCE',source):
        result=carrying.stage(ROOT/'object-projects/carry-study-20261111/carry.project.json',
            ROOT.parents[1]/'Data/FAPAnimationLab.esp',identifier='SupportMarker13' if marker else 'SupportAbsolute13',
            auto_case='reference',startup_quest=True,reference_model=assets['model'],
            reference_stand_height=5,reference_spawn_height=133,external_assets=list(assets['external_assets']))
    print(result['report'])

if __name__=='__main__':main()
