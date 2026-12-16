"""A fake kit for the setup tests: the real setup/ code (and tools/iso_extract.py) in a temporary folder, with no
game, no deps and no .venv. Nothing in it is ever downloaded or built."""
import json, os, shutil, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))


def make(parent=None, name='kit'):
    base = tempfile.mkdtemp(dir=parent)
    root = os.path.join(base, name)
    os.makedirs(root)
    shutil.copytree(os.path.join(REPO, 'setup'), os.path.join(root, 'setup'),
                    ignore=shutil.ignore_patterns('__pycache__', 'tests', 'local_config.json'))
    os.makedirs(os.path.join(root, 'tools'))
    for t in ('iso_extract.py',):
        shutil.copy(os.path.join(REPO, 'tools', t), os.path.join(root, 'tools', t))
    os.makedirs(os.path.join(root, 'patches'))
    with open(os.path.join(root, 'SETUP.bat'), 'w') as f:
        f.write('@echo off\r\n')
    with open(os.path.join(root, 'VERSION'), 'w') as f:
        f.write('v9.9.9-test\n')
    return base, root


def set_need_gb(root, gb):
    p = os.path.join(root, 'setup', 'deps.json')
    with open(p, encoding='utf-8') as f:
        d = json.load(f)
    d['need_gb'] = d['need_gb_after_game'] = gb
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(d, f)


def sfo(title_id):
    """A PARAM.SFO holding TITLE_ID (region.sfo_title_id's format)."""
    key = b'TITLE_ID\0'
    val = title_id.encode() + b'\0'
    kt, dt = 20 + 16, 20 + 16 + len(key) + (-len(key) % 4)
    hdr = b'\0PSF' + struct.pack('<IIII', 0x101, kt, dt, 1)
    ent = struct.pack('<HHIII', 0, 0x0204, len(val), 16, 0)
    return hdr + ent + key + b'\0' * (-len(key) % 4) + val + b'\0' * (16 - len(val))


def dump_folder(parent, title_id):
    d = os.path.join(parent, 'dump')
    os.makedirs(os.path.join(d, 'PS3_GAME', 'USRDIR'))
    with open(os.path.join(d, 'PS3_GAME', 'PARAM.SFO'), 'wb') as f:
        f.write(sfo(title_id))
    return d


def run(root, *args, env=None, text=False, timeout=120):
    """python -I -X utf8 -u setup/run.py <args> as the launcher starts it; (exit code, events, text lines)."""
    e = dict(os.environ, DS_GUI='1', DS_TEST_NO_VS='1', DS_TEST_GAME_RUNNING='0')
    for k in ('DS_PROGRESS', 'DS_HELLO_SENT', 'DS_RUN_WORKER', 'DS_KIT_ROOT', 'DS_LOCK_PID', 'DS_CANCEL_FILE'):
        e.pop(k, None)
    e.update(env or {})
    cmd = [sys.executable, '-I', '-X', 'utf8', '-u', os.path.join(root, 'setup', 'run.py'), *args]
    if not text:
        cmd += ['--progress', 'jsonl']
    r = subprocess.run(cmd, cwd=root, env=e, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    out = r.stdout.decode('utf-8', 'replace')
    events, lines = [], []
    for l in out.splitlines():
        if l.startswith('@@DS '):
            events.append(json.loads(l[5:]))
        else:
            lines.append(l)
    return r.returncode, events, lines + r.stderr.decode('utf-8', 'replace').splitlines()
