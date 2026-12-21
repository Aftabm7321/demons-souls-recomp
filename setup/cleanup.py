"""After the setup and after every update: delete what was only needed to set up, keep the compiler and what an
update needs (docs/NOTES.md fix 242). The user's rule: "keep the compiler, delete everything else".

  python setup/cleanup.py [--dry-run] [--android] [--deep] [--root DIR]

Deleted (each only once the step that needed it is done):
  deps/rpcs3, deps/7zr.exe           the RPCS3 fallback that decrypted EBOOT.BIN (once EBOOT.elf is there)
  deps/xwin-bin                      xwin.exe, which fetched the Microsoft CRT + SDK (once deps/xwin is complete;
                                     build.py downloads it again if deps/xwin is ever lost)
  deps/xwin-cache, deps/*.part, deps/*.download, deps/*.7z, deps/update.zip, deps/vc_redist.x64.exe,
  deps/pip-cache                     downloads and half-finished unpacks (the unfinished ones only while no other
                                     setup or build holds logs/setup.lock: they may be its downloads in progress)
  port/build_opt/CMakeFiles/<v>/CompilerId*   CMake's compiler-identification scratch
  updates/*<title ID>*.pkg           the Asian / Japanese update 1.04 once it is installed in game/ (only
                                     that title's .pkg: another one in updates/ is the player's)
  port/.stage, port/game, port/.lifted.old.patch
                                     the lift's staging folder and its copy of EBOOT.ELF (nothing reads them)
  *.old next to a kit file           what setup/update.py set aside while a file was in use
  the PS3 key file                   the one tools/fetch_keys.py wrote outside this folder (the path the setup
                                     recorded in logs/setup_state.json, else its default place; once EBOOT.elf is
                                     there; it is fetched again when an update needs it)
  --deep ("Remove everything but the game"; refused while the game runs): also the compiler (deps/llvm,
    deps/xwin) and the build's objects (port/build_opt but the game's exe, its runtime files and built/). The next
    update downloads the compiler again and rebuilds everything.
  --android (android/setup.sh), only in the folder's own Android SDK (deps/android):
    deps/android/sdk/cmdline-tools   sdkmanager (fetched again when a package is missing)
    deps/android/src                 SDL2 + glslang sources and their build folders (the built prefix stays)
    the Gradle distribution's .zip, the SDK's .temp / .downloadIntermediates, deps/android/jdk-17.part
    android/app/build (but the APK), android/app/jniLibs, android/.gradle, android/build

Kept: the compiler (deps/llvm, deps/xwin, the NDK), deps/python + .venv (BUILD, PLAY and the launcher run them;
cmake + ninja live there), git (deps/mingit, deps/portablegit: every update re-applies patches with it),
deps/ps3recomp with its .git, game/, port/ (recompiled code, build folders and objects: an update compiles only
what changed), saves, settings, logs.

DS_KEEP_SETUP_TOOLS=1, or "keep_setup_tools": true in setup/local_config.json: nothing is deleted (developers).
Never stops a setup or a build: whatever cannot be deleted (a file in use) is left and said.
"""
import json, os, shutil, stat, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import progress                                                  # noqa: E402
import runstate                                                  # noqa: E402
NDK_V = '28.2.13676358'   # android/setup.sh's
# what the folder's own Android SDK must hold before sdkmanager may go (android/setup.sh's want list)
SDK_NEEDS = (os.path.join('ndk', NDK_V, 'build', 'cmake', 'android.toolchain.cmake'),
             os.path.join('build-tools', '35.0.0'), os.path.join('build-tools', '34.0.0'),
             os.path.join('platforms', 'android-35'))
# never descended into when looking for *.old (setup/update.py's KEEP: never written by an update either)
SKIP_TOP = {'game', 'game_remaster', 'game_mod', 'game_bossrush', 'game_coop', 'updates', 'bossrush', 'port', 'deps',
            '.venv', '.git', 'hdd0', 'hdd1', 'gamedata', 'logs', 'perf', 'captures', 'mods', 'game_mods',
            'dev_flash', 'no_flash', 'textures', 'game_random', 'random'}
# files update.py never writes (setup/update.py's KEEP): a "<name>.old" next to one is the player's, not an update's
KEEP_FILES = {'launcher.ini', 'update_pending.txt'}
SKIP_ANY = {'.git', '.gradle', 'build', 'node_modules', 'target', '__pycache__'}   # build output, at any depth


