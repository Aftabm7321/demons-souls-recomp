"""tests/fake_backend.py does what the launcher's screens rely on: replays, cancel -> exit 2 within 2 s, the lock,
a crash without done. Run: python -m unittest discover -s mac/launcher/tests -p 'test_*.py'"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fake_backend.py')


def events(out):
    return [json.loads(l[5:]) for l in out.splitlines() if l.startswith('@@DS ')]


class FakeBackend(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='ds-fake-')

    def run_fake(self, *args, **kw):
        return subprocess.run([sys.executable, FAKE, *args], cwd=self.dir, capture_output=True, text=True,
                              timeout=60, **kw)

    def test_replays_an_install_and_holds_the_lock_while_it_runs(self):
        p = subprocess.Popen([sys.executable, FAKE, '--delay', '20', 'install', '--progress', 'jsonl'], cwd=self.dir,
                             stdout=subprocess.PIPE, text=True)
        time.sleep(0.5)
        lock = os.path.join(self.dir, 'logs', 'setup.lock')
        self.assertTrue(os.path.exists(lock))
        self.assertEqual(json.load(open(lock))['pid'], p.pid)
        out, _ = p.communicate(timeout=60)
        self.assertEqual(p.returncode, 0)
        evs = events(out)
        self.assertEqual(evs[-1]['ev'], 'done')
        self.assertEqual([e['ev'] for e in evs].count('done'), 1)
        self.assertFalse(os.path.exists(lock))

    def test_cancel_ends_with_exit_2_within_2_seconds(self):
        p = subprocess.Popen([sys.executable, FAKE, '--delay', '200', 'install'], cwd=self.dir, stdout=subprocess.PIPE,
                             text=True)
        time.sleep(0.6)
        t = time.time()
        os.makedirs(os.path.join(self.dir, 'logs'), exist_ok=True)
        open(os.path.join(self.dir, 'logs', 'cancel.request'), 'w').close()
        out, _ = p.communicate(timeout=10)
        self.assertLess(time.time() - t, 2)
        self.assertEqual(p.returncode, 2)
        evs = events(out)
        self.assertEqual(evs[-2]['code'], 'cancelled')
        self.assertEqual(evs[-1], {**evs[-1], 'ev': 'done', 'ok': False, 'exit': 2})

    def test_a_crash_has_no_done(self):
        r = self.run_fake('--delay', '0', '--crash-at', '5', 'install')
        self.assertNotEqual(r.returncode, 0)
        if os.name == 'nt':
            self.assertEqual(r.returncode & 0xFFFFFFFF, 0xC0000409)
        self.assertNotIn('done', [e['ev'] for e in events(r.stdout)])

    def test_quick_ops(self):
        r = self.run_fake('check', '--image', 'D:/x/Demons Souls (Asia).zip', '--progress', 'jsonl')
        st = [e for e in events(r.stdout) if e['ev'] == 'status'][0]
        self.assertEqual(st['image']['region'], 'ASIA')
        self.assertTrue(st['image']['update_104'])
        r = self.run_fake('check', '--image', 'D:/notds.iso')
        self.assertEqual(r.returncode, 1)
        self.assertEqual(events(r.stdout)[1]['code'], 'not_demons_souls')
        r = self.run_fake('update', '--check')
        self.assertEqual([e for e in events(r.stdout) if e['ev'] == 'update'][0]['latest'], 'v1.9.1')
        r = self.run_fake('--delay', '0', 'build', '--plan-only')
        self.assertEqual([e for e in events(r.stdout) if e['ev'] == 'buildplan'][0]['compiles'], 3)

    def test_another_fixture_by_env(self):
        r = self.run_fake('--delay', '0', 'install', env={**os.environ, 'DS_FAKE_INSTALL': 'network_error'})
        self.assertEqual(r.returncode, 1)
        self.assertEqual([e for e in events(r.stdout) if e['ev'] == 'error'][0]['host'], 'github.com')


    def test_plan_fail_once_fails_the_first_plan_only(self):
        env = dict(os.environ, DS_FAKE_PLAN_FAIL_ONCE='1')
        first = self.run_fake('--delay', '1', 'build', '--plan-only', env=env)
        self.assertEqual(first.returncode, 1)
        self.assertEqual(events(first.stdout)[-1], {**events(first.stdout)[-1], 'ev': 'done', 'ok': False})
        again = self.run_fake('--delay', '1', 'build', '--plan-only', env=env)
        self.assertEqual(again.returncode, 0)
        self.assertIn('buildplan', [e['ev'] for e in events(again.stdout)])

if __name__ == '__main__':
    unittest.main()
