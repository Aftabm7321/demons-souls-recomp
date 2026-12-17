"""setup/run.py as the launcher runs it (a subprocess, DS_GUI=1, --progress jsonl) in fake kits: the protocol's
shape, exactly one done, and each refusal / error with its code. Nothing is downloaded, extracted or built.

Run: python -m unittest discover -s setup/tests   (from the repository root), or from setup/tests.
"""
import json, os, shutil, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import fakekit  # noqa: E402
import run as RUN  # noqa: E402


class Kit(unittest.TestCase):
    name = 'kit'

    def setUp(self):
        self.base, self.root = fakekit.make(name=self.name)

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def run_op(self, *a, **kw):
        return fakekit.run(self.root, *a, **kw)

    def assertProtocol(self, events):
        """Every event v1 with t and ev; hello first; exactly one done, last."""
        self.assertTrue(events)
        for e in events:
            self.assertEqual(e['v'], 1)
            self.assertIn('ev', e)
            self.assertIsInstance(e['t'], float)
        self.assertEqual(events[0]['ev'], 'hello')
        self.assertEqual([e['ev'] for e in events].count('done'), 1, [e['ev'] for e in events])
        self.assertEqual(events[-1]['ev'], 'done')

    def error(self, events):
        errs = [e for e in events if e['ev'] == 'error']
        self.assertEqual(len(errs), 1, errs)
        return errs[0]


class Status(Kit):
    def test_status_of_an_empty_kit(self):
        rc, ev, _ = self.run_op('status')
        self.assertEqual(rc, 0)
        self.assertProtocol(ev)
        st = next(e for e in ev if e['ev'] == 'status')
        self.assertEqual(st['kit'], 'v9.9.9-test')
        for k in ('built', 'stale', 'region', 'state', 'lock', 'game_running', 'last'):
            self.assertIn(k, st)
        self.assertIsNone(st['lock'])
        self.assertFalse(st['stale'])
        self.assertEqual(st['state']['game'], 'todo')
        self.assertTrue(ev[-1]['ok'])

    def test_events_are_logged_too(self):
        self.run_op('status')
        with open(os.path.join(self.root, 'logs', 'setup_events.jsonl'), encoding='utf-8') as f:
            logged = [json.loads(l)['ev'] for l in f]
        self.assertEqual(logged, ['hello', 'status', 'done'])

    def test_text_mode_has_no_event_lines(self):
        rc, ev, lines = self.run_op('status', text=True)
        self.assertEqual((rc, ev), (0, []))

    def test_bad_arguments_exit_3(self):
        rc, ev, _ = self.run_op('frobnicate')
        self.assertEqual(rc, 3)
        self.assertEqual(ev[-1], dict(ev[-1], ev='done', ok=False, exit=3))
        rc, ev, _ = self.run_op('update')
        self.assertEqual(rc, 3)


class Check(Kit):
    def check(self, image):
        rc, ev, _ = self.run_op('check', '--image', image)
        self.assertProtocol(ev)
        return rc, next(e for e in ev if e['ev'] == 'status'), ev

    def test_us_folder_dump(self):
        rc, st, ev = self.check(fakekit.dump_folder(self.base, 'BLUS30443'))
        self.assertEqual(rc, 0)
        img = st['image']
        self.assertEqual((img['kind'], img['region'], img['serial'], img['encrypted'], img['key_found'],
                          img['update_104']), ('folder', 'US', 'BLUS-30443', False, 'none', False))
        self.assertIn(st['compiler']['have'], ('none', 'portable', 'vs'))
        self.assertTrue(st['compiler']['needs_licence'])
        self.assertGreater(st['space']['need'], 0)
        self.assertIsInstance(st['space']['free'], int)
        self.assertEqual(st['state']['game'], 'todo')

    def test_asia_disc_has_the_update(self):
        rc, st, _ = self.check(fakekit.dump_folder(self.base, 'BCAS20071'))
        self.assertTrue(st['image']['update_104'])

    def test_not_demons_souls(self):
        rc, st, ev = self.check(fakekit.dump_folder(self.base, 'BLES01234'))
        self.assertEqual(rc, 1)
        e = self.error(ev)
        self.assertEqual((e['code'], e['title_id']), ('not_demons_souls', 'BLES01234'))
        self.assertFalse(st['image']['supported'])

    def test_unreadable(self):
        d = os.path.join(self.base, 'empty_dump')
        os.makedirs(d)
        rc, st, ev = self.check(d)
        self.assertEqual(self.error(ev)['code'], 'image_unreadable')
        junk = os.path.join(self.base, 'junk.iso')
        with open(junk, 'wb') as f:
            f.write(b'\0' * 70000)
        rc, st, ev = self.check(junk)
        self.assertEqual(self.error(ev)['code'], 'image_unreadable')

    def test_missing(self):
        rc, st, ev = self.check(os.path.join(self.base, 'nope.iso'))
        self.assertEqual(self.error(ev)['code'], 'image_missing')


