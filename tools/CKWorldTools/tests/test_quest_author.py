"""Exercise the shipped CLI as an external client, including revision safety."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

exe = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parents[1] / 'native/build/QuestAuthor.exe'
checks = 0

def check(condition):
    global checks
    checks += 1
    assert condition, f'Check {checks} failed'

def run(*args, expected=0):
    p = subprocess.run([str(exe), *map(str, args)], capture_output=True, encoding='utf-8', timeout=60)
    check(p.returncode == expected)
    return json.loads(p.stdout)

with tempfile.TemporaryDirectory(prefix='QuestAuthor-') as folder:
    root = Path(folder)
    tasks = root / 'tasks with spaces.txt'
    tasks.write_text('Meet the guide\nFind the "key" — Võti\nReturn safely\n', encoding='utf-8-sig')
    out = root / 'revision 1'
    result = run('sequence', '--quest', 'QA_Test', '--input', tasks, '--out', out, '--failure', 'true')
    check(result['ok'])
    workspace = out / 'workspace.ckquest'
    original = workspace.read_bytes()
    report = run('inspect', '--input', workspace)
    check(report['valid'] and not report['native_records_created'] and not report['compiler_run'])
    check(len(report['fragments']) == 5)
    check(any(n['title'] == 'Find the "key" — Võti' for n in report['nodes']))
    for f in report['fragments']:
        check((out / f"stage-{f['stage']}.papyrus.txt").read_text(encoding='utf-8') == f['code'].replace('\r\n', '\n'))
        check(all(m['node'] in {n['id'] for n in report['nodes']} for m in f['source_map']))
    check('CompleteQuest()' in (out / 'stage-40.papyrus.txt').read_text())
    check('FailAllObjectives()' in (out / 'stage-50.papyrus.txt').read_text())
    check((out / 'authoring-input.txt').read_text(encoding='utf-8').startswith('Meet the guide'))
    check(not run('export', '--input', workspace, '--out', out, expected=1)['ok'])
    check(workspace.read_bytes() == original)
    check(not run('sequence', '--quest', 'QA_Test', '--input', tasks, '--out', root/'bad-bool', '--failure', 'yes', expected=1)['ok'])
    check(not run('sequence', '--quest', 'QA_Test', '--input', tasks, '--out', root/'bad-option', '--typo', '1', expected=1)['ok'])
    check(not run('sequence', '--quest', 'QA_Test', '--quest', 'Other', '--input', tasks, '--out', root/'duplicate', expected=1)['ok'])
    check(not run('sequence', '--base', workspace, '--input', tasks, '--out', root/'collision', expected=1)['ok'])
    check(not (root/'collision').exists())

    outline = root/'branch.txt'
    outline.write_text('alias Guide\nstage 100 Branch\nforce Guide GuideRef\nstart scene IntroScene\nif GetStageDone(10)\nshow 100 First\nelseif GetStageDone(20)\nshow 110 Second\nelse\nfail 100\nendif\nnext 120\nstage 120 Done\ncomplete quest\nend\n', encoding='utf-8')
    run('outline', '--base', workspace, '--input', outline, '--out', root/'revision2')
    extended = root/'revision2/workspace.ckquest'
    expanded = run('inspect', '--input', extended)
    check(all(n in expanded['nodes'] for n in report['nodes']))
    guide = next(n for n in expanded['nodes'] if n['kind'] == 'Alias')
    run('refactor', '--base', extended, '--node', guide['id'], '--kind', 'alias', '--value', 'Captain', '--out', root/'revision3')
    renamed = run('inspect', '--input', root/'revision3/workspace.ckquest')
    check(any('Alias_Captain.ForceRefTo' in f['code'] for f in renamed['fragments']))
    stage = next(n for n in renamed['nodes'] if n['kind'] == 'Stage' and n['index'] == 100)
    run('annotate', '--base', root/'revision3/workspace.ckquest', '--node', stage['id'], '--title', 'Choose the captain’s route', '--out', root/'revision4')
    annotated = run('inspect', '--input', root/'revision4/workspace.ckquest')
    check(any(n['title'] == 'Choose the captain’s route' for n in annotated['nodes']))
    run('block', '--base', workspace, '--input', extended, '--prefix', 'Second_', '--stage', 200, '--objective', 200, '--out', root/'block')
    block = run('inspect', '--input', root/'block/workspace.ckquest')
    check(any('Alias_Second_Guide' in f['code'] for f in block['fragments']))
    check(all(n in block['nodes'] for n in report['nodes']))
    check('elseif' in run('syntax')['syntax'])
    dialogue = root/'dialogue.txt'
    dialogue.write_text('The tunnel is flooded. We must take the upper route.', encoding='utf-8')
    run('card', '--base', workspace, '--kind', 'dialogue', '--title', 'Guide warning', '--input', dialogue, '--stage', 10, '--out', root/'dialogue')
    dialogue_report = run('inspect', '--input', root/'dialogue/workspace.ckquest')
    card = next(n for n in dialogue_report['nodes'] if n['kind'] == 'Dialogue')
    check(card['text'] == dialogue.read_text())
    check(any(e['to'] == card['id'] and e['kind'] == 'Data' for e in dialogue_report['edges']))
    check(dialogue_report['fragments'] == report['fragments'])
    run('card', '--base', workspace, '--kind', 'note', '--title', 'Event requirements', '--input', dialogue, '--stage', 999, '--out', root/'missing-stage', expected=1)

    invalid = root/'invalid.txt'
    invalid.write_text('stage 1\nbogus\n', encoding='utf-8')
    failure = run('outline', '--quest', 'Bad', '--input', invalid, '--out', root/'invalid', expected=1)
    check('Line 2' in failure['error'] and not (root/'invalid').exists())
    conflict = root/'conflict.txt'
    conflict.write_text('stage 1\nstart scene Shared\nstage 2\nforce Guard shared\n', encoding='utf-8')
    failure = run('outline', '--quest', 'Bad', '--input', conflict, '--out', root/'conflict', expected=2)
    check(not failure['valid'] and any('Quest-wide' in d['message'] for d in failure['diagnostics']))
    check(not (root/'conflict').exists())
    invalid.write_bytes(b'\xff\xfe\0x')
    run('outline', '--quest', 'Bad', '--input', invalid, '--out', root/'utf8', expected=1)
    invalid.write_text('stage 1\n\0', encoding='utf-8')
    run('outline', '--quest', 'Bad', '--input', invalid, '--out', root/'nul', expected=1)
    invalid.write_bytes(b'x' * (8*1024*1024+1))
    run('inspect', '--input', invalid, expected=1)
    check(workspace.read_bytes() == original)
    check(not list(root.glob('*.pending-*')))
    check(not list(root.rglob('*.pex')) and not list(root.rglob('*.esp')))
print(f'QuestAuthor: {checks} end-to-end checks passed')
