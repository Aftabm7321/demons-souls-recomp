"""The AppImage kit ships mods/, translations/, models/ and textures/ (docs/NOTES.md fix 307).

Offline: reads the git ls-files pathspec out of linux/appimage/build-appimage.sh, expands it with git in this
checkout and checks the files linux/play.sh (mods/), the translation installer and the texture/model tools expect.
Run: python3 tools/tests/test_appimage_kit.py
"""
import os, re, subprocess, sys, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))


def kit_paths():
    s = open(os.path.join(ROOT, 'linux', 'appimage', 'build-appimage.sh')).read()
    m = re.search(r'git ls-files -z [^\n]*\\\n\s*([^)\n]+)\)', s)
    assert m, 'kit file list not found in build-appimage.sh'
    return m.group(1).split()


class KitList(unittest.TestCase):
    def test_kit_files(self):
        paths = kit_paths()
        out = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '--'] + paths,
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout.split('\n')
        for want in ('mods/README.txt', 'models/README.txt', 'textures/README.txt',
                     'translations/translations.py', 'translations/arabic/apply_ar.py',
                     'linux/play.sh', 'setup/setup.py', 'tools/make_mods.py'):
            self.assertIn(want, out)

    def test_workflow_triggers(self):
        w = open(os.path.join(ROOT, '.github', 'workflows', 'linux-appimage.yml')).read()
        for d in ('mods/**', 'translations/**', 'models/**', 'textures/**'):
            self.assertIn(d, w)


if __name__ == '__main__':
    unittest.main()
