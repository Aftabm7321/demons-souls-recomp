"""setup/progress.py: the "@@DS " protocol emitter, the error mapping and the step helper (fake trees only).

Run: python -m unittest discover -s setup/tests   (from the repository root), or from setup/tests.
"""
import errno, io, json, os, socket, ssl, sys, tempfile, time, unittest, urllib.error, zipfile
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import progress  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        progress.set_root(self.tmp.name)
        progress._rate.clear()
        progress._state.update(step=None, error=None, cancel=False, cancel_t=0.0)
        self.env = mock.patch.dict(os.environ, {'DS_PROGRESS': 'jsonl', 'DS_GUI': '1'})
        self.env.start()
        os.environ.pop('DS_CANCEL_FILE', None)

    def tearDown(self):
        self.env.stop()
        progress.set_root(None)
        self.tmp.cleanup()

    def events(self, text):
        out = []
        for line in text.splitlines():
            if line.startswith(progress.PREFIX):
                out.append(json.loads(line[len(progress.PREFIX):]))
        return out

    def logged(self):
        with open(progress.events_path(), encoding='utf-8') as f:
            return [json.loads(l) for l in f]


class Emitter(Base):
    def test_valid_json_lines_with_v_t_ev(self):
        with redirect_stdout(io.StringIO()) as out:
            progress.emit('hello', op='install', kit='1.8.2', pid=7)
            progress.step('game', 'start')
            progress.msg('Windows Defender is scanning — slow', 'warn')
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 3)
        for l in lines:
            self.assertTrue(l.startswith('@@DS {'), l)
        ev = self.events(out.getvalue())
        self.assertEqual([e['ev'] for e in ev], ['hello', 'step', 'msg'])
        for e in ev:
            self.assertEqual(e['v'], 1)
            self.assertIsInstance(e['t'], float)
        self.assertEqual(ev[1], dict(ev[1], id='game', state='start'))
        self.assertIn('—', ev[2]['text'])   # UTF-8, not escaped away
        self.assertEqual(self.logged(), ev)  # the same events, without the prefix, in logs/setup_events.jsonl

    def test_text_mode_prints_no_events_but_logs_them(self):
        os.environ['DS_PROGRESS'] = ''
        with redirect_stdout(io.StringIO()) as out:
            progress.emit('hello', op='build')
        self.assertEqual(out.getvalue(), '')
        self.assertEqual(self.logged()[0]['ev'], 'hello')

    def test_progress_rate_limit(self):
        with redirect_stdout(io.StringIO()) as out:
            for i in range(200):
                progress.progress('build', i, 1000, 'objects')
            progress.progress('build', 1000, 1000, 'objects')   # the last one always
        ev = self.events(out.getvalue())
        self.assertLessEqual(len(ev), 3)
        self.assertEqual(ev[-1]['done'], 1000)
        self.assertIsInstance(ev[-1]['done'], int)

    def test_rate_limit_is_per_step(self):
        with redirect_stdout(io.StringIO()) as out:
            progress.progress('a', 1, 10, 'files')
            progress.progress('b', 1, 10, 'files')
        self.assertEqual(len(self.events(out.getvalue())), 2)

    def test_download_bytes_are_integers(self):
        with redirect_stdout(io.StringIO()) as out:
            progress.download('compiler', 'LLVM 23.1.4', 'github.com', 1.2e9, 293601280.0, force=True)
        e = self.events(out.getvalue())[0]
        self.assertEqual((e['done'], e['total']), (1200000000, 293601280))
        self.assertEqual(e['host'], 'github.com')


