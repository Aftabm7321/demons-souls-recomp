"""The machine-readable progress protocol v1 (docs/LAUNCHER.md): what the launcher's setup and update screens read.

Every event is one line on stdout, "@@DS " + one JSON object, UTF-8, flushed at once -- only when DS_PROGRESS=jsonl
(run.py --progress jsonl sets it, so the tools it starts inherit it). Every event is also appended (without the
prefix) to logs/setup_events.jsonl, in text mode too. Every other line on stdout/stderr is log text.

Text mode (SETUP.bat / BUILD.bat in a console) is unchanged: no "@@DS " lines, the "=== [n/6]" and "ERROR:" lines
exactly as before.

  emit(ev, **fields)                      any event; common fields v, t, ev
  step(id, state)                         start | done | skip | fail
  progress(id, done, total, unit)         files | bytes | objects | chunks; at most 4 a second per step
  download(id, name, host, done, total)   bytes of one download; at most 4 a second
  msg(text, level)                        info | warn
  fail(code, text, hint=None, **extra)    an "error" event (error codes: CODES), then exit 1 (2 for cancelled)
  cancelled() / check_cancel()            logs/cancel.request (the launcher's Cancel)

DS_GUI=1 (the launcher): nothing may ever wait for an answer; every question is an option or a fail(code).
"""
import errno, json, os, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREFIX = '@@DS '
VERSION = 1

# The error codes the launcher translates (gui_design.md 4.3); text is always the English fallback
CODES = ('disk_space', 'path_chars', 'path_long', 'path_unc', 'not_writable', 'image_unreadable', 'image_missing',
         'not_demons_souls', 'disc_key_missing', 'disc_key_wrong', 'eboot_hash', 'update_missing', 'network', 'tls',
         'download_hash', 'licence_needed', 'rpcs3_needs_runtime', 'compiler', 'app_control', 'quarantined',
         'file_in_use', 'patch_failed', 'lift_failed', 'build_failed', 'system_packages', 'locked', 'game_running',
         'cancelled', 'crashed', 'internal')

# English hints (the launcher has its own translations); only where there is something the player can do
HINTS = {
    'network': 'If a VPN, proxy or firewall is on, pause it and press Try again.',
    'tls': 'An antivirus that scans HTTPS connections, or a company proxy, can cause this. Pause its HTTPS '
           'scanning (or the VPN / proxy) and press Try again.',
    'disk_space': 'Free some disk space (or pick a folder on another drive) and press Try again.',
    'app_control': 'Smart App Control (or another app control policy) does not let unsigned programs run. It is '
                   'set in Windows Security -> App & browser control; the setup never changes it.',
    'quarantined': 'An antivirus probably removed a file the setup had just written. Windows Security -> Protection '
                   'history can restore it; then press Try again.',
    'file_in_use': 'An antivirus scan or an open program holds the file. Wait a moment and press Try again.',
    'locked': 'Another setup or build is running in this folder. Wait for it to finish.',
    'game_running': 'Close the game first, then try again.',
    'licence_needed': 'Tick "I accept the Microsoft licence" to build with the portable compiler.',
    'crashed': 'The setup stopped unexpectedly. Press Try again: finished steps are kept.',
}

BLOCKED_WINERRORS = (4551, 1260)   # application control policy (Smart App Control / WDAC), group policy
DISK_FULL_WINERRORS = (112, 39)    # ERROR_DISK_FULL, ERROR_HANDLE_DISK_FULL
SHARING_WINERRORS = (32, 33)       # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION

_lock = threading.Lock()
_rate = {}
_state = {'step': None, 'error': None, 'cancel_t': 0.0, 'cancel': False, 'root': None}


class Failure(Exception):
    """A failure with a protocol error code. Raised by helpers that cannot know whether they run in a console or
    under the launcher; fail() and stage() turn it into the error event."""

    def __init__(self, code, text, hint=None, **extra):
        super().__init__(text)
        self.code, self.text, self.hint, self.extra = code, text, hint, extra


def root():
    return _state['root'] or os.environ.get('DS_KIT_ROOT') or ROOT


def set_root(r):
    _state['root'] = r


def jsonl():
    return os.environ.get('DS_PROGRESS', '').strip().lower() == 'jsonl'


def gui():
    """True under the launcher: never prompt."""
    return os.environ.get('DS_GUI', '').strip() == '1'


def logs_dir():
    return os.path.join(root(), 'logs')


def events_path():
    return os.path.join(logs_dir(), 'setup_events.jsonl')


def _write_stdout(text):
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except (OSError, ValueError):
        pass
    except UnicodeEncodeError:   # a console code page without the character: the bytes, UTF-8
        try:
            sys.stdout.buffer.write(text.encode('utf-8', 'replace'))
            sys.stdout.flush()
        except (OSError, ValueError, AttributeError):
            pass


