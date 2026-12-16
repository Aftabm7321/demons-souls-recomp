"""run.py check, and the launcher's install checks before anything is downloaded (standard library only: these run
on the portable Python before .venv exists).

  check(a, root)     the status event of run.py check: the disc image (region, serial, encrypted, key beside it,
                     update 1.04), space needed / free, the compiler (needs_licence), what is done
  install(a, root)   under DS_GUI=1, before the first step: the folder (characters, UNC, writable), the image, the
                     space, Microsoft's licence -- each a fail(code) (setup/progress.py)
  target(dest, root) the same folder checks for install --target before the kit is copied there

The rules and numbers are setup.py's (and SETUP.bat's): [ ] & in a path break CMake and cmd, % ! break cmd's
expansion in PLAY.bat / BUILD.bat; the long-path note at 100 characters without LongPathsEnabled; need_gb from
setup/deps.json.
"""
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
import progress  # noqa: E402
import runstate  # noqa: E402

BAD_CHARS = '[]&%!'
GB = 1 << 30


def deps(root):
    with open(os.path.join(root, 'setup', 'deps.json'), encoding='utf-8') as f:
        return json.load(f)


def path_problem(p):
    """(code, text) for a folder the build cannot use, or None."""
    p = os.path.abspath(p)
    if p.startswith('\\\\') or p.startswith('//'):
        return 'path_unc', f'{p} is a network folder: install on a local disk (the disc image may stay on the network)'
    bad = sorted({c for c in p if c in BAD_CHARS})
    if bad:
        return 'path_chars', f'{p} has {" ".join(bad)} in it, which the build tools cannot handle: choose another folder'
    return None


def long_paths_enabled():
    if os.name != 'nt':
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\FileSystem') as k:
            return winreg.QueryValueEx(k, 'LongPathsEnabled')[0] == 1
    except OSError:
        return False


def warnings_for(p):
    """Warnings (msg events) for a usable folder: long path, non-ASCII, OneDrive."""
    out = []
    if len(p) > 100 and not long_paths_enabled():
        out.append(f'The folder path is long ({len(p)} characters) and Windows\' long paths are off: the build may '
                   'fail partway. A short folder such as C:\\Games\\DemonsSouls avoids that.')
    if any(ord(c) > 127 for c in p):
        out.append('The folder path has non-English letters in it; some build tools do not cope with them. A plain '
                   'folder such as C:\\Games\\DemonsSouls is safer.')
    if 'onedrive' in p.lower():
        out.append('This folder is synced by OneDrive: it would upload the game files and the build (many GB). A '
                   'folder outside OneDrive is better.')
    return out


def writable(d):
    """Create and delete a probe file in d (made if missing)."""
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, '.ds_write_probe')
        with open(probe, 'w') as f:
            f.write('x')
        os.remove(probe)
        return True
    except OSError:
        return False


def free_bytes(d):
    while d and not os.path.isdir(d):
        parent = os.path.dirname(d)
        d = parent if parent != d else ''
    try:
        return shutil.disk_usage(d).free if d else None
    except OSError:
        return None


def need_bytes(root, st=None):
    """What the remaining steps need on disk (setup/deps.json need_gb; less once the game files are there)."""
    st = st or runstate.state(root, look_for_vs=False)
    d = deps(root)
    if st.get('game') != 'done':
        return d['need_gb'] * GB
    if st.get('build') != 'done':
        return d.get('need_gb_after_game', d['need_gb']) * GB
    return 0


def folder(p, root):
    """fail() when the folder cannot be used; msg warnings otherwise."""
    prob = path_problem(p)
    if prob:
        progress.fail(prob[0], prob[1], path=p)
    if not writable(p):
        progress.fail('not_writable', f'{p} cannot be written to (a protected folder such as Program Files?): '
                      'choose another folder', path=p)
    for w in warnings_for(p):
        progress.msg(w, 'warn', path=p)


def space(p, need):
    free = free_bytes(p)
    if free is not None and need and free < need:
        progress.fail('disk_space', f'{free / GB:.1f} GB free on the drive of {p}; about {need / GB:.0f} GB are '
                      'needed', need=int(need), free=int(free), drive=os.path.splitdrive(os.path.abspath(p))[0] or '/')


def install(a, root):
    """The launcher's checks before an install starts (nothing is downloaded or extracted before they pass)."""
    folder(root, root)
    st = runstate.state(root)
    image = a.image or (a.rest[0] if a.rest else None)
    if st['game'] != 'done':
        if not image:
            progress.fail('image_missing', 'no disc image was given')
        if not os.path.exists(image):
            progress.fail('image_missing', f'the disc image is not there: {image}', image=image)
    space(root, need_bytes(root, st))
    have, needs_licence = runstate.compiler_state(root)
    if have == 'none' and needs_licence and not a.accept_microsoft_license:
        progress.fail('licence_needed', 'Microsoft\'s licence for its C runtime and Windows SDK was not accepted (the '
                      'portable compiler downloads them)', url=deps(root)['deps']['xwin']['licence'])


def target(dest, root):
    """install --target: the same checks for the folder the kit is copied to."""
    if os.path.normcase(os.path.abspath(dest)).startswith(os.path.normcase(os.path.abspath(root)) + os.sep):
        progress.fail('not_writable', f'{dest} is inside the kit\'s own folder: choose another folder', path=dest)
    drive = os.path.splitdrive(os.path.abspath(dest))[0]
    if os.name == 'nt' and drive and not os.path.isdir(drive + os.sep):
        progress.fail('not_writable', f'{dest}: no such drive', path=dest)
    folder(dest, root)
    space(dest, deps(root)['need_gb'] * GB)


