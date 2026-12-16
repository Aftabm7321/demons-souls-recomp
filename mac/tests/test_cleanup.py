"""setup/cleanup.py: after the setup and each update, what is deleted and what is kept (docs/NOTES.md fix 242).
Everything runs on a fake install folder in a temporary directory, with a fake key file: never a real install.

Run: python -m unittest mac.tests.test_cleanup   (from the repository root), or from mac/tests.
"""
import json, os, stat, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, 'setup'))
import cleanup  # noqa: E402

# a finished Windows install: the compiler, the update state, and the setup's leftovers
KEEP = [
    'deps/llvm/clang+llvm-23.1.4-x86_64-pc-windows-msvc/bin/clang-cl.exe',
    'deps/xwin/.ds_done', 'deps/xwin/VC/Tools/MSVC/14.44/include/vcruntime.h',
    'deps/.portable_compiler',
    'deps/python/tools/python.exe', 'deps/mingit/cmd/git.exe', 'deps/portablegit/bin/bash.exe',
    'deps/ps3recomp/.git/HEAD', 'deps/ps3recomp/.ds_patched', 'deps/ps3recomp/.ds_patched.patch',
    'deps/ps3recomp/runtime/a.c',
    '.venv/Scripts/python.exe', '.venv/Scripts/cmake.exe',
    'game/.extracted', 'game/.update', 'game/PS3_GAME/USRDIR/EBOOT.BIN', 'game/PS3_GAME/USRDIR/EBOOT.elf',
    'port/.lifted', 'port/.lifted.patch', 'port/recompiled/ppu_recomp_000.cpp', 'port/spu/spu_workloads.c',
    'port/out/EBOOT.functions.json', 'port/spu_miss/spujob_1_2.bin',
    'port/build_opt/build.ninja', 'port/build_opt/.ninja_log', 'port/build_opt/CMakeFiles/x.dir/a.cpp.obj',
    'port/build_opt/DemonsSoulsRecomp.exe', 'port/build_opt/built/lifted-code.patch',
    'port/build_android/libmain.so', 'port/logs/ppu_lifter.log',
    'setup/local_config.json', 'VERSION', 'hdd0/home/save.bin', 'launcher.ini', 'mods/readme.txt',
    'DemonsSoulsLauncher.exe', 'PLAY.bat', 'tools/x.py',
    'updates/notes.txt',
    'updates/UP0001-BLUS30443_00-SOMETHINGELSE0000-A0100-V0100-PE.pkg',   # not the installed update's
    'launcher.ini.old',                  # update.py never writes launcher.ini: the player's own backup
    'Mods/x.txt.old', 'Mods/x.txt',      # a skipped folder in another letter case (Windows)
    'textures/replace/a.old',            # inside a skipped folder: never looked at
    'tools/y.py.old.txt',
]
DELETE = [
    'deps/rpcs3/rpcs3.exe', 'deps/rpcs3/log/RPCS3.log', 'deps/7zr.exe',
    'deps/xwin-bin/xwin.exe', 'deps/xwin-bin/vcruntime140.dll',
    'deps/xwin-cache/dl/pkg.vsix', 'deps/update.zip', 'deps/vc_redist.x64.exe', 'deps/pip-cache/http/x',
    'deps/llvm.part/bin/clang-cl.exe', 'deps/llvm.tar.zst.part', 'deps/mingit.download',
    'deps/portablegit.download.exe', 'deps/python.part/tools/python.exe', 'deps/rpcs3-v0.0.40_win64_msvc.7z',
    'updates/UP0700-BCAS20071_00-DEMONSSOULS00104-A0104-V0100-PE.pkg',
    'port/.stage/recompiled/ppu_recomp_000.cpp', 'port/game/EBOOT.ELF', 'port/.lifted.old.patch',
    'DemonsSoulsLauncher.exe.old', 'tools/x.py.old',
]
ANDROID_KEEP = [
    'deps/android/sdk/ndk/28.2.13676358/build/cmake/android.toolchain.cmake',
    'deps/android/sdk/build-tools/35.0.0/zipalign.exe', 'deps/android/sdk/build-tools/34.0.0/aapt2.exe',
    'deps/android/sdk/platforms/android-35/android.jar', 'deps/android/sdk/platform-tools/adb.exe',
    'deps/android/jdk-17/jdk-17.0.21.1+2/bin/java.exe',
    'deps/android/prefix-arm64/lib/libSDL2.so', 'deps/android/prefix-arm64/lib/libglslang.a',
    'deps/android/gradle/wrapper/dists/gradle-8.9-bin/abc/gradle-8.9/bin/gradle',
    'deps/android/gradle/wrapper/dists/gradle-8.9-bin/abc/gradle-8.9-bin.zip.ok',
    'deps/android/gradle/caches/modules-2/x.jar',
    'android/app/build/outputs/apk/debug/app-debug.apk', 'android/app/src/main/AndroidManifest.xml',
]
ANDROID_DELETE = [
    'deps/android/sdk/cmdline-tools/latest/bin/sdkmanager.bat', 'deps/android/sdk/.temp/x',
    'deps/android/sdk/.downloadIntermediates/y', 'deps/android/src/SDL2-2.30.12/CMakeLists.txt',
    'deps/android/src/build-sdl/build.ninja', 'deps/android/jdk-17.part/jdk.pkg',
    'deps/android/gradle/wrapper/dists/gradle-8.9-bin/abc/gradle-8.9-bin.zip',
    'android/app/build/intermediates/a.dex', 'android/app/build/game-res/mipmap/ic.png',
    'android/app/jniLibs/arm64-v8a/libmain.so', 'android/.gradle/8.9/x.lock', 'android/build/reports/r.html',
]