def emit(ev, **fields):
    """One event: '@@DS {json}' on stdout (jsonl mode) and a line in logs/setup_events.jsonl (always)."""
    obj = {'v': VERSION, 't': round(time.time(), 3), 'ev': ev}
    obj.update(fields)   # None stays: JSON null (status 'lock': null, 'built': null)
    line = json.dumps(obj, ensure_ascii=False, separators=(',', ':'), default=str)
    with _lock:
        try:
            os.makedirs(logs_dir(), exist_ok=True)
            with open(events_path(), 'a', encoding='utf-8') as f:
                f.write(line + '\n')
        except OSError:
            pass
        if jsonl():
            _write_stdout(PREFIX + line + '\n')
    if ev == 'error':
        _state['error'] = obj
    return obj


def current_step():
    return _state['step']


def step(sid, state, **kw):
    if state == 'start':
        _state['step'] = sid
    emit('step', id=sid, state=state, **kw)


def _due(key, final, every=0.25):
    now = time.monotonic()
    if not final and now - _rate.get(key, -1e9) < every:
        return False
    _rate[key] = now
    return True


def progress(sid, done, total, unit, force=False):
    """done / total of a step (integers). At most 4 events a second per step; the last one (done == total) always."""
    done, total = int(done), int(total) if total is not None else None
    if _due(('p', sid), force or (total is not None and done >= total)):
        emit('progress', id=sid, done=done, total=total, unit=unit)


def download(sid, name, host, done, total, force=False):
    done = int(done)
    total = int(total) if total else None
    if _due(('d', sid, name), force or (total is not None and done >= total)):
        emit('download', id=sid, name=name, host=host, done=done, total=total)


def msg(text, level='info', **kw):
    emit('msg', level=level, text=text, **kw)


def error_sent():
    return _state['error']


def clear_error():
    """Forget an error that was part of a dry run (run.py image's proof), so the op can still end well."""
    _state['error'] = None


def fail(code, text, hint=None, exit_code=None, **extra):
    """The error event, then SystemExit (1; 2 for cancelled). Text mode prints the same "ERROR:" line as always."""
    if code not in CODES:
        extra['detail_code'] = code
        code = 'internal'
    if hint is None:
        hint = HINTS.get(code)
    if not jsonl() and code != 'cancelled':
        _write_stdout('\nERROR: ' + text + '\n')
    elif code == 'cancelled' and not jsonl():
        _write_stdout('\nStopped.\n')
    emit('error', step=_state['step'], code=code, text=text, hint=hint, **extra)
    raise SystemExit(exit_code if exit_code is not None else (2 if code == 'cancelled' else 1))


def fail_from(e):
    """fail() for a Failure, or for any exception through classify()."""
    if isinstance(e, Failure):
        fail(e.code, e.text, e.hint, **e.extra)
    code, extra = classify(e)
    fail(code, str(e) or e.__class__.__name__, **extra)


# --- cancel -------------------------------------------------------------------------------------------------------

def cancel_paths():
    """logs/cancel.request of this kit, and of the folder the launcher started from (install --target continues
    in another folder; the launcher still writes its request where it started)."""
    out = [os.path.join(logs_dir(), 'cancel.request')]
    extra = os.environ.get('DS_CANCEL_FILE')
    if extra and os.path.normcase(os.path.abspath(extra)) != os.path.normcase(os.path.abspath(out[0])):
        out.append(extra)
    return out


def cancelled():
    """True once the launcher asked to stop (checked on disk at most twice a second)."""
    if _state['cancel']:
        return True
    now = time.monotonic()
    if now - _state['cancel_t'] < 0.5:
        return False
    _state['cancel_t'] = now
    if any(os.path.exists(p) for p in cancel_paths()):
        _state['cancel'] = True
    return _state['cancel']


def check_cancel():
    if cancelled():
        fail('cancelled', 'Stopped: finished steps are kept, the next run continues from here.')


def clear_cancel():
    for p in cancel_paths():
        try:
            os.remove(p)
        except OSError:
            pass
    _state['cancel'] = False
    _state['cancel_t'] = 0.0


# --- error mapping ------------------------------------------------------------------------------------------------

def host_of(url):
    try:
        import urllib.parse
        return urllib.parse.urlsplit(url).hostname or None
    except (ValueError, AttributeError):
        return None


def _is_disk_full(e):
    return (getattr(e, 'errno', None) == errno.ENOSPC or getattr(e, 'winerror', None) in DISK_FULL_WINERRORS)


