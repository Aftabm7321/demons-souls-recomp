"""run.py android (setup/android_op.py + android/gui.sh) in a fake kit with a stub android/setup.sh that uses the real
gui.sh helpers: the plan, the events the script sends pass through, exactly one done, the refusals, Cancel.
Needs a bash (Git for Windows' on Windows); skipped without one. Nothing is downloaded or built.

Run: python -m unittest discover -s setup/tests   (from the repository root)
"""
import json, os, re, shutil, sys, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import android_op  # noqa: E402
import fakekit  # noqa: E402

REPO = os.path.dirname(os.path.dirname(HERE))
BASH = android_op.find_bash(REPO)

STUB = r'''#!/bin/bash
set -eo pipefail
here=$(cd "$(dirname "$0")" && pwd)
. "$here/gui.sh"
YES=; for a in "$@"; do [ "$a" = --yes ] && YES=1; done
echo "stub: yes=$YES serial=${ANDROID_SERIAL:-} gui=${DS_GUI:-} progress=${DS_PROGRESS:-}"
ds_step tools start
if [ -z "$YES" ]; then
  ds_gui && { ds_step tools fail; ds_error licence_needed "not agreed"; exit 1; }
fi
ds_progress tools 50 100 %
ds_step tools done
case "${STUB_MODE:-ok}" in
  nodevice) ds_step install start; ds_step install fail; ds_error android_no_device 'No "device" C:\here'; exit 1 ;;
  silent)   echo "dying quietly"; exit 7 ;;
  slow)     ds_step build start; for i in $(seq 1 60); do sleep 1; done ;;
esac
ds_step build skip "stub"
'''


