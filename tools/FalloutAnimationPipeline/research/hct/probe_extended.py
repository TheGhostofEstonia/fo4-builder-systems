from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET
import json

HERE = Path(__file__).resolve().parent / 'extended'
HERE.mkdir(exist_ok=True)
KIT = Path(r'C:\Users\taavi\Downloads\Fallout4_AnimationKit_v1-0-5-16694-1-0-5')
BLENDER_KIT = Path(r'C:\Users\taavi\Downloads\Fallout4_Blender_Animation_Kit_v1.7.1')
HCT = Path(r'C:\Program Files\Havok\HavokContentTools')
SOURCE = BLENDER_KIT / 'compile/scene-HU-F1.fbx'
RIG = BLENDER_KIT / 'bonelist.txt'
lines = RIG.read_text().splitlines()
bones = lines[lines.index('[BONES START]') + 1:lines.index('[END]')]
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
        elif cls == 'hctPlatformWriterOptions' and name == 'filename':
            param.text = str(HERE / 'extended128.hkx')
tree.write(HERE / 'extended128.hko', encoding='utf-8', xml_declaration=True)

commands = [
    [str(BLENDER_KIT / 'FBXImporter.exe'), '--noTakes=1', f'--output={HERE / "extended128"}', str(SOURCE)],
    [str(HCT / 'hctStandAloneFilterManager.exe'), f'--settings={HERE / "extended128.hko"}', f'--asset={HERE}', f'--output={HERE}', '--interactive=0', '--standard=1', f'--logfile={HERE / "filter.log"}', str(HERE / 'extended128.hkt')],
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
    if result.returncode != 0:
        break
out = HERE / 'extended128.hkx'
if out.exists():
    data = out.read_bytes()
    print(json.dumps({'output': str(out), 'length': len(data), 'header': data[:80].hex(' '), 'layout': list(data[16:20]), 'version': data[40:56].decode(errors='replace')}))