def say(msg=''):
    print(msg, flush=True)


def keep_all(root, env=None):
    """The developer's opt-out: DS_KEEP_SETUP_TOOLS=1, or keep_setup_tools in setup/local_config.json."""
    env = os.environ if env is None else env
    if env.get('DS_KEEP_SETUP_TOOLS', '').strip() not in ('', '0'):
        return 'DS_KEEP_SETUP_TOOLS=1'
    try:
        with open(os.path.join(root, 'setup', 'local_config.json'), encoding='utf-8') as f:
            if json.load(f).get('keep_setup_tools'):
                return 'keep_setup_tools in setup/local_config.json'
    except (OSError, ValueError, AttributeError):
        pass
    return None


def recorded_keys_file(root):
    """The key file the setup recorded (logs/setup_state.json keys_file: tools/fetch_keys.py's last line)."""
    k = runstate.load_state(root).get('keys_file')
    if not (isinstance(k, str) and k):
        return None
    # only a file in tools/fetch_keys.py's own place (<data>/demons-souls-recomp/keys/self_keys.txt): with
    # DES_SELF_KEYS the player named the file, and it is theirs (it stays, like any file outside this folder)
    parts = os.path.normcase(os.path.abspath(k)).replace('\\', '/').split('/')
    return k if parts[-3:] == ['demons-souls-recomp', 'keys', 'self_keys.txt'] else None


def default_keys_file(env=None):
    """Where tools/fetch_keys.py puts the key file when nobody chose another place (its default_path() without
    the DES_SELF_KEYS override: a file the player named is theirs and stays)."""
    env = os.environ if env is None else env
    home = os.path.expanduser('~')
    if os.name == 'nt':
        base = env.get('LOCALAPPDATA') or os.path.join(home, 'AppData', 'Local')
    elif sys.platform == 'darwin':
        base = os.path.join(home, 'Library', 'Application Support')
    else:
        base = env.get('XDG_DATA_HOME') or os.path.join(home, '.local', 'share')
    return os.path.join(base, 'demons-souls-recomp', 'keys', 'self_keys.txt')


def _has_elf(root):
    usr = os.path.join(root, 'game', 'PS3_GAME', 'USRDIR')
    return any(os.path.isfile(os.path.join(usr, n)) for n in ('EBOOT.elf', 'EBOOT.ELF'))


def _update_installed(root):
    """The title ID (BCAS20071, BCJS30022) whose update 1.04 is installed in game/, else None."""
    try:
        with open(os.path.join(root, 'game', '.update'), encoding='utf-8') as f:
            u = json.load(f)
        if u.get('version') == '01.04' and str(u.get('title_id') or '').strip():
            return str(u['title_id']).strip().upper().replace('-', '')
    except (OSError, ValueError, AttributeError):
        pass
    return None


def _ls(d):
    try:
        return sorted(os.listdir(d))
    except OSError:
        return []


# --deep keeps these of port/build_opt: the game's exe, what runs beside it and what PLAY.bat / status read
DEEP_KEEP_BUILD = ('DemonsSoulsRecomp.exe', 'DemonsSoulsRecomp', 'no_avx2.txt', 'v3.txt', 'built')
DEEP_KEEP_EXT = ('.exe', '.dll', '.pdb', '.txt', '.json', '.ini', '.bin')