class Fail(Base):
    def test_error_event_then_exit_1(self):
        with redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as cm:
            progress.step('game', 'start')
            progress.fail('disk_space', 'not enough space', need=15, free=9)
        self.assertEqual(cm.exception.code, 1)
        e = self.events(out.getvalue())[-1]
        self.assertEqual((e['ev'], e['code'], e['step'], e['need'], e['free']), ('error', 'disk_space', 'game', 15, 9))
        self.assertTrue(e['hint'])

    def test_cancelled_exits_2(self):
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as cm:
            progress.fail('cancelled', 'stopped')
        self.assertEqual(cm.exception.code, 2)

    def test_unknown_code_becomes_internal(self):
        with redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit):
            progress.fail('no_such_code', 'x')
        e = self.events(out.getvalue())[-1]
        self.assertEqual((e['code'], e['detail_code']), ('internal', 'no_such_code'))

    def test_text_mode_error_line_unchanged(self):
        os.environ['DS_PROGRESS'] = ''
        with redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit):
            progress.fail('patch_failed', 'patches/lifted-code.patch did not apply')
        self.assertEqual(out.getvalue(), '\nERROR: patches/lifted-code.patch did not apply\n')

    def test_every_code_has_a_unique_name(self):
        self.assertEqual(len(set(progress.CODES)), len(progress.CODES))
        for c in progress.HINTS:
            self.assertIn(c, progress.CODES)


class ErrorMapping(unittest.TestCase):
    """Each exception the setup meets -> the code the launcher shows (gui_design.md R11)."""

    def code(self, e, url=None):
        return progress.classify(e, url)

    def test_disk_full(self):
        self.assertEqual(self.code(OSError(errno.ENOSPC, 'No space left on device'))[0], 'disk_space')
        e = OSError(28, 'x')
        self.assertEqual(self.code(e)[0], 'disk_space')
        w = OSError(None, 'There is not enough space on the disk')
        w.winerror = 112
        self.assertEqual(self.code(w)[0], 'disk_space')

    def test_app_control(self):
        for n in progress.BLOCKED_WINERRORS:
            e = OSError(None, 'blocked')
            e.winerror = n
            self.assertEqual(self.code(e)[0], 'app_control')

    def test_tls(self):
        url = 'https://github.com/x/y.zip'
        self.assertEqual(self.code(ssl.SSLCertVerificationError('bad'), url), ('tls', {'host': 'github.com'}))
        self.assertEqual(self.code(urllib.error.URLError(ssl.SSLError('x')), url)[0], 'tls')

    def test_network_with_host(self):
        url = 'https://api.nuget.org/v3-flatcontainer/python.nupkg'
        for e in (urllib.error.URLError(socket.gaierror(11001, 'getaddrinfo failed')), socket.timeout('timed out'),
                  ConnectionResetError('reset'), TimeoutError()):
            self.assertEqual(self.code(e, url), ('network', {'host': 'api.nuget.org'}), e)
        e = urllib.error.HTTPError(url, 503, 'busy', {}, None)
        self.assertEqual(self.code(e, url), ('network', {'host': 'api.nuget.org', 'status': 503}))

    def test_file_in_use(self):
        e = PermissionError(13, 'used by another process', 'C:/k/x.exe')
        e.winerror = 32
        self.assertEqual(self.code(e), ('file_in_use', {'path': 'C:/k/x.exe'}))

    def test_bad_zip_is_a_bad_download(self):
        self.assertEqual(self.code(zipfile.BadZipFile('no'))[0], 'download_hash')

    def test_failure_keeps_its_code(self):
        self.assertEqual(self.code(progress.Failure('locked', 'x', pid=5)), ('locked', {'pid': 5}))

    def test_anything_else_is_internal(self):
        self.assertEqual(self.code(ValueError('x'))[0], 'internal')
        self.assertEqual(self.code(PermissionError(13, 'denied'))[0], 'internal')

    def test_tool_output(self):
        self.assertEqual(progress.classify_text('ninja: error: No space left on device'), 'disk_space')
        self.assertEqual(progress.classify_text('LINK : fatal error LNK1180: insufficient disk space'), 'disk_space')
        self.assertEqual(progress.classify_text('fatal: unable to access ...: SSL certificate problem: unable to get'
                                                ' local issuer certificate'), 'tls')
        self.assertEqual(progress.classify_text('fatal: unable to access: Could not resolve host: github.com'),
                         'network')
        self.assertIsNone(progress.classify_text('error: use of undeclared identifier'))

    def test_crash_hints(self):
        self.assertIn('antivirus', progress.crash_hint(0xC0000409))
        self.assertIn('antivirus', progress.crash_hint(-1073741819))   # 0xC0000005 as a signed exit code
        self.assertTrue(progress.crash_hint(77))


