"""Copy a built-in image output and record its actual native dimensions."""
from pathlib import Path
import json,shutil,struct,sys
root=Path(__file__).parent
identifier=sys.argv[1]
record_path=root/'generation'/f'{identifier}.json'
record=json.loads(record_path.read_text(encoding='utf-8'))
source=Path(record['source_path'])
target=root/'artwork'/f'{identifier}.png'
target.parent.mkdir(parents=True,exist_ok=True)
with source.open('rb') as stream:
    header=stream.read(32)
assert header[:8]==b'\x89PNG\r\n\x1a\n',source
width,height=struct.unpack('>II',header[16:24])
if target.exists():raise FileExistsError(target)
shutil.copy2(source,target)
record.update(artwork_path=str(target),native_dimensions=[width,height],built_in_tool=True)
record_path.write_text(json.dumps(record,indent=2),encoding='utf-8')
print(json.dumps({'id':identifier,'native_dimensions':[width,height],'artwork_path':str(target)}))