def plan(root, android=False, keys_file=None, env=None, partial=True, deep=False):
    """What to delete: [(absolute path, why)]. Looks only; nothing is changed. partial=False: unfinished
    downloads stay (another setup or build may be writing them)."""
    out = []

    def add(path, why):
        if os.path.lexists(path):
            out.append((path, why))

    deps = os.path.join(root, 'deps')
    elf = _has_elf(root)
    if elf:
        add(os.path.join(deps, 'rpcs3'), 'RPCS3 (only decrypted EBOOT.BIN)')
        add(os.path.join(deps, '7zr.exe'), '7-Zip (only unpacked RPCS3)')
    if os.path.isfile(os.path.join(deps, 'xwin', '.ds_done')):
        add(os.path.join(deps, 'xwin-bin'), 'xwin.exe (only fetched the C runtime + SDK)')
    for n in ('xwin-cache', 'update.zip', 'vc_redist.x64.exe', 'pip-cache'):
        add(os.path.join(deps, n), 'a download')
    for n in _ls(deps):
        if partial and n.endswith(('.part', '.download', '.download.exe', '.7z')):
            add(os.path.join(deps, n), 'an unfinished download')
    for v in _ls(os.path.join(root, 'port', 'build_opt', 'CMakeFiles')):
        d = os.path.join(root, 'port', 'build_opt', 'CMakeFiles', v)
        for n in _ls(d):
            if n.startswith('CompilerId'):
                add(os.path.join(d, n), 'CMake\'s compiler check')
    tid = _update_installed(root)
    if tid:   # only that update's own .pkg (tools/ps3_update.py find's rule: the title ID in its name)
        for n in _ls(os.path.join(root, 'updates')):
            if n.lower().endswith('.pkg') and tid in n.upper() and os.path.isfile(os.path.join(root, 'updates', n)):
                add(os.path.join(root, 'updates', n), 'update 1.04 (installed)')
    port = os.path.join(root, 'port')
    if os.path.isfile(os.path.join(port, '.lifted')):   # a finished lift; an unfinished one keeps its stage
        add(os.path.join(port, '.stage'), 'the lift\'s staging folder')
        add(os.path.join(port, 'game'), 'the lift\'s copy of EBOOT.ELF')
        add(os.path.join(port, '.lifted.old.patch'), 'a temporary patch')
    for d, dirs, files in os.walk(root):
        top = os.path.normcase(d) == os.path.normcase(root)
        if top:   # Windows does not tell Mods from mods
            dirs[:] = [x for x in dirs if x.lower() not in SKIP_TOP]
        dirs[:] = [x for x in dirs if x.lower() not in SKIP_ANY and not _is_link(os.path.join(d, x))]
        for f in files:
            if top and f[:-4].lower() in KEEP_FILES:
                continue
            if f.endswith('.old') and os.path.isfile(os.path.join(d, f[:-4])):
                add(os.path.join(d, f), 'set aside by an update')
    kf = (recorded_keys_file(root) or default_keys_file(env)) if keys_file is None else keys_file
    if elf and kf:
        add(kf, 'the PS3 keys (fetched again when needed)')
    if android:
        out += plan_android(root)
    if deep:
        out += plan_deep(root)
    return out


def plan_deep(root):
    """--deep: the compiler and the build's objects too; the game files, the built exe and its runtime files stay."""
    out = []
    for n, why in (('llvm', 'the compiler (downloaded again by the next update)'),
                   ('xwin', 'the Microsoft CRT + SDK (downloaded again by the next update)')):
        p = os.path.join(root, 'deps', n)
        if os.path.lexists(p):
            out.append((p, why))
    b = os.path.join(root, 'port', 'build_opt')
    for n in _ls(b):
        p = os.path.join(b, n)
        if n in DEEP_KEEP_BUILD or (os.path.isfile(p) and n.lower().endswith(DEEP_KEEP_EXT)):
            continue
        out.append((p, 'build objects (the next build compiles everything again)'))
    return out


# What stays, with the reason (the cleanup event's "kept" items; the launcher's summary)
KEPT = ((('deps', 'llvm'), 'compiler', 'the compiler: updates rebuild with it'),
        (('deps', 'xwin'), 'compiler', 'the Microsoft CRT + SDK: updates rebuild with it'),
        (('deps', 'python'), 'tools', 'Python: the launcher, BUILD and PLAY run it'),
        (('.venv',), 'tools', 'the Python environment (CMake, Ninja)'),
        (('deps', 'mingit'), 'tools', 'Git: updates re-apply patches with it'),
        (('deps', 'ps3recomp'), 'tools', 'the recompiler and runtime'),
        (('port', 'recompiled'), 'lifted', 'lifted code: updates compile only what changed'),
        (('port', 'spu'), 'lifted', 'lifted SPU code'),
        (('port', 'build_opt'), 'build', 'the build: updates compile only what changed'),
        (('game',), 'game', 'the game files'))


def kept_items(root, deleted=()):
    gone = {os.path.normcase(os.path.abspath(p)) for p in deleted}
    out = []
    for rel, kind, why in KEPT:
        p = os.path.join(root, *rel)
        if os.path.isdir(p) and os.path.normcase(os.path.abspath(p)) not in gone:
            out.append({'path': '/'.join(rel), 'bytes': size(p), 'action': 'kept', 'kind': kind, 'why': why})
    return out


def _rel(root, ap):
    r = os.path.normcase(os.path.abspath(root)) + os.sep
    return os.path.relpath(ap, root).replace(os.sep, '/') if os.path.normcase(ap).startswith(r) else ap


