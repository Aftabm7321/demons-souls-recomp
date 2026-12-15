"""Downloads for the setup and updates: through <dest>.part, resumed with an HTTP Range request after a cut,
3 tries, checked against a sha256, renamed to <dest> only when complete. Reports "download" events
(setup/progress.py) and stops on the launcher's Cancel.

  fetch(url, dest, sha256=None, name=None, sid=None, size=None)  -> dest
  fetch_bytes(url, ...)                                          -> bytes (small files: API answers, .sha256)

Errors are progress.Failure: network (with the host), tls, download_hash, disk_space, cancelled.
"""
import hashlib, os, time, urllib.error, urllib.request

import progress

UA = 'DemonsSoulsRecomp-setup'
CHUNK = 1 << 18


def _req(url, start=0):
    h = {'User-Agent': UA}
    if start:
        h['Range'] = f'bytes={start}-'
    return urllib.request.Request(url, headers=h)


def _fail_for(e, url, name):
    if isinstance(e, progress.Failure):
        return e
    code, extra = progress.classify(e, url)
    host = progress.host_of(url)
    if code == 'internal':
        code = 'network'
    extra.setdefault('host', host)
    what = name or os.path.basename(url)
    if code == 'tls':
        text = f'the secure connection to {host} could not be checked while downloading {what} ({e})'
    elif code == 'disk_space':
        text = f'the disk is full: {what} could not be saved'
    else:
        text = f'could not download {what} from {host} ({e})'
    return progress.Failure(code, text, **extra)


def _sha_file(path, h=None):
    h = h or hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h


def fetch(url, dest, sha256=None, name=None, sid=None, size=None, tries=3, timeout=60):
    """Download url to dest (absolute path). A dest that already has the wanted sha256 is not downloaded again."""
    sid = sid or progress.current_step() or 'download'
    name = name or os.path.basename(dest)
    host = progress.host_of(url)
    want = (sha256 or '').lower() or None
    if want and os.path.isfile(dest) and _sha_file(dest).hexdigest() == want:
        return dest
    os.makedirs(os.path.dirname(dest) or '.', exist_ok=True)
    part = dest + '.part'
    last = None
    for attempt in range(tries):
        if attempt:
            progress.check_cancel()
            time.sleep(min(10, 2 * attempt))
        have = os.path.getsize(part) if os.path.isfile(part) else 0
        try:
            r = urllib.request.urlopen(_req(url, have), timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:   # the .part is already complete (or junk): start over
                os.remove(part)
                last = e
                continue
            if 400 <= e.code < 500 and e.code not in (408, 429):
                raise _fail_for(e, url, name) from e
            last = e
            continue
        except Exception as e:   # noqa: BLE001 -- classified below
            last = e
            if isinstance(e, OSError) and progress.classify(e)[0] == 'disk_space':
                raise _fail_for(e, url, name) from e
            continue
        try:
            with r:
                resumed = have and getattr(r, 'status', 200) == 206
                total = r.headers.get('Content-Length')
                total = int(total) + (have if resumed else 0) if total and total.isdigit() else size
                mode = 'ab' if resumed else 'wb'
                done = have if resumed else 0
                with open(part, mode) as f:
                    progress.download(sid, name, host, done, total, force=True)
                    while True:
                        if progress.cancelled():
                            f.flush()
                            progress.fail('cancelled', 'Stopped: the download goes on from here next time.')
                        b = r.read(CHUNK)
                        if not b:
                            break
                        f.write(b)
                        done += len(b)
                        progress.download(sid, name, host, done, total)
                progress.download(sid, name, host, done, total or done, force=True)
            if total and done < total:
                last = ConnectionError(f'the connection ended after {done} of {total} bytes')
                continue
        except SystemExit:
            raise
        except Exception as e:   # noqa: BLE001
            last = e
            if isinstance(e, OSError) and progress.classify(e)[0] == 'disk_space':
                raise _fail_for(e, url, name) from e
            continue
        if want:
            got = _sha_file(part).hexdigest()
            if got != want:
                os.remove(part)
                raise progress.Failure('download_hash', f'{name} from {host} does not match its checksum '
                                       f'(got {got}); it was deleted', host=host)
        progress.replace_retry(part, dest)
        return dest
    raise _fail_for(last or ConnectionError('no answer'), url, name)


def fetch_bytes(url, sha256=None, name=None, timeout=60, headers=None, tries=3):
    """A small download into memory (an API answer, a .sha256 file), 3 tries; Failure as fetch()."""
    last = None
    for attempt in range(tries):
        if attempt:
            progress.check_cancel()
            time.sleep(min(10, 2 * attempt))
        try:
            req = urllib.request.Request(url, headers=dict({'User-Agent': UA}, **(headers or {})))
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500 and e.code not in (408, 429):
                raise _fail_for(e, url, name) from e
            last = e
            continue
        except Exception as e:   # noqa: BLE001
            last = e
            continue
        if sha256 and hashlib.sha256(data).hexdigest() != sha256.lower():
            raise progress.Failure('download_hash', f'{name or url} does not match its checksum',
                                   host=progress.host_of(url))
        return data
    raise _fail_for(last or ConnectionError('no answer'), url, name)
