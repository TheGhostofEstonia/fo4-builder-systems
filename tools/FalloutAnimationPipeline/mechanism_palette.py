"""Create an activator palette and package spec for a compiled mechanism."""
from pathlib import Path
import json,shutil,struct
from installation import digest,write
from game_test.plugin_records import Record,sub,packed,group,zstr,records

def stage(config,model,script,output):
    output=Path(output);identifier=config['id'];data=output/'Data';mesh='Meshes/FAPMechanisms/'+identifier+'/Mechanism.nif'
    target=data/mesh;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(model['model'],target)
    scripts=data/'Scripts';scripts.mkdir(exist_ok=True);compiled=scripts/Path(script).name;shutil.copyfile(script,compiled)
    script_name=compiled.stem;raw=script_name.encode();vmad=struct.pack('<HHHH',6,2,1,len(raw))+raw+b'\0\0\0'
    bound=model['extent_units']
    if not 1<=bound<=32767:raise ValueError('Mechanism too large for one activator')
    tail=b'\0\0\0\0\x83\0\0\0'
    header=Record(b'TES4',0,0,sub('HEDR',struct.pack('<fII',1,1,0x801))+sub('CNAM',zstr('Fallout Animation Pipeline'))+sub('MAST',zstr('Fallout4.esm'))+sub('DATA',b'\0'*8),tail)
    activator=Record(b'ACTI',0x01000800,0,sub('EDID',zstr(identifier+'Activator'))+sub('VMAD',vmad)+sub('OBND',struct.pack('<6h',-bound,-bound,-bound,bound,bound,bound))+
                     sub('FULL',zstr(identifier))+sub('MODL',zstr(mesh.removeprefix('Meshes/').replace('/','\\')))+sub('FNAM',b'\0\0'),tail)
    plugin=data/('FAPMechanism_'+identifier+'.esp');write(plugin,packed(header)+group(b'ACTI',0,packed(activator)))
    parsed=list(records(plugin));assert len(parsed)==2 and dict(parsed[1].subs())[b'VMAD']==vmad
    spec={'data_root':'Data','files':[plugin.name,mesh,'Scripts/'+compiled.name],'external_dependencies':['Fallout4.esm']}
    spec_path=output/'package-spec.json';write(spec_path,json.dumps(spec,indent=2).encode())
    return {'plugin':str(plugin),'plugin_sha256':digest(plugin),'package_spec':str(spec_path),'activator':identifier+'Activator',
            'scope':'Place the activator in a test cell. Visual sequences only; moving collision not generated','gameplay_verified':False}
