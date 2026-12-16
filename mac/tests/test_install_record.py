"""The install record (game/.install_manifest.json) as setup/setup.py writes it, with a synthetic disc image, and
disc_cleanup.verify(): the later steps as no-ops with the image forbidden. Temp folders only; the kit is faked by
patching setup.py's paths."""
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'setup'), str(ROOT / 'tools'), str(Path(__file__).parent)]
import disc_cleanup as dc
import ds_fixtures as fx
import progress
import setup as S


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='ds record ')
        self.addCleanup(self.tmp.cleanup)
        self.t = Path(self.tmp.name)
        self.kit = self.t / 'kit'
        fx.fake_kit(self.kit)
        for name, val in (('ROOT', str(self.kit)), ('GAME', str(self.kit / 'game')),
                          ('USRDIR', str(self.kit / 'game' / 'PS3_GAME' / 'USRDIR')), ('PORT', str(self.kit / 'port')),
                          ('CONFIG', str(self.kit / 'setup' / 'local_config.json'))):
            p = patch.object(S, name, val)
            p.start()
            self.addCleanup(p.stop)
        env = patch.dict(os.environ, {'DS_TRASH_BACKEND': 'builtin', 'XDG_DATA_HOME': str(self.t / 'xdg')})
        env.start()
        self.addCleanup(env.stop)
        for k in ('DS_PROGRESS', 'DS_GUI', 'DS_ASSUME_YES', 'DS_IMAGE_FORBIDDEN', 'DS_NO_UPDATE', 'DS_NATIVE'):
            os.environ.pop(k, None)
        p = patch.object(S.build, 'BUILD', str(self.kit / 'port' / 'build_opt'))   # never the real build folder
        p.start()
        self.addCleanup(p.stop)
        p = patch.object(progress, 'root', lambda: str(self.kit))
        p.start()
        self.addCleanup(p.stop)
        region = S.REGION
        self.addCleanup(S.set_region, region)
        self.disc = self.t / 'disc'
        self.disc.mkdir()
        self.iso = self.disc / 'Demon Souls (USA).iso'
        self.sizes = fx.make_iso(str(self.iso), extra={'/PS3_GAME/USRDIR/A.DAT': b'a' * 5000})

    def lines(self, fn):
        buf = io.StringIO()
        with redirect_stdout(buf):
            try:
                rc = fn()
            except SystemExit as e:
                rc = e.code
        return rc, buf.getvalue().splitlines()


class GameStep(Base):
    def run_game(self, args=None, cfg=None):
        with patch.object(S, 'run', lambda *a, **k: None), patch.object(S, 'step_update', lambda *a, **k: None):
            return self.lines(lambda: S.step_game(args or {'image': str(self.iso)}, cfg if cfg is not None else {}))

    def test_extracts_checks_records_and_marks(self):
        rc, lines = self.run_game()
        self.assertIsNone(rc)
        game = self.kit / 'game'
        self.assertEqual((game / '.extracted').read_text(), str(self.iso) + '\n', 'the one-line marker is unchanged')
        m = dc.load_manifest(str(self.kit))
        self.assertEqual(m['source']['kind'], 'iso')
        self.assertEqual(m['source']['size'], self.iso.stat().st_size)
        self.assertEqual(m['source']['path'], str(self.iso))
        self.assertEqual(m['region'], 'US')
        self.assertEqual(m['disc'], {'file_count': 3, 'total_bytes': sum(self.sizes.values()),
                                     'sizes': sorted(self.sizes.values())})
        self.assertEqual(len(m['source']['stream_sha256']), 64)
        self.assertEqual(m['sidecars'], [])
        self.assertEqual(sorted(json.loads((game / dc.MANIFEST).read_text())), sorted(m))
        self.assertFalse(any(l.startswith(progress.PREFIX) for l in lines), 'no protocol lines in a console')

    def test_a_truncated_extraction_never_gets_the_marker(self):
        def cut(*a, **k):   # what the udf_rename step would have left: one file cut short
            (self.kit / 'game' / 'PS3_GAME' / 'USRDIR' / 'A.DAT').write_bytes(b'a' * 100)
        with patch.object(S, 'run', cut), patch.object(S, 'step_update', lambda *a, **k: None):
            rc, lines = self.lines(lambda: S.step_game({'image': str(self.iso)}, {}))
        self.assertEqual(rc, 1)
        self.assertTrue(any('incomplete' in l for l in lines))
        self.assertFalse((self.kit / 'game' / '.extracted').exists())
        self.assertIsNone(dc.load_manifest(str(self.kit)))
        # the next run starts over and succeeds
        rc, _ = self.run_game()
        self.assertIsNone(rc)
        self.assertTrue((self.kit / 'game' / '.extracted').exists())

    def test_early_return_is_unchanged(self):
        self.run_game()
        mtime = (self.kit / 'game' / dc.MANIFEST).stat().st_mtime_ns
        rc, lines = self.run_game(args={}, cfg={})   # no image given: it is not needed any more
        self.assertIsNone(rc)
        self.assertIn('  already extracted', lines)
        self.assertEqual((self.kit / 'game' / dc.MANIFEST).stat().st_mtime_ns, mtime)

    def test_zip_source_records_member_and_others(self):
        z = self.disc / 'redump.zip'
        with zipfile.ZipFile(z, 'w') as zf:
            zf.write(self.iso, 'game.iso')
            zf.writestr('game.cue', 'x')
            zf.writestr('game.dkey', 'x')
        rc, _ = self.run_game({'image': str(z)})
        self.assertIsNone(rc)
        s = dc.load_manifest(str(self.kit))['source']
        self.assertEqual((s['kind'], s['zip_member'], s['zip_other_members']), ('zip', 'game.iso', 2))

    def test_folder_dump(self):
        d = self.t / 'dump'
        (d / 'PS3_GAME' / 'USRDIR').mkdir(parents=True)
        (d / 'PS3_GAME' / 'PARAM.SFO').write_bytes(fx.sfo('BLES00932'))
        (d / 'PS3_GAME' / 'USRDIR' / 'EBOOT.BIN').write_bytes(b'SCE\0abc')
        (d / 'PS3_UPDATE').mkdir()
        (d / 'PS3_UPDATE' / 'PS3UPDAT.PUP').write_bytes(b'u' * 99)
        rc, _ = self.run_game({'image': str(d)})
        self.assertIsNone(rc)
        m = dc.load_manifest(str(self.kit))
        self.assertEqual((m['source']['kind'], m['region'], m['disc']['file_count']), ('folder', 'EU', 2))
        self.assertEqual(dc.delete_eligible(dict(m, verified={'ok': True, 'manifest_id': m['id']}), None, str(self.kit))['reasons'],
                         ['kind_folder'])

    def test_encrypted_image_without_key_asks_and_records_the_matched_key(self):
        key = self.disc / 'Demon Souls (USA).dkey'
        key.write_bytes(b'k' * 16)
        other = self.disc / 'A other.dkey'
        other.write_bytes(b'o' * 16)
        rc, lines = self.lines(lambda: S.disc_key_ex({}, str(self.iso), True, lambda k: k == b'k' * 16))
        self.assertEqual(rc, (b'k' * 16, str(key)), 'the file named like the image wins over another .dkey in the folder')
        self.assertEqual(S.disc_key({}, str(self.iso), True, lambda k: k == b'k' * 16), b'k' * 16, 'the old return value')

