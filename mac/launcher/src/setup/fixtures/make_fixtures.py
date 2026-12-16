"""Writes mac/launcher/src/setup/fixtures/*.jsonl from the backend's dry runs + hand-made cases.

    for op in install build "update --install" cleanup: DS_GUI=1 python -I -X utf8 -u setup/run.py $op --dry-run
        --progress jsonl > <dry>/<op with spaces and dashes as _>.out
    python make_fixtures.py <dry> <this folder>

A fixture line is what the backend prints (`@@DS {...}` or text), plus a last `@@EXIT {"code":..,"sawDone":..}`
(what the launcher's runner reports); tests/fake_backend.py replays the same files."""
import json, os, sys
DRY = sys.argv[1]; OUT = sys.argv[2]
ROOT = 'D:\\Games\\DemonsSouls'
T0 = 1797380000.0

def ev(t, _ev, **f):
    d = {'v': 1, 't': round(T0 + t, 3), 'ev': _ev}
    d.update(f)
    return '@@DS ' + json.dumps(d, separators=(',', ':'), ensure_ascii=False)

def exit_(code, saw):
    return '@@EXIT ' + json.dumps({'code': code, 'sawDone': saw})

def real(op):
    """the dry run's lines, with this PC's folder and kit version replaced and times spread out"""
    out = []
    i = 0
    for line in open(os.path.join(DRY, op + '.out'), encoding='utf-8').read().splitlines():
        if line.startswith('@@DS '):
            d = json.loads(line[5:])
            d['t'] = round(T0 + i * 20.0, 3); i += 1
            if 'root' in d: d['root'] = ROOT
            if 'kit' in d: d['kit'] = 'v1.9.0'
            if 'python' in d and d['ev'] == 'hello': d['python'] = '3.13.17'
            d.pop('dry_run', None)
            if d['ev'] == 'cleanup': d['dry_run'] = False
            if d['ev'] == 'plan':   # a fresh PC: nothing is done yet (this PC's dry run had a compiler)
                for s in d['steps']:
                    s['state'] = 'todo'
            if d['ev'] == 'buildplan':
                d['text'] = 'This build compiles 322 files, about 45 minutes on 8 cores.'
            line = '@@DS ' + json.dumps(d, separators=(',', ':'), ensure_ascii=False)
        out.append(line)
    return out