def make(root, rels, data=b'x' * 1000):
    for r in rels:
        p = os.path.join(root, *r.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(data)


def exists(root, rel):
    return os.path.lexists(os.path.join(root, *rel.split('/')))


class Cleanup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, 'Demon\'s Souls [test] & co')   # a hostile folder name
        self.keys = os.path.join(self.tmp.name, 'appdata', 'demons-souls-recomp', 'keys', 'self_keys.txt')
        self.env = {}
        make(self.root, KEEP + DELETE)
        make(self.tmp.name, [os.path.relpath(self.keys, self.tmp.name).replace(os.sep, '/')])
        with open(os.path.join(self.root, 'game', '.update'), 'w') as f:
            json.dump({'title_id': 'BCAS20071', 'version': '01.04'}, f)
        with open(os.path.join(self.root, 'setup', 'local_config.json'), 'w') as f:
            json.dump({'image': 'D:/x.iso'}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cleanup(self, **kw):
        kw.setdefault('keys_file', self.keys)
        kw.setdefault('env', self.env)
        return cleanup.run(root=self.root, **kw)

    def test_keeps_the_compiler_and_update_state_deletes_the_rest(self):
        freed, done, failed = self.run_cleanup()
        for r in KEEP:
            self.assertTrue(exists(self.root, r), 'deleted but needed: ' + r)
        for r in DELETE:
            self.assertFalse(exists(self.root, r), 'left behind: ' + r)
        self.assertFalse(os.path.exists(self.keys))
        self.assertFalse(os.path.exists(os.path.dirname(self.keys)), 'the empty keys folder stays')
        self.assertTrue(os.path.isdir(os.path.dirname(os.path.dirname(self.keys))), 'the launcher\'s folder goes')
        self.assertEqual(failed, [])
        self.assertGreaterEqual(freed, len(DELETE) * 1000)
        # a second run finds nothing more
        self.assertEqual(self.run_cleanup()[1], [])

    def test_dry_run_changes_nothing(self):
        freed, done, _ = self.run_cleanup(dry_run=True)
        self.assertTrue(done)
        self.assertGreater(freed, 0)
        for r in KEEP + DELETE:
            self.assertTrue(exists(self.root, r), r)
        self.assertTrue(os.path.exists(self.keys))

    def test_opt_out(self):
        for env, cfg in (({'DS_KEEP_SETUP_TOOLS': '1'}, None), ({'DS_KEEP_SETUP_TOOLS': 'yes'}, None),
                         ({}, {'keep_setup_tools': True})):
            if cfg:
                with open(os.path.join(self.root, 'setup', 'local_config.json'), 'w') as f:
                    json.dump(cfg, f)
            self.assertEqual(self.run_cleanup(env=env), (0, [], []))
            for r in DELETE:
                self.assertTrue(exists(self.root, r), r)

    def test_zero_means_clean(self):
        self.assertIsNone(cleanup.keep_all(self.root, {'DS_KEEP_SETUP_TOOLS': '0'}))
        self.assertIsNone(cleanup.keep_all(self.root, {'DS_KEEP_SETUP_TOOLS': ''}))

    def test_steps_not_finished_keep_their_tools(self):
        os.remove(os.path.join(self.root, 'game', 'PS3_GAME', 'USRDIR', 'EBOOT.elf'))   # not decrypted yet
        os.remove(os.path.join(self.root, 'deps', 'xwin', '.ds_done'))                   # SDK fetch unfinished
        os.remove(os.path.join(self.root, 'game', '.update'))                            # 1.04 not installed
        os.remove(os.path.join(self.root, 'port', '.lifted'))                            # lift unfinished
        self.run_cleanup()
        for r in ('deps/rpcs3/rpcs3.exe', 'deps/7zr.exe', 'deps/xwin-bin/xwin.exe',
                  'updates/UP0700-BCAS20071_00-DEMONSSOULS00104-A0104-V0100-PE.pkg',
                  'port/.stage/recompiled/ppu_recomp_000.cpp', 'port/game/EBOOT.ELF'):
            self.assertTrue(exists(self.root, r), r)
        self.assertTrue(os.path.exists(self.keys), 'keys kept until EBOOT.elf is there')
        for r in ('deps/update.zip', 'deps/llvm.part/bin/clang-cl.exe', 'DemonsSoulsLauncher.exe.old'):
            self.assertFalse(exists(self.root, r), r)

    def test_update_from_100_keeps_the_pkg(self):
        with open(os.path.join(self.root, 'game', '.update'), 'w') as f:
            json.dump({'title_id': 'BCAS20071', 'version': '01.00'}, f)
        self.run_cleanup()
        self.assertTrue(exists(self.root, 'updates/UP0700-BCAS20071_00-DEMONSSOULS00104-A0104-V0100-PE.pkg'))

    def test_update_without_title_keeps_the_pkg(self):
        with open(os.path.join(self.root, 'game', '.update'), 'w') as f:
            json.dump({'version': '01.04'}, f)
        self.run_cleanup()
        self.assertTrue(exists(self.root, 'updates/UP0700-BCAS20071_00-DEMONSSOULS00104-A0104-V0100-PE.pkg'))

    def test_old_files_behind_a_junction_stay(self):
        outside = os.path.join(self.tmp.name, 'elsewhere')
        make(outside, ['precious.txt', 'precious.txt.old'])
        link = os.path.join(self.root, 'linkdir')
        try:
            if os.name == 'nt':
                import _winapi
                _winapi.CreateJunction(outside, link)
            else:
                os.symlink(outside, link)
        except (OSError, AttributeError, ImportError) as e:
            self.skipTest(f'no links here: {e}')
        self.assertTrue(cleanup._is_link(link))
        self.run_cleanup()
        self.assertTrue(os.path.isfile(os.path.join(outside, 'precious.txt.old')))

    def test_old_without_its_file_stays(self):
        make(self.root, ['tools/gone.py.old'])
        self.run_cleanup()
        self.assertTrue(exists(self.root, 'tools/gone.py.old'))

    def test_read_only_files_go(self):
        p = os.path.join(self.root, 'deps', 'rpcs3', 'rpcs3.exe')
        os.chmod(p, stat.S_IREAD)
        os.chmod(os.path.join(self.root, 'deps', '7zr.exe'), stat.S_IREAD)
        self.run_cleanup()
        self.assertFalse(exists(self.root, 'deps/rpcs3'))
        self.assertFalse(exists(self.root, 'deps/7zr.exe'))

    def test_a_link_out_of_the_folder_is_not_followed(self):
        outside = os.path.join(self.tmp.name, 'elsewhere')
        make(outside, ['precious.txt'])
        link = os.path.join(self.root, 'deps', 'rpcs3', 'linked')
        try:
            if os.name == 'nt':
                import _winapi
                _winapi.CreateJunction(outside, link)
            else:
                os.symlink(outside, link)
        except (OSError, AttributeError, ImportError) as e:
            self.skipTest(f'no links here: {e}')
        self.run_cleanup()
        self.assertTrue(os.path.isfile(os.path.join(outside, 'precious.txt')))
        self.assertFalse(exists(self.root, 'deps/rpcs3'))

    def test_a_file_in_use_is_left_and_said(self):
        if os.name != 'nt':
            self.skipTest('Windows file locking')
        p = os.path.join(self.root, 'DemonsSoulsLauncher.exe.old')
        import msvcrt  # noqa: F401 -- an open handle without FILE_SHARE_DELETE blocks the delete on Windows
        with open(p, 'rb'):
            freed, done, failed = self.run_cleanup()
        self.assertEqual(failed, [p])
        self.assertTrue(os.path.exists(p))
        self.assertFalse(exists(self.root, 'deps/rpcs3'))

    def test_key_file_named_by_the_player_stays(self):
        # plan() is given no key file when nobody's default applies; a custom DES_SELF_KEYS is never deleted
        self.assertNotIn(os.path.abspath(self.keys), [p for p, _ in cleanup.plan(self.root, keys_file='')])

    def test_deep_deletes_the_compiler_but_keeps_the_licence_and_the_exe(self):
        make(self.root, ['deps/llvm/x/bin/clang-cl.exe', 'deps/xwin/.ds_done', 'deps/.ms_licence_accepted',
                         'deps/.portable_compiler', 'port/build_opt/DemonsSoulsRecomp.exe', 'port/build_opt/x.dll',
                         'port/build_opt/built/lifted-code.patch', 'port/build_opt/obj/a.obj'])
        self.run_cleanup(deep=True)
        for r in ('deps/.ms_licence_accepted', 'deps/.portable_compiler', 'port/build_opt/DemonsSoulsRecomp.exe',
                  'port/build_opt/x.dll', 'port/build_opt/built/lifted-code.patch'):
            self.assertTrue(exists(self.root, r), 'deleted but needed: ' + r)
        for r in ('deps/llvm', 'deps/xwin', 'port/build_opt/obj'):
            self.assertFalse(exists(self.root, r), 'left behind: ' + r)

    def test_deep_remembers_the_licence_of_an_older_setup(self):
        make(self.root, ['deps/xwin/.ds_done'])
        self.assertFalse(exists(self.root, 'deps/.ms_licence_accepted'))
        self.run_cleanup(deep=True)
        self.assertFalse(exists(self.root, 'deps/xwin'))
        self.assertTrue(exists(self.root, 'deps/.ms_licence_accepted'))

    def test_recorded_key_file_named_by_the_player_stays(self):
        # setup.py records fetch_keys.py's path; with DES_SELF_KEYS that is the player's own file
        sys.path.insert(0, os.path.join(REPO, 'setup'))
        import runstate
        mine = os.path.join(self.tmp.name, 'my keys', 'ps3.txt')
        make(self.tmp.name, ['my keys/ps3.txt'])
        runstate.save_state(self.root, keys_file=mine)
        self.assertIsNone(cleanup.recorded_keys_file(self.root))
        self.run_cleanup(keys_file=None, env={'LOCALAPPDATA': os.path.join(self.tmp.name, 'appdata')})
        self.assertTrue(os.path.exists(mine))
        runstate.save_state(self.root, keys_file=self.keys)
        self.assertEqual(cleanup.recorded_keys_file(self.root), self.keys)

    def test_default_key_file_follows_fetch_keys(self):
        sys.path.insert(0, os.path.join(REPO, 'tools'))
        import fetch_keys
        env = {k: v for k, v in os.environ.items() if k not in ('DES_SELF_KEYS', 'RES_SELF_KEYS')}
        old = dict(os.environ)
        try:
            os.environ.clear(); os.environ.update(env)
            self.assertEqual(cleanup.default_keys_file(os.environ), fetch_keys.default_path())
        finally:
            os.environ.clear(); os.environ.update(old)

    def test_android(self):
        make(self.root, ANDROID_KEEP + ANDROID_DELETE)
        self.run_cleanup()   # without --android: none of it
        for r in ANDROID_KEEP + ANDROID_DELETE:
            self.assertTrue(exists(self.root, r), r)
        self.run_cleanup(android=True)
        for r in ANDROID_KEEP:
            self.assertTrue(exists(self.root, r), 'deleted but needed: ' + r)
        for r in ANDROID_DELETE:
            self.assertFalse(exists(self.root, r), 'left behind: ' + r)

    def test_android_unfinished_keeps_what_it_still_needs(self):
        make(self.root, ANDROID_KEEP + ANDROID_DELETE)
        for r in ('deps/android/sdk/build-tools/34.0.0/aapt2.exe', 'deps/android/prefix-arm64/lib/libglslang.a',
                  'deps/android/gradle/wrapper/dists/gradle-8.9-bin/abc/gradle-8.9-bin.zip.ok',
                  'android/app/build/outputs/apk/debug/app-debug.apk'):
            os.remove(os.path.join(self.root, *r.split('/')))
        os.rmdir(os.path.join(self.root, 'deps', 'android', 'sdk', 'build-tools', '34.0.0'))
        self.run_cleanup(android=True)
        for r in ('deps/android/sdk/cmdline-tools/latest/bin/sdkmanager.bat',
                  'deps/android/src/SDL2-2.30.12/CMakeLists.txt',
                  'deps/android/gradle/wrapper/dists/gradle-8.9-bin/abc/gradle-8.9-bin.zip',
                  'android/app/build/intermediates/a.dex', 'android/app/jniLibs/arm64-v8a/libmain.so'):
            self.assertTrue(exists(self.root, r), r)
        self.assertFalse(exists(self.root, 'deps/android/sdk/.temp'))

    def test_an_sdk_outside_the_folder_is_never_touched(self):
        # android/env.sh uses a player's own SDK (ANDROID_HOME, or Android Studio's) in place: cleanup only ever
        # looks in deps/android, so an SDK elsewhere has nothing in plan()
        sdk = os.path.join(self.tmp.name, 'AndroidStudioSdk')
        make(sdk, ['cmdline-tools/latest/bin/sdkmanager', 'ndk/28.2.13676358/build/cmake/android.toolchain.cmake'])
        for p, _ in cleanup.plan(self.root, android=True, keys_file=''):
            self.assertTrue(os.path.normcase(p).startswith(os.path.normcase(self.root)), p)
        self.run_cleanup(android=True)
        self.assertTrue(os.path.isfile(os.path.join(sdk, 'cmdline-tools', 'latest', 'bin', 'sdkmanager')))

    def test_command_line(self):
        home = os.path.join(self.tmp.name, 'home')
        env = dict(os.environ, LOCALAPPDATA=os.path.join(self.tmp.name, 'appdata'), HOME=home,
                   XDG_DATA_HOME=os.path.join(self.tmp.name, 'appdata'), USERPROFILE=home)
        env.pop('DS_KEEP_SETUP_TOOLS', None)
        script = os.path.join(REPO, 'setup', 'cleanup.py')
        r = subprocess.run([sys.executable, script, '--root', self.root, '--dry-run'], env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('would free', r.stdout)
        self.assertTrue(exists(self.root, 'deps/rpcs3/rpcs3.exe'))
        r = subprocess.run([sys.executable, script, '--root', self.root], env=env, capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len([l for l in r.stdout.splitlines() if l.strip()]), 1, r.stdout)   # one summary line
        self.assertRegex(r.stdout, r'cleanup: freed [\d.]+ (KB|MB|bytes) \(\d+ setup-only items\); kept LLVM, '
                                   r'the Microsoft CRT \+ SDK \(the compiler\) and what updates need')
        self.assertFalse(exists(self.root, 'deps/rpcs3'))
        self.assertTrue(exists(self.root, 'deps/llvm'))
        self.assertEqual(subprocess.run([sys.executable, script, '--bogus'], capture_output=True, env=env,
                                        timeout=60).returncode, 2)

    def test_safe_run_never_raises(self):
        orig = cleanup.plan
        cleanup.plan = lambda *a, **k: 1 / 0
        try:
            self.assertEqual(cleanup.safe_run(root=self.root, keys_file=self.keys, env={}), (0, [], []))
        finally:
            cleanup.plan = orig


if __name__ == '__main__':
    unittest.main()