class Verify(Base):
    def install_game(self):
        with patch.object(S, 'run', lambda *a, **k: None), patch.object(S, 'step_update', lambda *a, **k: None), \
                redirect_stdout(io.StringIO()):
            S.step_game({'image': str(self.iso)}, {})

    def build_exe(self):
        exe = Path(dc.exe_path(S))
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b'x')

    def test_game_step_is_a_noop_and_cannot_touch_the_image(self):
        self.install_game()
        os.environ['DS_IMAGE_FORBIDDEN'] = '1'
        os.environ['DS_NO_UPDATE'] = '1'
        game = dict(dc.verify_steps(S))['game']
        with redirect_stdout(io.StringIO()):
            self.assertEqual(dc.classify('game', dc.capture(S, game)), 'skip')
            # without the marker the same step would need the image: it fails instead of reading it
            (self.kit / 'game' / '.extracted').unlink()
            with self.assertRaises(RuntimeError):
                game()

    def test_verify_writes_phase_b_once_and_records_the_result(self):
        self.install_game()
        self.build_exe()
        steps = lambda s: [('game', lambda: s.say('  already extracted'))]
        with patch.object(dc, 'verify_steps', steps), redirect_stdout(io.StringIO()):
            res = dc.verify(S)
            self.assertTrue(res['ok'], res)
            m = dc.load_manifest(str(self.kit))
            self.assertIn('PS3_GAME/USRDIR/EBOOT.BIN', m['final']['files'])
            self.assertFalse(dc.needs_verify(m))
            m['final']['written_utc'] = 'kept'
            dc.save_manifest(str(self.kit), m)
            dc.verify(S)
        self.assertEqual(dc.load_manifest(str(self.kit))['final']['written_utc'], 'kept', 'not rewritten by a later verify')
        self.assertNotIn('DS_NO_UPDATE', os.environ, 'put back')

    def test_a_step_that_fails_is_a_problem_not_an_exit(self):
        self.install_game()

        def boom():
            S.fail('toolkit could not be cloned')
        with patch.object(dc, 'verify_steps', lambda s: [('toolkit', boom)]), redirect_stdout(io.StringIO()):
            res = dc.verify(S)
        self.assertFalse(res['ok'])
        self.assertTrue(res['problems'])
        self.assertTrue(dc.needs_verify(dc.load_manifest(str(self.kit))))

    def test_native_paths(self):
        with patch.dict(os.environ, {'DS_NATIVE': '1'}):
            self.assertTrue(dc.exe_path(S).endswith(os.path.join('port', 'build_linux', 'DemonsSoulsRecomp')))

    def test_a_key_inside_the_kit_is_never_offered(self):
        self.install_game()
        key = self.kit / 'game.dkey'
        key.write_text('00' * 16)
        dc.write_phase_b(str(self.kit))
        m = dc.load_manifest(str(self.kit))
        m['sidecars'] = [dc.sidecar_entry(str(key))]
        m['verified'] = {'ok': True, 'manifest_id': m['id']}
        dc.save_manifest(str(self.kit), m)
        st = dc.status(str(self.kit))
        self.assertTrue(st['eligible'], st)
        self.assertIsNone(st['sidecar'])


if __name__ == '__main__':
    unittest.main()