def write(name, lines):
    with open(os.path.join(OUT, name), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')

BOOT = [ev(0, 'plan', op='bootstrap', boot=True, steps=[
            {'id': 'python', 'title': 'Python', 'weight': 1, 'state': 'todo', 'boot': True},
            {'id': 'git', 'title': 'Git', 'weight': 1, 'state': 'todo', 'boot': True}]),
        ev(0.1, 'step', id='python', state='start'),
        ev(1, 'download', id='python', name='Python 3.13.17', host='api.nuget.org', done=4000000, total=15728640),
        ev(3, 'download', id='python', name='Python 3.13.17', host='api.nuget.org', done=15728640, total=15728640),
        ev(4, 'step', id='python', state='done'),
        ev(4.1, 'step', id='git', state='start'),
        ev(8, 'download', id='git', name='MinGit 2.56.0.4', host='github.com', done=41943040, total=41943040),
        ev(9, 'step', id='git', state='done')]

# 1. a full install: the bootstrap, then the backend's real dry run, with a cleanup summary
inst = real('install')
items = [{'path': 'deps/xwin-cache', 'bytes': 1200000000, 'action': 'deleted', 'why': 'download cache'},
         {'path': 'deps/rpcs3', 'bytes': 180000000, 'action': 'deleted', 'why': 'RPCS3 fallback'},
         {'path': 'C:\\Users\\JohnSmith\\AppData\\Roaming\\demons-souls-recomp\\keys\\KEYS', 'bytes': 2048, 'action': 'deleted', 'why': 'PS3 keys file'},
         {'path': 'deps/llvm', 'bytes': 2100000000, 'action': 'kept', 'kind': 'compiler', 'why': 'updates rebuild with it'},
         {'path': 'port/recompiled', 'bytes': 1800000000, 'action': 'kept', 'kind': 'lifted', 'why': 'lifted code'},
         {'path': 'game', 'bytes': 7900000000, 'action': 'kept', 'kind': 'game', 'why': 'game files'}]
inst = [l if '"ev":"cleanup"' not in l else ev(1000, 'cleanup', freed=1380002048, items=items, deep=False, dry_run=False) for l in inst]
# the build reports objects and its plan
k = next(i for i, l in enumerate(inst) if '"id":"build","state":"start"' in l)
inst[k + 1:k + 1] = [ev(500, 'buildplan', compiles=322, chunks=129, spu=6, steps=330, total_chunks=129, minutes=45, jobs=8, big=True, first=True,
                        text='This build compiles 322 files, about 45 minutes on 8 cores.'),
                     '[12/330] Building C object port/CMakeFiles/x.c.obj',
                     ev(520, 'progress', id='build', done=160, total=330, unit='objects'),
                     ev(560, 'progress', id='build', done=330, total=330, unit='objects')]
# the dry run's own build ticks (files 1..3) and its "(dry run)" plan go
inst = [l for i, l in enumerate(inst) if not (i > k + 4 and ('"id":"build","done"' in l or '"text":"(dry run)"' in l))]
k = next(i for i, l in enumerate(inst) if '"id":"compiler","state":"start"' in l) if any('"id":"compiler","state":"start"' in l for l in inst) else None
write('full_install.jsonl', BOOT + inst + [exit_(0, True)])

# 2. a resume: the first steps are done (from disk markers)
plan = json.loads(inst[1][5:])
for s in plan['steps']:
    s['state'] = 'done' if s['id'] in ('venv', 'game', 'decrypt', 'toolkit', 'compiler') else 'todo'
res = [ev(0, 'hello', op='install', kit='v1.9.0', pid=4242, python='3.13.17', root=ROOT),
       ev(1, 'plan', op='install', steps=plan['steps']),
       ev(2, 'step', id='venv', state='skip', why='done'),
       ev(3, 'step', id='lift', state='start'),
       ev(60, 'progress', id='lift', done=64, total=128, unit='chunks'),
       'lift: chunk 64/128',
       ev(120, 'progress', id='lift', done=128, total=128, unit='chunks'),
       ev(121, 'step', id='lift', state='done'),
       ev(122, 'step', id='patch', state='start'),
       ev(130, 'error', step='patch', code='patch_failed', text='a patch did not apply', hint='Press Try again; if it fails again, send the report.'),
       ev(130.1, 'step', id='patch', state='fail'),
       ev(130.2, 'done', ok=False, exit=1),
       exit_(1, True)]
write('resume.jsonl', res)

# 3. check: not enough space
chk = [ev(0, 'hello', op='check', kit='v1.9.0', pid=1, python='3.13.17', root=ROOT),
       ev(1, 'status', image={'kind': 'zip', 'title_id': 'BLES00932', 'supported': True, 'region': 'EU', 'serial': 'BLES-00932', 'name': 'Europe',
                              'encrypted': True, 'key_found': 'none', 'update_104': False, 'redump_page': 'http://redump.org/disc/0/'},
              space={'need': 15032385536, 'free': 9663676416, 'drive': 'D:'},
              compiler={'have': 'none', 'needs_licence': True, 'vcruntime': 'python'},
              state={'game': 'todo', 'decrypt': 'todo', 'toolkit': 'todo', 'lift': 'todo', 'patch': 'todo', 'compiler': 'todo', 'build': 'todo'},
              folder={'path': ROOT, 'problem': None, 'warnings': []}),
       ev(1.1, 'error', step='check', code='disk_space', text='9.0 GB free on D:, 14.0 GB needed', hint='Free some space or choose another drive.',
          need=15032385536, free=9663676416, drive='D:'),
       ev(1.2, 'done', ok=False, exit=1),
       exit_(1, True)]
write('check_disk_space.jsonl', chk)

# 4. cancel in the middle of the build
b = real('build')
k = next(i for i, l in enumerate(b) if '"id":"build","state":"start"' in l)
cancel = b[:k + 1] + [ev(400, 'progress', id='build', done=40, total=330, unit='objects'),
                      '[40/330] Building C object port/x.c.obj',
                      ev(401, 'error', step='build', code='cancelled', text='Stopped.', hint=None),
                      ev(401.1, 'step', id='build', state='fail'),
                      ev(401.2, 'done', ok=False, exit=2),
                      exit_(2, True)]
write('cancel_build.jsonl', cancel)

# 5. a crash: the stream ends without done
crash = res[:6] + ['Windows fatal exception: code 0xc0000409', exit_(0xC0000409, False)]
write('crash.jsonl', crash)

# 6. an update (rebuild: true), then its build as a second process (plan-only first)
up = real('update___install')
up[-1] = up[-1].replace('"rebuild":false', '"rebuild":true,"changed":12')
write('update_install.jsonl', up + [exit_(0, True)])
po = [ev(0, 'hello', op='build', kit='v1.9.1', pid=77, python='3.13.17', root=ROOT),
      ev(1, 'plan', op='build', steps=[{'id': 'venv', 'title': 'Python packages', 'weight': 2, 'state': 'done'},
                                       {'id': 'patches', 'title': "Apply the port's patches", 'weight': 2, 'state': 'todo'},
                                       {'id': 'compiler', 'title': 'Compiler', 'weight': 3, 'state': 'done'},
                                       {'id': 'plan', 'title': 'Plan the build', 'weight': 1, 'state': 'todo'}]),
      ev(2, 'step', id='patches', state='start'), ev(3, 'step', id='patches', state='done'),
      ev(4, 'step', id='plan', state='start'),
      ev(9, 'buildplan', compiles=3, chunks=1, spu=0, steps=5, total_chunks=129, minutes=2, jobs=8, big=False, first=False,
         text='This update recompiles 3 files, about 2 minutes.'),
      ev(9.1, 'step', id='plan', state='done'),
      ev(9.2, 'done', ok=True, exit=0),
      exit_(0, True)]
write('build_plan_only.jsonl', po)
write('build_after_update.jsonl', real('build') + [exit_(0, True)])

# 7. a step this launcher does not know
unk = [ev(0, 'hello', op='build', kit='v2.0.0', pid=5, python='3.13.17', root=ROOT),
       ev(1, 'plan', op='build', steps=[{'id': 'venv', 'title': 'Python packages', 'weight': 2, 'state': 'done'},
                                        {'id': 'shaders', 'title': 'Precompile shaders', 'weight': 4, 'state': 'todo'},
                                        {'id': 'build', 'title': 'Build the game', 'weight': 10, 'state': 'todo'}]),
       ev(2, 'step', id='shaders', state='start'),
       ev(3, 'progress', id='shaders', done=5, total=10, unit='files'),
       '@@DS {"v":2,"t":1797380004,"ev":"sparkle","id":"shaders"}',
       ev(4, 'step', id='shaders', state='done'),
       ev(5, 'step', id='build', state='start'),
       ev(6, 'step', id='build', state='done'),
       ev(7, 'done', ok=True, exit=0),
       exit_(0, True)]
write('unknown_step.jsonl', unk)

# 8. no network while the compiler downloads
net = [ev(0, 'hello', op='install', kit='v1.9.0', pid=9, python='3.13.17', root=ROOT),
       ev(1, 'plan', op='install', steps=[dict(s, state=('done' if s['id'] in ('venv', 'game', 'decrypt', 'toolkit', 'lift', 'patch') else 'todo')) for s in plan['steps']]),
       ev(2, 'step', id='compiler', state='start'),
       ev(3, 'download', id='compiler', name='LLVM 23.1.4', host='github.com', done=104857600, total=293601280),
       'urlopen error [WinError 10051] A socket operation was attempted to an unreachable network',
       ev(4, 'error', step='compiler', code='network', text='github.com could not be reached', hint='Check the connection.', host='github.com'),
       ev(4.1, 'step', id='compiler', state='fail'),
       ev(4.2, 'done', ok=False, exit=1),
       exit_(1, True)]
write('network_error.jsonl', net)

# 9. an older kit: no protocol, only the console's lines
legacy = ['=== [1/6] Extracting the game files', 'extract 1200/4410', '=== [2/6] Decrypting EBOOT.BIN', '=== [4/6] Lifting the PPU code',
          '=== [6/6] Building', '[10/300] Building C object x', 'Done.', exit_(0, False)]
write('legacy_kit.jsonl', legacy)
print('ok')