def classify(e, url=None):
    """(code, extra) for an exception: what the launcher should say about it."""
    import ssl, socket, urllib.error, http.client, zipfile
    if isinstance(e, Failure):
        return e.code, dict(e.extra)
    host = host_of(url) if url else None
    extra = {'host': host} if host else {}
    if isinstance(e, OSError) and _is_disk_full(e):
        return 'disk_space', {}
    if getattr(e, 'winerror', None) in BLOCKED_WINERRORS:
        return 'app_control', {}
    reason = getattr(e, 'reason', None)
    if isinstance(e, (ssl.SSLError, ssl.CertificateError)) or isinstance(reason, (ssl.SSLError, ssl.CertificateError)):
        return 'tls', extra
    if isinstance(e, urllib.error.HTTPError):
        return 'network', dict(extra, status=e.code)
    if isinstance(e, (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, socket.gaierror,
                      http.client.HTTPException)):
        return 'network', extra
    if isinstance(e, PermissionError) and getattr(e, 'winerror', None) in SHARING_WINERRORS:
        return 'file_in_use', {'path': getattr(e, 'filename', None)}
    if isinstance(e, zipfile.BadZipFile):
        return 'download_hash', extra
    return 'internal', {}


DISK_FULL_TEXT = ('no space left on device', 'not enough space on the disk', 'lnk1180', 'disk full',
                  'there is not enough space')
TLS_TEXT = ('trust anchors', 'ca-bundle', 'certificate file', 'ssl certificate', 'certificate problem', 'ssl_ctx',
            'cafile', 'unable to get local issuer', 'certificate verify failed', 'schannel')
NETWORK_TEXT = ('could not resolve host', 'failed to connect', 'connection timed out', 'timed out',
                'connection refused', 'connection reset', 'network is unreachable', 'getaddrinfo failed',
                'temporary failure in name resolution', 'unable to access')


def classify_text(text):
    """An error code from a tool's output (ninja, the linker, git), or None."""
    t = (text or '').lower()
    if any(s in t for s in DISK_FULL_TEXT):
        return 'disk_space'
    if any(s in t for s in TLS_TEXT):
        return 'tls'
    if any(s in t for s in NETWORK_TEXT):
        return 'network'
    return None


def crash_hint(rc):
    """A hint for a worker that ended without its done event."""
    rc = (rc or 0) & 0xFFFFFFFF
    if rc in (0xC0000409, 0xC0000005):
        return ('The setup\'s Python stopped with a crash. An antivirus that injects into programs, or faulty '
                'memory, can cause this. Press Try again: finished steps are kept.')
    if rc in (1, 0xC000013A, 0x40010004):
        return 'The setup was stopped from outside (killed). Press Try again: finished steps are kept.'
    return HINTS['crashed']


# --- files: Defender holds new files open, or removes them --------------------------------------------------------

def replace_retry(src, dst, secs=5.0):
    """os.replace, retried for a few seconds on PermissionError (an antivirus scans a new file and holds it open
    meanwhile); then Failure('file_in_use')."""
    end = time.monotonic() + secs
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError as e:
            if time.monotonic() >= end:
                raise Failure('file_in_use', f'{dst} could not be replaced (it is in use: {e})', path=dst) from e
            time.sleep(0.25)


def check_written(path, what=None):
    """A file the step has just written must still be there and readable; an antivirus quarantine removes it or
    denies access. Failure('quarantined') otherwise."""
    try:
        with open(path, 'rb') as f:
            f.read(1)
        return
    except FileNotFoundError:
        why = 'is gone'
    except PermissionError:
        why = 'cannot be read (access denied)'
    except OSError as e:
        why = f'cannot be read ({e})'
    raise Failure('quarantined', f'{what or os.path.basename(path)} {why} right after it was written: {path}',
                  path=path)


# --- context manager for one step ---------------------------------------------------------------------------------

class stage:
    """with stage('lift'): ...  -- 'start', then 'done'; an exception becomes the error event + 'fail'.
    default_code: the error code for an unexpected exception (else 'internal')."""

    def __init__(self, sid, default_code=None):
        self.sid, self.default_code, self.skipped = sid, default_code, False

    def skip(self, why=None):
        self.skipped = True
        self.why = why

    def __enter__(self):
        check_cancel()
        step(self.sid, 'start')
        return self

    def __exit__(self, et, e, tb):
        if et is None:
            step(self.sid, 'skip' if self.skipped else 'done', **({'why': self.why} if self.skipped and self.why else {}))
            return False
        if et is SystemExit:
            if e.code not in (0, None):
                step(self.sid, 'fail')
            return False
        if et is KeyboardInterrupt:
            step(self.sid, 'fail')
            try:
                fail('cancelled', 'Stopped.')
            except SystemExit as x:
                raise x from None
        step(self.sid, 'fail')
        if isinstance(e, Failure):
            code, text, hint, extra = e.code, e.text, e.hint, e.extra
        else:
            code, extra = classify(e)
            if code == 'internal' and self.default_code:
                code = self.default_code
            text, hint = f'{e.__class__.__name__}: {e}', None
            import traceback
            _write_stdout(''.join(traceback.format_exception(et, e, tb)))
        try:
            fail(code, text, hint, **extra)
        except SystemExit as x:
            raise x from None
