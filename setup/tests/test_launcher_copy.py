"""project/launcher/copy_to_root.cmake (gui_design.md R1): the game build never overwrites the Tauri launcher.

Run: python -m unittest discover -s setup/tests   (from the repository root), or from setup/tests.
"""
import os, shutil, subprocess, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(REPO, 'project', 'launcher', 'copy_to_root.cmake')
CMAKE = shutil.which('cmake')

CLASSIC = b'MZ' + b'\0' * 64 + b'classic launcher GDI+ Nexus' + b'\0' * 64
TAURI = b'MZ' + b'\0' * 4096 + b'WebView2Loader.dll\0' + b'\0' * 64


@unittest.skipUnless(CMAKE, 'cmake')
class CopyToRoot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, 'build', 'DemonsSoulsLauncher.exe')
        os.makedirs(os.path.dirname(self.src))
        with open(self.src, 'wb') as f:
            f.write(CLASSIC + b'new build')
        self.dst = os.path.join(self.tmp.name, 'kit [x] & y')

        os.makedirs(self.dst)

    def tearDown(self):
        self.tmp.cleanup()

    def copy(self):
        r = subprocess.run([CMAKE, f'-DSRC={self.src}', f'-DDST={self.dst}', '-P', SCRIPT], capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def read(self, n):
        with open(os.path.join(self.dst, n), 'rb') as f:
            return f.read()

    def put(self, n, data):
        with open(os.path.join(self.dst, n), 'wb') as f:
            f.write(data)

    def test_fresh_kit_gets_both(self):
        self.copy()
        self.assertEqual(self.read('DemonsSoulsLauncher-classic.exe'), CLASSIC + b'new build')
        self.assertEqual(self.read('DemonsSoulsLauncher.exe'), CLASSIC + b'new build')

    def test_tauri_launcher_is_never_overwritten(self):
        self.put('DemonsSoulsLauncher.exe', TAURI)
        self.copy()
        self.assertEqual(self.read('DemonsSoulsLauncher.exe'), TAURI)
        self.assertEqual(self.read('DemonsSoulsLauncher-classic.exe'), CLASSIC + b'new build')

    def test_old_classic_is_updated(self):
        self.put('DemonsSoulsLauncher.exe', CLASSIC + b'old build')
        self.copy()
        self.assertEqual(self.read('DemonsSoulsLauncher.exe'), CLASSIC + b'new build')

    def test_same_rule_as_the_backend(self):
        import sys
        sys.path.insert(0, os.path.join(REPO, 'setup'))
        import runstate
        self.put('a.exe', TAURI)
        self.put('b.exe', CLASSIC)
        self.assertTrue(runstate.is_tauri_launcher(os.path.join(self.dst, 'a.exe')))
        self.assertFalse(runstate.is_tauri_launcher(os.path.join(self.dst, 'b.exe')))

    def test_classic_source_has_no_webview2(self):
        with open(os.path.join(REPO, 'project', 'launcher', 'launcher.cpp'), encoding='utf-8', errors='replace') as f:
            self.assertNotIn('webview2', f.read().lower())


if __name__ == '__main__':
    unittest.main()
