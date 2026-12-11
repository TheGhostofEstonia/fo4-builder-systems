"""Stage the user's solid concrete replacement without editing prior probes or Metro."""
import json,sys,struct
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from ba2_assets import extract
from carrying import stage
import carrying
from driven_project import mesh_bounds
from installation import digest,write
from pipeline import game_directory

def main():
    folder=Path(__file__).parent
    model=folder/'WorkshopConcreteFoundation.nif'
    archive=game_directory()/'Data/DLCworkshop01 - Main.ba2'
    member='meshes/dlc02/setdressing/workshop/concretewalls/workshopconcretemidfloor01foundation.nif'
    extract(archive,member,model)
    bounds=mesh_bounds(model)
    # The native block's flat top is local Z=0; its solid foundation extends down 224 units.
    if not (bounds[2]<-200 and -2<=bounds[5]<=3):raise ValueError('Concrete asset differs from measured foundation')
    textures=['textures/DLC02/SetDressing/DLC02ConcreteWalls02_n.dds','textures/DLC02/SetDressing/DLC02ConcreteWalls02_s.dds',
        'textures/interiors/building/bldconcretewall01_n.dds','textures/interiors/building/bldconcretewall01_s.dds']
    owners={}
    for archive_path in [game_directory()/f'Data/Fallout4 - Textures{i}.ba2' for i in range(1,10)]+[game_directory()/'Data/DLCworkshop01 - Textures.ba2']:
        with archive_path.open('rb') as stream:
            magic,version,kind,count,offset=struct.unpack('<4sI4sIQ',stream.read(24))
            if magic!=b'BTDX':raise ValueError('Invalid installed archive')
            stream.seek(offset)
            for _ in range(count):
                length=struct.unpack('<H',stream.read(2))[0];name=stream.read(length).decode('utf-8').replace('\\','/').lower()
                for key in textures:
                    if key.lower()==name:owners[key]=str(archive_path)
    if set(owners)!=set(textures):raise ValueError('Missing installed concrete texture')
    fixed='--fixed' in sys.argv
    without_baked='--without-baked' in sys.argv or fixed
    static='--static-control' in sys.argv or without_baked
    options=dict(identifier='BlockFixed13' if fixed else 'BlockOnly13' if without_baked else 'BlockStatic13' if static else 'SupportConcrete13B',
        auto_case='reference',startup_quest=True,reference_model=model,
        reference_stand_height=5,reference_spawn_height=133,
        external_assets=['DLCworkshop01.esm','Materials/Interiors/building/BldConcreteWall01.BGSM',
            'Materials/DLC02/SetDressing/DLC02ConcreteWalls02.BGSM']+textures)
    if static:
        options['preserve_reference_motion']=True
        text=carrying.SCRIPT.replace('    If !Baked\n        Travel()','    If false\n        Travel()')
        assert text!=carrying.SCRIPT
        original_pack=carrying.packed
        def pack(record):
            if without_baked and record.signature==b'REFR' and record.editor_id.endswith('BakedRef'):record.flags|=0x800
            return original_pack(record)
        with patch.object(carrying,'USED_AS_PLATFORM',0),patch.object(carrying,'SCRIPT',text),patch.object(carrying,'packed',side_effect=pack):
            result=stage(ROOT/'object-projects/carry-study-20261111/carry.project.json',game_directory()/'Data/FAPAnimationLab.esp',**options)
        for case in result['cases']:case['used_as_platform']=False
        write(result['report'],json.dumps({k:v for k,v in result.items() if k!='report'},indent=2).encode('utf-8'))
    else:result=stage(ROOT/'object-projects/carry-study-20261111/carry.project.json',game_directory()/'Data/FAPAnimationLab.esp',**options)
    evidence={'archive':str(archive),'member':member,'sha256':digest(model),'padded_render_bounds':bounds,
        'top_units':0,'thickness_units':224,'stand_height':5,'spawn_height':133,
        'native_collision':'bhkNPCollisionObject; unmodified vanilla foundation',
        'study':result['report'],'texture_archives':owners,'runtime_verified':False}
    write(folder/('concrete-only-probe.json' if without_baked else 'concrete-static-probe.json' if static else 'concrete-probe.json'),json.dumps(evidence,indent=2).encode('utf-8'))
    print(result['report'])

if __name__=='__main__':main()
