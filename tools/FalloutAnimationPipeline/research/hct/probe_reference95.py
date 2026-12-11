from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET
import json

HERE = Path(__file__).resolve().parent / 'reference95'
HERE.mkdir(exist_ok=True)
PARENT = HERE.parent.parent
BLENDER_KIT = Path(r'C:\Users\taavi\Downloads\Fallout4_Blender_Animation_Kit_v1.7.1')
HCT = Path(r'C:\Program Files\Havok\HavokContentTools')
SOURCE = HERE.parent / 'FO4_Reference95_ArmGesture.fbx'
reference = json.loads((PARENT / 'skeleton_backend/2-H3-reference.json').read_text())
bones = reference['bones']
RIG = HERE / 'rig95.txt'
RIG.write_text('[HAVOK SKELETON DEFINITION FILE]\n[BONES START]\n' + '\n'.join(bones) + '\n[END]\n')
tree = ET.parse(BLENDER_KIT / 'config.hko')
root = tree.getroot()
for obj in root.findall('hkobject'):
    cls = obj.get('class')
    for param in obj.findall('hkparam'):
        name = param.get('name')
        if cls == 'hctCreateSkeletonOptions':
            if name == 'rigFile':
                param.text = str(RIG)
            elif name == 'rigNodes':
                param.text = ';'.join(bones) + ';'
        elif cls == 'hctCreateAnimationsOptions' and name == 'rigFilename':
            param.text = ''
        elif cls == 'hctPlatformWriterOptions' and name == 'filename':
            param.text = str(HERE / 'exact95.hkx')
tree.write(HERE / 'exact95.hko', encoding='utf-8', xml_declaration=True)
commands = [
    [str(BLENDER_KIT / 'FBXImporter.exe'), '--noTakes=1', f'--output={HERE / "exact95"}', str(SOURCE)],
    [str(HCT / 'hctStandAloneFilterManager.exe'), f'--settings={HERE / "exact95.hko"}', f'--asset={HERE}', f'--output={HERE}', '--interactive=0', '--standard=1', f'--logfile={HERE / "filter.log"}', str(HERE / 'exact95.hkt')],
]
receipts = []
for index, command in enumerate(commands):
    result = subprocess.run(command, cwd=HERE, capture_output=True, timeout=90)
    (HERE / f'command-{index}.stdout.txt').write_bytes(result.stdout)
    (HERE / f'command-{index}.stderr.txt').write_bytes(result.stderr)
    receipt = {'command': command, 'returncode': result.returncode, 'stdout': result.stdout.decode(errors='replace'), 'stderr': result.stderr.decode(errors='replace')}
    receipts.append(receipt)
    print(json.dumps(receipt))
    (HERE / 'commands.json').write_text(json.dumps(receipts, indent=2))
    if result.returncode not in (0, 1):
        break
out = HERE / 'exact95.hkx'
if out.exists():
    data = out.read_bytes()
    print(json.dumps({'output': str(out), 'length': len(data), 'header': data[:80].hex(' '), 'layout': list(data[16:20]), 'version': data[40:56].decode(errors='replace')}))