def plan_android(root):
    out = []

    def add(path, why):
        if os.path.lexists(path):
            out.append((path, why))

    a = os.path.join(root, 'deps', 'android')
    sdk = os.path.join(a, 'sdk')
    if os.path.isdir(sdk):   # only the SDK this folder made; one the player set up elsewhere is never touched
        if all(os.path.exists(os.path.join(sdk, p)) for p in SDK_NEEDS):
            add(os.path.join(sdk, 'cmdline-tools'), 'sdkmanager (fetched again when a package is missing)')
        for n in ('.temp', '.downloadIntermediates'):
            add(os.path.join(sdk, n), 'SDK downloads')
    prefix = os.path.join(a, 'prefix-arm64', 'lib')
    if os.path.isfile(os.path.join(prefix, 'libSDL2.so')) and os.path.isfile(os.path.join(prefix, 'libglslang.a')):
        add(os.path.join(a, 'src'), 'SDL2 + glslang sources (built)')
    add(os.path.join(a, 'jdk-17.part'), 'an unfinished download')
    dists = os.path.join(a, 'gradle', 'wrapper', 'dists')
    for v in _ls(dists):
        for h in _ls(os.path.join(dists, v)):
            hd = os.path.join(dists, v, h)
            for z in _ls(hd):
                # the wrapper's own "unpacked" mark (<zip>.ok) stays: with it the wrapper never needs the zip again
                if z.endswith('.zip') and os.path.isfile(os.path.join(hd, z + '.ok')):
                    add(os.path.join(hd, z), 'the Gradle download (unpacked)')
    app = os.path.join(root, 'android', 'app')
    if os.path.isfile(os.path.join(app, 'build', 'outputs', 'apk', 'debug', 'app-debug.apk')):
        for n in _ls(os.path.join(app, 'build')):
            if n != 'outputs':
                add(os.path.join(app, 'build', n), 'APK build files')
        add(os.path.join(app, 'jniLibs'), 'the APK\'s copy of libmain.so')
        add(os.path.join(root, 'android', '.gradle'), 'Gradle\'s project cache')
        add(os.path.join(root, 'android', 'build'), 'APK build files')
    return out


def size(path):
    try:
        st = os.lstat(path)
    except OSError:
        return 0
    if not stat.S_ISDIR(st.st_mode) or _is_link(path):
        return st.st_size
    n = 0
    for d, dirs, files in os.walk(path):
        dirs[:] = [x for x in dirs if not _is_link(os.path.join(d, x))]
        for f in files:
            try:
                n += os.lstat(os.path.join(d, f)).st_size
            except OSError:
                pass
    return n


def _is_link(p):
    """A symlink, or a Windows junction / mount point. os.path.isjunction is Python 3.12+ and
    os.walk descends into junctions before 3.12, but .venv may still be an older Python from before fix 242: the
    file attribute works on every version."""
    try:
        if os.path.islink(p):
            return True
        st = os.lstat(p)
    except OSError:
        return False
    # a junction / mount point (IO_REPARSE_TAG_MOUNT_POINT); OneDrive's placeholders are reparse points too, but plain
    # folders to delete
    return (bool(getattr(st, 'st_file_attributes', 0) & 0x400) and
            getattr(st, 'st_reparse_tag', 0) == getattr(stat, 'IO_REPARSE_TAG_MOUNT_POINT', 0xA0000003))


def _remove(path):
    def again(fn, p, _exc):   # read-only files (git's objects, unpacked archives): writable, then once more
        try:
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
            fn(p)
        except OSError:
            pass
    if _is_link(path):   # a link or junction: the link goes, never what it points at
        try:
            os.unlink(path)
        except OSError:
            os.rmdir(path)
    elif os.path.isdir(path):
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=again)
        else:
            shutil.rmtree(path, onerror=lambda fn, p, e: again(fn, p, e))
    else:
        try:
            os.remove(path)
        except PermissionError:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            os.remove(path)