class Files(Base):
    def test_replace_retry_then_file_in_use(self):
        src = os.path.join(self.tmp.name, 'a.new')
        open(src, 'w').close()
        with mock.patch.object(progress.os, 'replace', side_effect=PermissionError(13, 'in use')):
            with self.assertRaises(progress.Failure) as cm:
                progress.replace_retry(src, src[:-4], secs=0.3)
        self.assertEqual(cm.exception.code, 'file_in_use')

    def test_replace_retry_waits_for_a_scan(self):
        src = os.path.join(self.tmp.name, 'a.new')
        dst = os.path.join(self.tmp.name, 'a')
        with open(src, 'w') as f:
            f.write('x')
        real, calls = os.replace, []

        def flaky(a, b):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError(13, 'scanning')
            real(a, b)
        with mock.patch.object(progress.os, 'replace', side_effect=flaky):
            progress.replace_retry(src, dst, secs=5)
        self.assertTrue(os.path.isfile(dst))

    def test_quarantined(self):
        p = os.path.join(self.tmp.name, 'xwin.exe')
        with self.assertRaises(progress.Failure) as cm:
            progress.check_written(p)
        self.assertEqual(cm.exception.code, 'quarantined')
        with open(p, 'wb') as f:
            f.write(b'MZ')
        progress.check_written(p)


class Cancel(Base):
    def test_cancel_request(self):
        self.assertFalse(progress.cancelled())
        os.makedirs(progress.logs_dir(), exist_ok=True)
        open(os.path.join(progress.logs_dir(), 'cancel.request'), 'w').close()
        progress._state['cancel_t'] = 0.0
        self.assertTrue(progress.cancelled())
        with redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as cm:
            progress.check_cancel()
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(self.events(out.getvalue())[-1]['code'], 'cancelled')
        progress.clear_cancel()
        self.assertFalse(os.path.exists(os.path.join(progress.logs_dir(), 'cancel.request')))

    def test_cancel_file_of_the_starting_folder(self):
        other = os.path.join(self.tmp.name, 'elsewhere.request')
        os.environ['DS_CANCEL_FILE'] = other
        open(other, 'w').close()
        self.assertTrue(progress.cancelled())


class Stage(Base):
    def run_stage(self, sid, fn, default=None):
        with redirect_stdout(io.StringIO()) as out:
            try:
                with progress.stage(sid, default):
                    fn()
                rc = 0
            except SystemExit as e:
                rc = e.code
        return rc, self.events(out.getvalue())

    def test_start_done(self):
        rc, ev = self.run_stage('toolkit', lambda: None)
        self.assertEqual(rc, 0)
        self.assertEqual([(e['ev'], e.get('state')) for e in ev], [('step', 'start'), ('step', 'done')])

    def test_exception_becomes_error_and_fail(self):
        def boom():
            raise OSError(errno.ENOSPC, 'No space left on device')
        rc, ev = self.run_stage('lift', boom)
        self.assertEqual(rc, 1)
        self.assertEqual([e.get('state') or e['code'] for e in ev], ['start', 'fail', 'disk_space'])

    def test_default_code_for_unexpected_errors(self):
        def boom():
            raise RuntimeError('lifter broke')
        rc, ev = self.run_stage('lift', boom, 'lift_failed')
        self.assertEqual(ev[-1]['code'], 'lift_failed')
        self.assertEqual(ev[-1]['step'], 'lift')

    def test_failure_inside(self):
        def boom():
            raise progress.Failure('network', 'offline', host='github.com')
        rc, ev = self.run_stage('compiler', boom)
        self.assertEqual((ev[-1]['code'], ev[-1]['host']), ('network', 'github.com'))
        self.assertIn('VPN', ev[-1]['hint'])

    def test_fail_inside_is_not_reported_twice(self):
        def boom():
            progress.fail('patch_failed', 'did not apply')
        rc, ev = self.run_stage('patch', boom)
        self.assertEqual(rc, 1)
        self.assertEqual(sum(1 for e in ev if e['ev'] == 'error'), 1)
        self.assertEqual(ev[-1], dict(ev[-1], ev='step', state='fail'))

    def test_skip(self):
        def fn():
            pass
        with redirect_stdout(io.StringIO()) as out:
            with progress.stage('launcher') as s:
                s.skip('offline')
        self.assertEqual(self.events(out.getvalue())[-1]['state'], 'skip')


if __name__ == '__main__':
    unittest.main()
