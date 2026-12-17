"""run.py android: the Android page of the launcher. android/setup.sh (the tools, the app built from the player's own
game, installed on the phone with the game files copied over) run with no console and no questions.

  run.py android [--accept-android-licence] [--serial S] [--replace-app] --progress jsonl

setup.sh needs bash: the Git for Windows one (never WSL's). An installed Git is used; else Git for Windows' portable
build (PortableGit, pinned in deps.json, 60 MB) is downloaded into deps/portablegit -- nothing is installed.
setup.sh sends its own step / progress / error events (android/gui.sh, DS_GUI=1); this op sends the plan, the
'bash' step and the done. Without --accept-android-licence the tools are not downloaded: a missing one ends the run
with the error licence_needed, which the launcher answers with its one dialog (about 1.5 GB, Google's licence).
"""
import json, os, shutil, subprocess, sys

import progress

# (id, title, weight): android/setup.sh's steps after 'bash'; tests/test_android_op.py keeps them equal
STEPS = (('bash', 'Git tools', 2), ('tools', 'Android tools', 10), ('deps', 'SDL2 and glslang', 3),
         ('build', "The game's code for Android", 60), ('apk', 'The app', 5), ('install', 'Install on the phone', 2),
         ('copy', 'Copy the game files', 17), ('bossrush', 'Boss rush', 2))


def _bash_candidates(env):
    pf = env.get('ProgramFiles', r'C:\Program Files')
    pf86 = env.get('ProgramFiles(x86)')
    local = env.get('LocalAppData')
    out = [os.path.join(pf, 'Git', 'bin', 'bash.exe')]
    if pf86:
        out.append(os.path.join(pf86, 'Git', 'bin', 'bash.exe'))
    if local:
        out.append(os.path.join(local, 'Programs', 'Git', 'bin', 'bash.exe'))
    # git.exe on PATH: <git>\cmd\git.exe or <git>\bin\git.exe -> <git>\bin\bash.exe (WSL's bash is never on this list)
    for d in env.get('PATH', '').split(os.pathsep):
        if d and os.path.isfile(os.path.join(d, 'git.exe')):
            out.append(os.path.join(d, '..', 'bin', 'bash.exe'))
    return out


def find_bash(root, env=None):
    """Git for Windows' bash.exe: an installed Git, else deps/portablegit's. None when neither is there."""
    env = os.environ if env is None else env
    if os.name != 'nt':
        return shutil.which('bash')
    for c in _bash_candidates(env) + [os.path.join(root, 'deps', 'portablegit', 'bin', 'bash.exe')]:
        if os.path.isfile(c):
            return os.path.normpath(c)
    return None


def fetch_bash(root):
    """PortableGit into deps/portablegit (checked against deps.json's sha256, unpacked by its own 7-Zip SFX)."""
    import dl
    with open(os.path.join(root, 'setup', 'deps.json'), encoding='utf-8') as f:
        pin = json.load(f)['deps']['portablegit']
    dest = os.path.join(root, 'deps', 'portablegit')
    part = dest + '.part'
    exe = dest + '.download.exe'
    dl.fetch(pin['url'], exe, pin['sha256'], pin['name'], 'bash', pin.get('size_mb', 60) << 20)
    try:
        shutil.rmtree(part, ignore_errors=True)
        rc = subprocess.run([exe, '-o' + part, '-y'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL).returncode
        if rc:
            raise progress.Failure('internal', f'{pin["name"]} could not be unpacked (it stopped with code {rc})')
        shutil.rmtree(dest, ignore_errors=True)
        os.replace(part, dest)
    finally:
        for p in (exe, exe + '.part'):
            try:
                os.remove(p)
            except OSError:
                pass
        shutil.rmtree(part, ignore_errors=True)
    b = os.path.join(dest, 'bin', 'bash.exe')
    progress.check_written(b, pin['name'])
    return b


def command(bash, root, a):
    """The bash command line and its environment."""
    args = ['--yes'] if a.accept_android_licence else []
    if a.replace_app:
        args.append('--replace-app')
    env = dict(os.environ, DS_GUI='1', DS_P=root)
    if progress.jsonl():
        env['DS_PROGRESS'] = 'jsonl'
    if a.serial:
        env['ANDROID_SERIAL'] = a.serial
    if os.name == 'nt':
        sh = 'cd "$(cygpath -u "$DS_P")" && android/setup.sh ' + ' '.join(args)
        return [bash, '--login', '-c', sh], env
    return [bash, os.path.join(root, 'android', 'setup.sh')] + args, env


def plan(bash_ready):
    progress.emit('plan', op='android', steps=[{'id': i, 'title': t, 'weight': w,
                                               'state': 'done' if i == 'bash' and bash_ready else 'todo'}
                                              for i, t, w in STEPS])


def op_android(a, root, tee_run):
    if not os.path.isfile(os.path.join(root, 'android', 'setup.sh')):
        progress.fail('internal', 'this folder has no android/setup.sh: update the game folder first')
    bash = find_bash(root)
    plan(bool(bash))
    if bash:
        progress.step('bash', 'skip', why='there')
    else:
        progress.step('bash', 'start')
        try:
            bash = fetch_bash(root)
        except progress.Failure as e:
            progress.step('bash', 'fail')
            progress.fail_from(e)
        progress.step('bash', 'done')
    cmd, env = command(bash, root, a)
    log = os.path.join(root, 'logs', 'setup_android.log') if progress.jsonl() else None
    rc, _, seen = tee_run(cmd, root, log, env, kill_on_cancel=True)
    if progress.cancelled():
        progress.fail('cancelled', 'Stopped: what was finished is kept, the next run goes on from there.')
    if rc:
        if not seen.get('error'):
            progress.fail('internal', f'the Android setup stopped unexpectedly (exit code {rc & 0xFFFFFFFF:#x}); '
                                      'the log has the details')
        return 1, {}
    return 0, {}