def human(n):
    for unit in ('bytes', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f'{n:.0f} {unit}' if unit in ('bytes', 'KB') else f'{n:.1f} {unit}'
        n /= 1024.0


def kept(root):
    """What stays, for the summary line: the compiler first."""
    names = []
    for rel, label in ((('deps', 'llvm'), 'LLVM'), (('deps', 'xwin'), 'the Microsoft CRT + SDK'),
                       (('deps', 'android', 'sdk', 'ndk'), 'the Android NDK')):
        if os.path.isdir(os.path.join(root, *rel)):
            names.append(label)
    return names


def run(root=ROOT, android=False, dry_run=False, keys_file=None, env=None, deep=False):
    """Clean up; returns (bytes freed, paths deleted, paths that could not be deleted). One summary line, and the
    protocol's cleanup event (what was deleted and what was kept, with sizes and reasons)."""
    why = keep_all(root, env)
    if why:
        say(f'  cleanup: skipped ({why}); the setup\'s downloads and tools stay')
        progress.emit('cleanup', freed=0, items=[], skipped=why)
        return 0, [], []
    root_n = os.path.normcase(os.path.abspath(root)) + os.sep
    kf = (recorded_keys_file(root) or default_keys_file(env)) if keys_file is None else keys_file
    other = runstate.lock_held_by_other(root)   # another run's downloads may be in progress: their .part stay
    xwin_done = os.path.join(root, 'deps', 'xwin', '.ds_done')
    if deep and not dry_run and os.path.isfile(xwin_done):   # a folder set up before build.py wrote the mark
        try:
            with open(os.path.join(root, *runstate.LICENCE_MARK), 'a', encoding='utf-8'):
                pass
        except OSError:
            pass
    freed, done, failed, items = 0, [], [], []
    for path, reason in plan(root, android, kf, env, partial=not other, deep=deep):
        ap = os.path.abspath(path)
        if not (os.path.normcase(ap).startswith(root_n) or (kf and ap == os.path.abspath(kf))):
            continue   # never anything outside this folder but the key file
        n = size(ap)
        if dry_run:
            say(f'  would delete {os.path.relpath(ap, root) if os.path.normcase(ap).startswith(root_n) else ap}'
                f' ({human(n)}: {reason})')
            freed += n; done.append(ap)
            items.append({'path': _rel(root, ap), 'bytes': n, 'action': 'would_delete', 'why': reason})
            continue
        try:
            _remove(ap)
        except OSError:
            pass
        if os.path.lexists(ap):
            failed.append(ap)
            freed += n - size(ap)
            items.append({'path': _rel(root, ap), 'bytes': n, 'action': 'failed', 'why': reason + ' (in use)'})
        else:
            freed += n; done.append(ap)
            items.append({'path': _rel(root, ap), 'bytes': n, 'action': 'deleted', 'why': reason})
            if kf and ap == os.path.abspath(kf):
                try:
                    os.rmdir(os.path.dirname(ap))   # keys/ when it is empty now
                except OSError:
                    pass
    k = kept(root)
    msg = (f'  cleanup: {"would free" if dry_run else "freed"} {human(freed)} ({len(done)} setup-only item'
           f'{"" if len(done) == 1 else "s"})' if done else '  cleanup: nothing to delete')
    msg += '; kept ' + (', '.join(k) + ' (the compiler) and ' if k else '') + 'what updates need'
    if failed:
        msg += f'; {len(failed)} in use, left for next time'
    say(msg + (' (DS_KEEP_SETUP_TOOLS=1 keeps everything)' if done and not dry_run else ''))
    try:
        items += kept_items(root, done if not dry_run else ())
    except OSError:
        pass
    progress.emit('cleanup', freed=int(freed), items=items, deep=bool(deep), dry_run=bool(dry_run))
    return freed, done, failed


def safe_run(**kw):
    """For the setup and the build: a cleanup problem is said, never a reason to fail."""
    try:
        return run(**kw)
    except Exception as e:   # noqa: BLE001
        say(f'  cleanup: skipped ({e})')
        return 0, [], []


if __name__ == '__main__':
    a = sys.argv[1:]
    root = ROOT
    if '--root' in a:
        i = a.index('--root'); root = os.path.abspath(a[i + 1]); del a[i:i + 2]
    unknown = [x for x in a if x not in ('--dry-run', '--android', '--deep', '-h', '--help')]
    if unknown or '-h' in a or '--help' in a:
        say(__doc__)
        sys.exit(2 if unknown else 0)
    if '--deep' in a and runstate.game_running(root):
        say('  cleanup --deep: the game is running; close it first')
        sys.exit(1)
    safe_run(root=root, android='--android' in a, dry_run='--dry-run' in a, deep='--deep' in a)
    sys.exit(0)