def make_kit(test):
    base, root = fakekit.make(name='kit')
    test.addCleanup(shutil.rmtree, base, True)
    os.makedirs(os.path.join(root, 'android'))
    shutil.copy(os.path.join(REPO, 'android', 'gui.sh'), os.path.join(root, 'android', 'gui.sh'))
    with open(os.path.join(root, 'android', 'setup.sh'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(STUB)
    return root


@unittest.skipUnless(BASH, 'no bash')
class Android(unittest.TestCase):
    def setUp(self):
        self.root = make_kit(self)

    def run_op(self, *a, **kw):
        return fakekit.run(self.root, 'android', *a, **kw)

    def test_events_pass_through_and_there_is_one_done(self):
        rc, ev, _ = self.run_op('--accept-android-licence', '--serial', 'ABC123')
        self.assertEqual(rc, 0)
        kinds = [e['ev'] for e in ev]
        self.assertEqual(kinds[0], 'hello')
        self.assertEqual(ev[0]['op'], 'android')
        self.assertEqual(kinds.count('done'), 1)
        self.assertEqual(kinds[-1], 'done')
        self.assertTrue(ev[-1]['ok'])
        plan = next(e for e in ev if e['ev'] == 'plan')
        self.assertEqual([s['id'] for s in plan['steps']], [s[0] for s in android_op.STEPS])
        self.assertIn(('step', 'tools'), [(e['ev'], e.get('id')) for e in ev])
        self.assertIn({'unit': '%', 'done': 50, 'total': 100}, [{k: e[k] for k in ('unit', 'done', 'total')} for e in ev if e['ev'] == 'progress'])

    def test_the_licence_flag_and_the_serial_reach_the_script(self):
        _, _, lines = self.run_op('--accept-android-licence', '--serial', 'ABC123')
        self.assertTrue(any('stub: yes=1 serial=ABC123 gui=1 progress=jsonl' in l for l in lines), lines)

    def test_without_the_licence_flag_the_script_cannot_ask(self):
        rc, ev, _ = self.run_op()
        self.assertEqual(rc, 1)
        errs = [e for e in ev if e['ev'] == 'error']
        self.assertEqual([e['code'] for e in errs], ['licence_needed'])
        self.assertEqual(errs[0]['step'], 'tools')
        self.assertEqual([e['ev'] for e in ev].count('done'), 1)
        self.assertFalse(ev[-1]['ok'])

    def test_a_script_error_with_quotes_and_backslashes_is_valid_json(self):
        rc, ev, _ = self.run_op('--accept-android-licence', env={'STUB_MODE': 'nodevice'})
        self.assertEqual(rc, 1)
        err = next(e for e in ev if e['ev'] == 'error')
        self.assertEqual(err['code'], 'android_no_device')
        self.assertEqual(err['text'], 'No "device" C:\\here')

    def test_a_script_that_dies_without_an_error_gets_one(self):
        rc, ev, _ = self.run_op('--accept-android-licence', env={'STUB_MODE': 'silent'})
        self.assertEqual(rc, 1)
        errs = [e for e in ev if e['ev'] == 'error']
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]['code'], 'internal')
        self.assertFalse(ev[-1]['ok'])

    def test_cancel_stops_it_within_a_few_seconds(self):
        import subprocess
        e = dict(os.environ, DS_GUI='1', STUB_MODE='slow')
        cmd = [sys.executable, '-I', '-X', 'utf8', '-u', os.path.join(self.root, 'setup', 'run.py'), 'android',
               '--accept-android-licence', '--progress', 'jsonl']
        p = subprocess.Popen(cmd, cwd=self.root, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        try:
            time.sleep(4)
            os.makedirs(os.path.join(self.root, 'logs'), exist_ok=True)
            open(os.path.join(self.root, 'logs', 'cancel.request'), 'w').close()
            t = time.time()
            out, _ = p.communicate(timeout=30)
        finally:
            if p.poll() is None:
                p.kill()
        self.assertEqual(p.returncode, 2, out.decode('utf-8', 'replace')[-500:])
        self.assertLess(time.time() - t, 12)
        evs = [json.loads(l[5:]) for l in out.decode('utf-8', 'replace').splitlines() if l.startswith('@@DS ')]
        self.assertEqual([e['ev'] for e in evs].count('done'), 1)
        self.assertEqual(next(e for e in evs if e['ev'] == 'error')['code'], 'cancelled')

    def test_another_run_in_the_folder_is_refused(self):
        import runstate
        runstate.acquire(self.root, 'build', pid=os.getppid())
        try:
            rc, ev, _ = self.run_op('--accept-android-licence')
        finally:
            runstate.release(self.root)
        self.assertEqual(rc, 1)
        self.assertEqual(next(e for e in ev if e['ev'] == 'error')['code'], 'locked')


    def test_every_script_that_names_the_app_honours_the_app_suffix(self):
        # push_game.sh once ignored DES_APP_SUFFIX and would have emptied the usual app's game folder
        for name in ('setup.sh', 'push_game.sh', 'push_bossrush.sh'):
            with open(os.path.join(REPO, 'android', name), encoding='utf-8') as f:
                sh = f.read()
            self.assertIn('PKG=io.github.timboat.desrecomp${DES_APP_SUFFIX:-}', sh, name)
            code = [l for l in sh.splitlines() if not l.lstrip().startswith('#')]
            self.assertEqual(sum('io.github.timboat.desrecomp' in l for l in code), 1, name)   # only the PKG line names it

    def test_native_windows_programs_get_windows_paths(self):
        with open(os.path.join(REPO, 'android', 'setup.sh'), encoding='utf-8') as f:
            sh = f.read()
        for m in re.finditer(r'curl\S* .*?-o (\S+)', sh.replace('"${CURL[@]}"', 'curl')):
            self.assertIn('winp', m.group(1), m.group(0))
        self.assertIn('JAVA_HOME=$(winp', sh)          # sdkmanager.bat is not an MSYS program
        self.assertNotIn('export MSYS_NO_PATHCONV', sh)  # the build scripts rely on MSYS turning /c/... into C:/...

    @unittest.skipUnless(BASH, 'no bash')
    def test_sdkmanager_percentage_is_one_for_the_whole_run(self):
        import subprocess
        gui = os.path.join(REPO, 'android', 'gui.sh').replace('\\', '/')
        feed = r"printf '[==] 3%% Fetch\r[==] 50%% Downloading\r[==] 20%% Unzipping\r[==] 100%% Unzipping\n'"
        sh = f'export DS_PROGRESS=jsonl; . "{gui}"; {feed} | ds_sdkmanager_progress tools 5 15 75 90'
        out = subprocess.run([BASH, '-c', sh], capture_output=True, timeout=30).stdout.decode('utf-8', 'replace')
        done = [json.loads(l[5:])['done'] for l in out.splitlines() if l.startswith('@@DS ')]
        self.assertEqual(done, [17, 52, 90])   # up with the percentage, never back, ending at the step's total


class Steps(unittest.TestCase):
    def test_the_plan_lists_the_steps_setup_sh_sends(self):
        with open(os.path.join(REPO, 'android', 'setup.sh'), encoding='utf-8') as f:
            sh = f.read()
        ids = set(re.findall(r'ds_step (\w+) (?:start|done|skip)', sh))
        self.assertEqual(ids, {s[0] for s in android_op.STEPS} - {'bash'})
        order = [m for m in re.findall(r'ds_step (\w+) start', sh)]
        self.assertEqual(order, [s[0] for s in android_op.STEPS if s[0] != 'bash'])

    def test_find_bash_prefers_an_installed_git_and_never_wsl(self):
        if os.name != 'nt':
            self.skipTest('Windows paths')
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        root = os.path.join(d, 'kit')
        env = {'ProgramFiles': os.path.join(d, 'pf'), 'PATH': os.path.join(d, 'windows', 'system32')}
        self.assertIsNone(android_op.find_bash(root, env))
        sys32 = os.path.join(d, 'windows', 'system32')
        os.makedirs(sys32)
        open(os.path.join(sys32, 'bash.exe'), 'w').close()   # WSL's launcher
        self.assertIsNone(android_op.find_bash(root, env))
        port = os.path.join(root, 'deps', 'portablegit', 'bin')
        os.makedirs(port)
        open(os.path.join(port, 'bash.exe'), 'w').close()
        self.assertEqual(android_op.find_bash(root, env), os.path.join(port, 'bash.exe'))
        inst = os.path.join(d, 'pf', 'Git', 'bin')
        os.makedirs(inst)
        open(os.path.join(inst, 'bash.exe'), 'w').close()
        self.assertEqual(android_op.find_bash(root, env), os.path.join(inst, 'bash.exe'))


if __name__ == '__main__':
    unittest.main()
