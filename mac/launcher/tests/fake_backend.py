"""A stand-in for setup/run.py that replays a fixture (src/setup/fixtures/*.jsonl) with delays, for the
launcher's screens without a real setup (gui_design.md step 6). Debug builds of the launcher run it through
DS_BACKEND_CMD, e.g. (PowerShell):

    $env:DS_BACKEND_CMD = '["python", "C:/.../mac/launcher/tests/fake_backend.py", "--delay", "300"]'
    npx tauri dev

The launcher appends `<op> [options] --progress jsonl`; the op picks the fixture:
    install -> full_install, build -> build_after_update (--plan-only: build_plan_only),
    update --install -> update_install, update --check / check / status / cleanup -> made here.
DS_FAKE_<OP> (DS_FAKE_INSTALL=network_error, ...) picks another fixture for that op. DS_FAKE_PLAN_COMPILES=N
sets the buildplan event's file count (0: Advanced's Rebuild with nothing to compile). DS_FAKE_PLAN_FAIL_ONCE=1
makes the first build --plan-only in this folder fail (logs/plan_failed.once marks it), for Try again.

Like run.py it holds logs/setup.lock while it runs (install, build, update --install, cleanup) and stops on
logs/cancel.request (error cancelled + done exit 2), unless --ignore-cancel. --crash-at N exits with 0xC0000409
after N lines without a done event. Nothing on the PC is changed except logs/ in the current folder.
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, '..', 'src', 'setup', 'fixtures')


def ev(name, **f):
    d = {'v': 1, 't': round(time.time(), 3), 'ev': name}
    d.update(f)
    return '@@DS ' + json.dumps(d, separators=(',', ':'))


def made(op, a):
    """the quick ops' answers"""
    hello = ev('hello', op=op, kit='v1.9.0', pid=os.getpid(), python='3.13.17', root=os.getcwd())
    if op == 'check':
        image = None
        if a.image:
            low = a.image.lower()
            if 'notds' in low:
                return [hello, ev('error', step='check', code='not_demons_souls', text='This is not Demon\'s Souls.',
                                  hint=None, title_id='BLUS30001'), ev('done', ok=False, exit=1), '@@EXIT {"code":1,"sawDone":true}']
            asia = 'asia' in low
            image = {'kind': 'zip' if low.endswith('.zip') else 'iso', 'title_id': 'BCAS20071' if asia else 'BLES00932',
                     'supported': True, 'region': 'ASIA' if asia else 'EU', 'serial': 'BCAS-20071' if asia else 'BLES-00932',
                     'name': 'Asia' if asia else 'Europe', 'encrypted': True, 'key_found': 'beside' if 'key' in low else 'none',
                     'update_104': asia, 'redump_page': 'http://redump.org/disc/0/'}
        return [hello, ev('status', image=image, space={'need': 15032385536, 'free': 400000000000, 'drive': 'D:'},
                          compiler={'have': 'none', 'needs_licence': True, 'vcruntime': 'python'},
                          state={'game': 'todo', 'decrypt': 'todo', 'toolkit': 'todo', 'lift': 'todo', 'patch': 'todo',
                                 'compiler': 'todo', 'build': 'todo'},
                          folder={'path': os.getcwd(), 'problem': None, 'warnings': []}),
                ev('done', ok=True, exit=0), '@@EXIT {"code":0,"sawDone":true}']
    if op == 'status':
        built = os.environ.get('DS_FAKE_BUILT', '1') == '1'
        return [hello, ev('status', kit='v1.9.0', built='v1.8.2' if built else None, has_build=built,
                          stale=os.environ.get('DS_FAKE_STALE') == '1', region='EU', state={}, lock=None,
                          game_running=False, last=None, no_rebuild=False),
                ev('done', ok=True, exit=0), '@@EXIT {"code":0,"sawDone":true}']
    if op == 'update' and a.check:
        return [hello, ev('update', kind='zip', current='v1.9.0', latest='v1.9.1', notes='- Faster loading\n- Fixes',
                          size=12345678, available=True, behind=None, dirty=False),
                ev('done', ok=True, exit=0), '@@EXIT {"code":0,"sawDone":true}']
    if op == 'build' and a.plan_only and os.environ.get('DS_FAKE_PLAN_FAIL_ONCE') == '1':
        mark = os.path.join('logs', 'plan_failed.once')
        if not os.path.exists(mark):
            os.makedirs('logs', exist_ok=True)
            open(mark, 'w').close()
            return [hello, ev('error', step='plan', code='internal', text='fake backend: the plan failed once', hint=None),
                    ev('done', ok=False, exit=1), '@@EXIT {"code":1,"sawDone":true}']
    if op == 'cleanup':
        items = [{'path': 'deps/llvm', 'bytes': 2100000000, 'action': 'would_delete' if a.dry_run else 'deleted',
                  'why': 'the compiler (updates download it again)'},
                 {'path': 'game', 'bytes': 7900000000, 'action': 'kept', 'kind': 'game', 'why': 'game files'}]
        return [hello, ev('plan', op='cleanup', steps=[{'id': 'cleanup', 'title': 'Clean up', 'weight': 1, 'state': 'todo'}]),
                ev('step', id='cleanup', state='start'),
                ev('cleanup', freed=0 if a.dry_run else 2100000000, items=items, deep=a.deep, dry_run=a.dry_run),
                ev('step', id='cleanup', state='done'), ev('done', ok=True, exit=0), '@@EXIT {"code":0,"sawDone":true}']
    if op == 'android':
        return android(a, hello)
    return None