class InstallRefusals(Kit):
    """The launcher's install checks run before anything is downloaded: each problem is one error + done."""

    def install(self, *extra, env=None):
        rc, ev, lines = self.run_op('install', *extra, env=env)
        self.assertProtocol(ev)
        self.assertEqual(rc, 1, lines)
        self.assertFalse(os.path.exists(os.path.join(self.root, '.venv')), 'nothing may be made before the checks')
        self.assertFalse(os.path.exists(os.path.join(self.root, 'logs', 'setup.lock')), 'the lock is released')
        return self.error(ev)

    def test_image_missing(self):
        self.assertEqual(self.install()['code'], 'image_missing')
        self.assertEqual(self.install('--image', os.path.join(self.base, 'gone.iso'))['code'], 'image_missing')

    def test_disk_space(self):
        fakekit.set_need_gb(self.root, 10 ** 6)
        e = self.install('--image', fakekit.dump_folder(self.base, 'BLUS30443'))
        self.assertEqual(e['code'], 'disk_space')
        self.assertGreater(e['need'], e['free'])

    def test_licence_needed(self):
        e = self.install('--image', fakekit.dump_folder(self.base, 'BLUS30443'))
        self.assertEqual(e['code'], 'licence_needed')

    def test_state_file_for_resume(self):
        self.install()
        with open(os.path.join(self.root, 'logs', 'setup_state.json'), encoding='utf-8') as f:
            st = json.load(f)
        self.assertEqual((st['op'], st['ok'], st['code']), ('install', False, 'image_missing'))


class PathChars(Kit):
    name = 'kit & co'

    def test_path_chars(self):
        rc, ev, _ = self.run_op('install', '--image', fakekit.dump_folder(self.base, 'BLUS30443'))
        self.assertEqual(rc, 1)
        e = [x for x in ev if x['ev'] == 'error'][0]
        self.assertEqual(e['code'], 'path_chars')


class LockAndGame(Kit):
    def test_locked_by_a_live_process(self):
        sleeper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
        try:
            os.makedirs(os.path.join(self.root, 'logs'))
            with open(os.path.join(self.root, 'logs', 'setup.lock'), 'w') as f:
                json.dump({'op': 'build', 'pid': sleeper.pid, 'start': time.time()}, f)
            rc, ev, _ = self.run_op('cleanup')
            self.assertEqual(rc, 1)
            self.assertProtocol(ev)
            e = self.error(ev)
            self.assertEqual((e['code'], e['pid'], e['op']), ('locked', sleeper.pid, 'build'))
            rc, ev, _ = self.run_op('status')
            st = next(x for x in ev if x['ev'] == 'status')
            self.assertEqual(st['lock'], {'op': 'build', 'pid': sleeper.pid})
        finally:
            sleeper.kill()
            sleeper.wait()
        rc, ev, _ = self.run_op('cleanup')   # its owner is gone: a stale lock
        self.assertEqual(rc, 0)

    def test_game_running(self):
        for args in (('build',), ('update', '--install'), ('cleanup', '--deep')):
            rc, ev, _ = self.run_op(*args, env={'DS_TEST_GAME_RUNNING': '1'})
            self.assertEqual(rc, 1, args)
            self.assertEqual(self.error(ev)['code'], 'game_running', args)
        rc, ev, _ = self.run_op('cleanup', env={'DS_TEST_GAME_RUNNING': '1'})   # a normal cleanup is fine
        self.assertEqual(rc, 0)


class Worker(Kit):
    def test_cleanup_runs_in_a_worker_and_logs_its_text(self):
        os.makedirs(os.path.join(self.root, 'deps', 'xwin-cache'))
        with open(os.path.join(self.root, 'deps', 'xwin-cache', 'pkg'), 'wb') as f:
            f.write(b'x' * 1000)
        rc, ev, lines = self.run_op('cleanup')
        self.assertEqual(rc, 0, lines)
        self.assertProtocol(ev)
        c = next(e for e in ev if e['ev'] == 'cleanup')
        self.assertEqual(c['freed'], 1000)
        self.assertEqual(c['items'][0], {'path': 'deps/xwin-cache', 'bytes': 1000, 'action': 'deleted',
                                         'why': 'a download'})
        pids = {e['pid'] for e in ev if e['ev'] == 'hello'}
        self.assertEqual(len(pids), 1)   # one hello, from the supervisor
        with open(os.path.join(self.root, 'logs', 'setup_cleanup.log'), encoding='utf-8') as f:
            self.assertIn('cleanup: freed', f.read())
        self.assertFalse(os.path.exists(os.path.join(self.root, 'deps', 'xwin-cache')))

    def test_logs_keep_the_last_3(self):
        for _ in range(5):
            self.run_op('cleanup')
        logs = sorted(n for n in os.listdir(os.path.join(self.root, 'logs')) if n.startswith('setup_cleanup'))
        self.assertEqual(logs, ['setup_cleanup.1.log', 'setup_cleanup.2.log', 'setup_cleanup.log'])

    def test_worker_crash_gets_crashed_and_done(self):
        rc, ev, lines = self.run_op('cleanup', env={'DS_TEST_WORKER_EXIT': '0xC0000409'})
        self.assertProtocol(ev)
        e = self.error(ev)
        self.assertEqual(e['code'], 'crashed')
        if os.name == 'nt':   # elsewhere the exit code is its low byte, not the NTSTATUS the crash hint knows
            self.assertIn('antivirus', e['hint'])
        else:
            self.assertTrue(e['hint'])
        self.assertFalse(ev[-1]['ok'])
        self.assertIn('worker dies', lines)

    def test_leftover_cancel_request_is_removed(self):
        os.makedirs(os.path.join(self.root, 'logs'))
        open(os.path.join(self.root, 'logs', 'cancel.request'), 'w').close()
        rc, ev, _ = self.run_op('cleanup')
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(os.path.join(self.root, 'logs', 'cancel.request')))


