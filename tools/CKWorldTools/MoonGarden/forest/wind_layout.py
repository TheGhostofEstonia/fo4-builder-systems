import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
NORTH = 4.3 * 70


def models():
    rows = json.loads((HERE/'wind-models.json').read_bytes())
    spruce = json.loads((HERE/'spruce/wind-models.json').read_bytes())
    for i, row in enumerate(spruce):
        rows.append(dict(row, source=0x3200+i, local=0x7200+i, role='spruce'))
    return {(r['source'] if r.get('master') else 0x01000000|r['source']):r for r in rows}


def placed_base(base, pos, wind):
    row = wind.get(base)
    if row and ('origin' in row or pos[1] >= NORTH):
        return 0x01000000 | row['local']
    return base