ANDROID_STEPS = [('bash', 'Git tools', 2), ('tools', 'Android tools', 10), ('deps', 'SDL2 and glslang', 3),
                 ('build', "The game's code for Android", 60), ('apk', 'The app', 5), ('install', 'Install on the phone', 2),
                 ('copy', 'Copy the game files', 17), ('bossrush', 'Boss rush', 2)]


def android(a, hello):
    """run.py android: DS_FAKE_ANDROID = ok | licence (needs --accept-android-licence) | nodevice | other_key | fail"""
    mode = os.environ.get('DS_FAKE_ANDROID', 'ok')
    end = [ev('done', ok=False, exit=1), '@@EXIT {"code":1,"sawDone":true}']
    out = [hello, ev('plan', op='android', steps=[{'id': i, 'title': t, 'weight': w, 'state': 'todo'} for i, t, w in ANDROID_STEPS])]
    out += [ev('step', id='bash', state='skip', why='there'), ev('step', id='tools', state='start')]
    if mode == 'licence' and not a.accept_android_licence:
        return out + [ev('step', id='tools', state='fail'), ev('error', step='tools', code='licence_needed', text='not agreed')] + end
    for d in (10, 40, 70, 100):
        out.append(ev('progress', id='tools', done=d, total=100, unit='%'))
    out += [ev('step', id='tools', state='done'), ev('step', id='deps', state='skip', why='already built'), ev('step', id='build', state='start')]
    for n in range(0, 101, 10):
        out.append(ev('progress', id='build', done=n * 40, total=4000, unit='files'))
    if mode == 'fail':
        return out + [ev('step', id='build', state='fail'), ev('error', step='build', code='build_failed', text='the game code did not build')] + end
    out += [ev('step', id='build', state='done'), ev('step', id='apk', state='start'), ev('step', id='apk', state='done'), ev('step', id='install', state='start')]
    if mode == 'nodevice':
        return out + [ev('step', id='install', state='fail'), ev('error', step='install', code='android_no_device', text='No device found.')] + end
    if mode == 'other_key' and not a.replace_app:
        return out + [ev('step', id='install', state='fail'), ev('error', step='install', code='android_other_key', text='other key')] + end
    out += [ev('step', id='install', state='done'), ev('step', id='copy', state='start')]
    for n in range(0, 101, 10):
        out.append(ev('progress', id='copy', done=n * 80_000_000, total=8_000_000_000, unit='bytes'))
    out += [ev('step', id='copy', state='done'), ev('step', id='bossrush', state='done'), ev('done', ok=True, exit=0),
            '@@EXIT {"code":0,"sawDone":true}']
    return out