class DryRuns(Kit):
    """--dry-run walks each op's plan with fake steps: the launcher's fixtures come from this output."""

    def test_install(self):
        rc, ev, _ = self.run_op('install', '--dry-run')
        self.assertEqual(rc, 0)
        self.assertProtocol(ev)
        plan = next(e for e in ev if e['ev'] == 'plan')
        ids = [s['id'] for s in plan['steps']]
        self.assertEqual(ids, ['venv', 'game', 'decrypt', 'toolkit', 'lift', 'patch', 'compiler', 'build',
                               'launcher', 'cleanup'])
        for s in plan['steps']:
            self.assertEqual(set(s), {'id', 'title', 'weight', 'state'})
        started = [e['id'] for e in ev if e['ev'] == 'step' and e['state'] == 'start']
        self.assertEqual(started, ids)
        self.assertTrue(any(e['ev'] == 'buildplan' for e in ev))
        self.assertTrue(any(e['ev'] == 'cleanup' for e in ev))

    def test_update_install_ends_with_rebuild(self):
        rc, ev, _ = self.run_op('update', '--install', '--dry-run')
        self.assertEqual(rc, 0)
        self.assertProtocol(ev)
        self.assertIn('rebuild', ev[-1])
        self.assertEqual([s['id'] for s in next(e for e in ev if e['ev'] == 'plan')['steps']],
                         ['download', 'apply', 'patches', 'launcher'])
        self.assertFalse(any(e['ev'] == 'step' and e['id'] == 'build' for e in ev), 'an update never builds')

    def test_build_plan_only(self):
        rc, ev, _ = self.run_op('build', '--plan-only', '--dry-run')
        self.assertEqual(rc, 0)
        self.assertEqual([s['id'] for s in next(e for e in ev if e['ev'] == 'plan')['steps']],
                         ['venv', 'patches', 'compiler', 'plan'])


class ArgsCompat(unittest.TestCase):
    """SETUP.bat / BUILD.bat pass their own arguments to run.py install / build unchanged."""

    def test_setup_bat_arguments(self):
        a = RUN.parser().parse_args(['install', 'D:\\Demon s.iso', '--key', 'k.dkey', '--rpcs3', 'r.exe',
                                     '--jobs', '4', '--no-update'])
        self.assertEqual((a.rest, a.key, a.rpcs3, a.jobs, a.no_update), (['D:\\Demon s.iso'], 'k.dkey', 'r.exe', 4, True))
        a = RUN.parser().parse_args(['install', '--update', 'U.pkg'])
        self.assertEqual(a.update, 'U.pkg')

    def test_build_bat_arguments(self):
        a = RUN.parser().parse_args(['build', '--jobs', '2', 'DemonsSoulsRecomp'])
        self.assertEqual((a.jobs, a.rest), (2, ['DemonsSoulsRecomp']))

    def test_bat_files_call_run_py(self):
        for bat, op in (('SETUP.bat', 'install'), ('BUILD.bat', 'build')):
            with open(os.path.join(fakekit.REPO, bat), encoding='utf-8') as f:
                self.assertIn(f'setup\\run.py {op} %*', f.read(), bat)


class Splitter(unittest.TestCase):
    def test_lines_on_lf_cr_and_crlf(self):
        sp = RUN.Splitter()
        out = sp.feed(b'a\nb\r\nc\rcompiling 1/3\rcompiling 2/')
        out += sp.feed(b'3\r\n@@DS {"ev":"done"}\n')
        out += sp.flush()
        self.assertEqual(out, [b'a', b'b', b'c', b'compiling 1/3', b'compiling 2/3', b'@@DS {"ev":"done"}'])

    def test_crlf_split_across_reads(self):
        sp = RUN.Splitter()
        self.assertEqual(sp.feed(b'x\r') + sp.feed(b'\ny\n'), [b'x', b'y'])


if __name__ == '__main__':
    unittest.main()