# --- run.py check -------------------------------------------------------------------------------------------------

def image_info(image, kits=()):
    """{kind, title_id, region, serial, name, supported, encrypted, key_found, update_104}; raises progress.Failure
    (image_missing / image_unreadable)."""
    import region
    if not image or not os.path.exists(image):
        raise progress.Failure('image_missing', f'the disc image is not there: {image}' if image else
                               'no disc image was given', image=image)
    info = {'kind': 'folder' if os.path.isdir(image) else ('zip' if image.lower().endswith('.zip') else 'iso')}
    check = None
    try:
        if os.path.isdir(image):
            sfo = os.path.join(image, 'PS3_GAME', 'PARAM.SFO')
            if not os.path.isfile(sfo):
                raise progress.Failure('image_unreadable', f'{image} has no PS3_GAME folder')
            with open(sfo, 'rb') as f:
                tid = region.sfo_title_id(f.read())
            info['encrypted'] = False
        else:
            import iso_extract
            tid = iso_extract.title_id(image)
            needs_key, check = iso_extract.probe(image)
            info['encrypted'] = bool(needs_key)
    except progress.Failure:
        raise
    except SystemExit as e:   # iso_extract says what is wrong and exits
        raise progress.Failure('image_unreadable', f'the disc image cannot be read: {e.code}') from None
    except (OSError, ValueError, IndexError, KeyError, EOFError) as e:
        raise progress.Failure('image_unreadable', f'the disc image cannot be read ({e})') from e
    key = region.from_title_id(tid)
    info['title_id'] = tid
    info['supported'] = bool(key)
    if key:
        r = region.REGIONS[key]
        info.update(region={'US': 'US', 'EU': 'EU', 'ASIA': 'ASIA', 'JAPAN': 'JP'}.get(key, key), serial=r['serial'],
                    name=r['name'], update_104=bool(r.get('update')), redump_page=r['redump_page'])
    info['key_found'] = key_beside(image, check, kits) if info.get('encrypted') else 'none'
    return info


def key_beside(image, check=None, kits=()):
    """'beside' when a key file next to the image (<name>.dkey / .key / .txt, or any .dkey there) fits it, or the
    launcher's remembered key (game.dkey in the kit or the install folder, which setup.py reads too); when it
    cannot be tried here (no cryptography package before .venv) a .dkey counts as found."""
    stem = os.path.splitext(image)[0]
    d = os.path.dirname(os.path.abspath(image))
    cands = [stem + e for e in ('.dkey', '.key', '.txt') if os.path.isfile(stem + e)]
    try:
        cands += [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.lower().endswith('.dkey')]
    except OSError:
        pass
    cands += [os.path.join(k, 'game.dkey') for k in kits if k and os.path.isfile(os.path.join(k, 'game.dkey'))]
    if not cands:
        return 'none'
    try:
        import iso_extract
        import cryptography  # noqa: F401
    except ImportError:
        return 'beside' if any(c.lower().endswith('.dkey') for c in cands) else 'none'
    for c in cands:
        try:
            if check is None or check(iso_extract.parse_key(c)):
                return 'beside'
        except (ValueError, OSError):
            continue
    return 'none'


def vcruntime_for_xwin(root):
    """Where xwin.exe will get VCRUNTIME140.dll (+ _1) from: 'system' (System32 has it), 'python' (next to the
    portable Python: copied next to xwin.exe, app-local, nothing installed) or 'missing' (the compiler step then
    fails with code compiler). The nuget Python package is expected to carry both DLLs; this says whether it did."""
    names = ('vcruntime140.dll', 'vcruntime140_1.dll')
    sysdir = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32')
    if os.name != 'nt' or (os.environ.get('DS_TEST_NO_VCRT') != '1' and os.path.isfile(os.path.join(sysdir, names[0]))):
        return 'system'
    py = os.path.join(root, 'deps', 'python', 'tools')
    return 'python' if all(os.path.isfile(os.path.join(py, n)) for n in names) else 'missing'


def check(a, root):
    """run.py check: one status event (gui_design.md 4.4); an error event too when the image is not usable."""
    image = a.image or (a.rest[0] if a.rest else None)
    target_dir = a.target or root
    st = runstate.state(root)
    have, needs_licence = runstate.compiler_state(root)
    payload = {'space': {'need': int(need_bytes(root, st)), 'free': free_bytes(target_dir),
                         'drive': os.path.splitdrive(os.path.abspath(target_dir))[0] or '/'},
               'compiler': {'have': have, 'needs_licence': bool(have == 'none' and needs_licence),
                            'vcruntime': vcruntime_for_xwin(root) if have == 'none' else None},
               'state': {k: v for k, v in st.items() if k not in ('venv', 'cleanup', 'launcher')},
               'folder': {'path': target_dir, 'problem': (path_problem(target_dir) or (None,))[0],
                          'warnings': warnings_for(target_dir)}}
    err = None
    payload['image'] = None
    if image:
        try:
            payload['image'] = image_info(image, (root, a.target))
            if not payload['image']['supported']:
                err = ('not_demons_souls', 'This is not a Demon\'s Souls disc this port supports: '
                       f'{payload["image"].get("title_id") or "not recognised"}', {'title_id': payload['image'].get('title_id')})
        except progress.Failure as e:
            payload['image'] = None
            err = (e.code, e.text, e.extra)
    progress.emit('status', **payload)
    if err:
        progress.emit('error', code=err[0], text=err[1], hint=progress.HINTS.get(err[0]), **err[2])
        return 1
    return 0