def fixture_for(op, a):
    name = os.environ.get('DS_FAKE_' + op.upper())
    if not name:
        name = {'install': 'full_install', 'build': 'build_plan_only' if a.plan_only else 'build_after_update',
                'update': 'update_install'}.get(op)
    if not name:
        return None
    with open(os.path.join(FIXTURES, name + '.jsonl'), encoding='utf-8') as f:
        return f.read().splitlines()


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('--delay', type=int, default=150, help='ms between lines')
    p.add_argument('--crash-at', type=int, default=0)
    p.add_argument('--ignore-cancel', action='store_true')
    p.add_argument('op')
    p.add_argument('rest', nargs='*')
    for o in ('--image', '--target', '--key-file', '--update', '--jobs', '--progress', '--serial'):
        p.add_argument(o)
    for o in ('--key-env', '--low-priority', '--accept-microsoft-license', '--plan-only', '--check', '--install',
              '--deep', '--dry-run', '--accept-android-licence', '--replace-app'):
        p.add_argument(o, action='store_true')
    a = p.parse_args(argv)
    # each command line, for the GUI smoke checks (e.g. that Parallel jobs reached the build)
    os.makedirs('logs', exist_ok=True)
    with open(os.path.join('logs', 'fake_args.log'), 'a', encoding='utf-8') as f:
        f.write(' '.join(sys.argv[1:] if argv is None else argv) + '\n')
    lines = made(a.op, a) or fixture_for(a.op, a)
    if lines is None:
        print(ev('error', code='internal', text=f'fake backend: no fixture for {a.op}'), flush=True)
        print(ev('done', ok=False, exit=3), flush=True)
        return 3
    os.makedirs('logs', exist_ok=True)
    cancel = os.path.join('logs', 'cancel.request')
    lock = os.path.join('logs', 'setup.lock')
    locking = a.op in ('install', 'build', 'cleanup', 'android') or (a.op == 'update' and a.install)
    if locking:
        with open(lock, 'w', encoding='utf-8') as f:
            f.write(json.dumps({'op': a.op, 'pid': os.getpid(), 'start': time.time()}))
    try:
        for n, line in enumerate(lines, 1):
            if line.startswith('@@EXIT '):
                return json.loads(line[7:])['code']
            if a.crash_at and n > a.crash_at:
                print('Windows fatal exception: code 0xc0000409', flush=True)
                if os.name == 'nt':
                    import ctypes
                    ctypes.windll.kernel32.ExitProcess(ctypes.c_uint(0xC0000409))
                os._exit(9)
            if not a.ignore_cancel and os.path.exists(cancel):
                print(ev('error', step=None, code='cancelled', text='Stopped.', hint=None), flush=True)
                print(ev('done', ok=False, exit=2), flush=True)
                return 2
            if line.startswith('@@DS '):
                d = json.loads(line[5:])
                d['t'] = round(time.time(), 3)   # real time, so the window's ETA means something
                if d.get('ev') == 'hello':
                    d['pid'] = os.getpid()
                if d.get('ev') == 'buildplan' and os.environ.get('DS_FAKE_PLAN_COMPILES'):
                    d['compiles'] = int(os.environ['DS_FAKE_PLAN_COMPILES'])
                line = '@@DS ' + json.dumps(d, separators=(',', ':'))
            print(line, flush=True)
            time.sleep(a.delay / 1000)
        return 0
    finally:
        if locking:
            try:
                os.remove(lock)
            except OSError:
                pass


if __name__ == '__main__':
    sys.exit(main())
