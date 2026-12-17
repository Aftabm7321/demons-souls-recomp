"""The Tk launcher's saves / updates / mods logic (linux/native/launcher_data.py): headless, temp folders only.
Run: python3 -m unittest discover -s linux/native/tests"""
import json, os, sys, tempfile, time, unittest, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import launcher_data as L

SLOT = 'BLUS30443DEMONSS005'


def make_root(t, data=b'one'):
    os.environ.pop('PS3_GAMEDATA_ROOT', None)
    sd = L.savedata(t)
    os.makedirs(os.path.join(sd, SLOT))
    open(os.path.join(sd, SLOT, 'PARAM.PFD'), 'w').write('USR-DATA\n')
    open(os.path.join(sd, SLOT, 'USR-DATA'), 'wb').write(data)
    return sd


class Saves(unittest.TestCase):
    def test_slot_names(self):
        self.assertTrue(L.valid_slot(SLOT))
        self.assertFalse(L.valid_slot('BLUS30443'))
        self.assertFalse(L.valid_slot('../BLUS30443X'))
        self.assertFalse(L.valid_slot('NPUB12345X'))

    def test_restore_the_oldest_of_ten_backups(self):
        """the safety backup prunes the oldest of the ten kept: the restore must still work, from a copy made first"""
        with tempfile.TemporaryDirectory() as t:
            sd = make_root(t, b'v0')
            ids = []
            for i in range(10):
                open(os.path.join(sd, SLOT, 'USR-DATA'), 'wb').write(b'v%d' % i)
                ids.append(L.make_backup(t, 'b%d' % i))
            open(os.path.join(sd, SLOT, 'USR-DATA'), 'wb').write(b'now')
            slots, safety = L.restore_backup(t, sorted(ids)[0])
            self.assertEqual(slots, [SLOT])
            self.assertEqual(open(os.path.join(sd, SLOT, 'USR-DATA'), 'rb').read(), b'v0')
            self.assertEqual(open(os.path.join(L.backups_dir(t), safety, 'savedata', SLOT, 'USR-DATA'), 'rb').read(), b'now')
            self.assertEqual([d for d in os.listdir(os.path.dirname(L.backups_dir(t))) if d.startswith('.restore')], [])

    def test_backup_restore(self):
        with tempfile.TemporaryDirectory() as t:
            sd = make_root(t)
            self.assertEqual([s['name'] for s in L.list_slots(t)], [SLOT])
            bid = L.make_backup(t, 'manual')
            self.assertEqual([b['id'] for b in L.list_backups(t)], [bid])
            self.assertEqual(L.list_backups(t)[0]['slots'], [SLOT])
            open(os.path.join(sd, SLOT, 'USR-DATA'), 'wb').write(b'two')
            time.sleep(1.1)
            slots, safety = L.restore_backup(t, bid)
            self.assertEqual(slots, [SLOT])
            self.assertEqual(open(os.path.join(sd, SLOT, 'USR-DATA'), 'rb').read(), b'one')
            self.assertEqual(len(L.list_backups(t)), 2)   # the safety backup of 'two'
            self.assertEqual(open(os.path.join(L.backups_dir(t), safety, 'savedata', SLOT, 'USR-DATA'), 'rb').read(), b'two')
            for bad in ('', '..', '../x', '.restore', 'nope'):
                with self.assertRaises(L.SaveError):
                    L.restore_backup(t, bad)

    def test_no_saves_no_backup(self):
        with tempfile.TemporaryDirectory() as t:
            os.environ.pop('PS3_GAMEDATA_ROOT', None)
            self.assertIsNone(L.make_backup(t))
            self.assertEqual(L.list_slots(t), [])
            with self.assertRaises(L.SaveError):
                L.export_zip(t, os.path.join(t, 'x.zip'))

    def test_zip_round_trip(self):
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as u:
            sd = make_root(t, b'abc')
            z = os.path.join(t, 's.zip')
            self.assertEqual(L.export_zip(t, z), 1)
            names = zipfile.ZipFile(z).namelist()
            self.assertIn(SLOT + '/USR-DATA', names)
            self.assertEqual(json.loads(zipfile.ZipFile(z).read(L.ZIP_MANIFEST))['saves'], [SLOT])
            sd2 = make_root(u, b'old')
            slots, backup = L.import_zip(u, z)
            self.assertEqual(slots, [SLOT])
            self.assertIsNotNone(backup)           # the replaced save was backed up first
            self.assertEqual(open(os.path.join(sd2, SLOT, 'USR-DATA'), 'rb').read(), b'abc')
            self.assertFalse(os.path.exists(os.path.join(sd2, '.import')))

    def test_zip_refusals(self):
        with tempfile.TemporaryDirectory() as t:
            make_root(t)
            def zip_of(name, files):
                p = os.path.join(t, name)
                with zipfile.ZipFile(p, 'w') as z:
                    for n, d in files.items():
                        z.writestr(n, d)
                return p
            with self.assertRaisesRegex(L.SaveError, 'no Demon'):
                L.import_zip(t, zip_of('a.zip', {'readme.txt': 'x'}))
            with self.assertRaisesRegex(L.SaveError, 'RPCS3'):
                L.import_zip(t, zip_of('b.zip', {SLOT + '/PARAM.SFO': b'x', SLOT + '/USR-DATA': b'x'}))
            with self.assertRaisesRegex(L.SaveError, 'console'):
                L.import_zip(t, zip_of('c.zip', {SLOT + '/PARAM.PFD': b'\x00\xff\xfe', SLOT + '/USR-DATA': b'x'}))
            bad = zip_of('d.zip', {'../' + SLOT + '/PARAM.PFD': b'USR-DATA\n', SLOT + '/../evil/PARAM.PFD': b'x'})
            with self.assertRaises(L.SaveError):
                L.import_zip(t, bad)
            open(os.path.join(t, 'e.zip'), 'w').write('not a zip')
            with self.assertRaisesRegex(L.SaveError, 'not a .zip'):
                L.import_zip(t, os.path.join(t, 'e.zip'))
            # nothing was touched by the refusals
            self.assertEqual(open(os.path.join(L.savedata(t), SLOT, 'USR-DATA'), 'rb').read(), b'one')

    def test_zip_slot_anywhere(self):
        with tempfile.TemporaryDirectory() as t:
            sd = make_root(t)
            p = os.path.join(t, 'r.zip')
            with zipfile.ZipFile(p, 'w') as z:
                z.writestr('savedata/' + SLOT + '/PARAM.PFD', 'USR-DATA\n')
                z.writestr('savedata/' + SLOT + '/USR-DATA', 'zz')
                z.writestr('__MACOSX/' + SLOT + '/USR-DATA', 'junk')
            L.import_zip(t, p)
            self.assertEqual(open(os.path.join(sd, SLOT, 'USR-DATA')).read(), 'zz')


class Updates(unittest.TestCase):
    def test_events(self):
        lines = ['log text', '@@DS {"ev":"hello"}', '@@DS not json',
                 '@@DS ' + json.dumps({'ev': 'update', 'current': 'v1', 'latest': 'v2', 'available': True,
                                      'notes': '- a', 'kind': 'git', 'dirty': False, 'behind': 3})]
        info, err = L.update_summary(lines)
        self.assertEqual((info['current'], info['latest'], info['available'], info['behind']), ('v1', 'v2', True, 3))
        self.assertIsNone(err)
        info, err = L.update_summary(['@@DS ' + json.dumps({'ev': 'error', 'code': 'network', 'text': 'no net'})])
        self.assertIsNone(info)
        self.assertEqual(err, 'no net')

    def test_argv(self):
        a = L.update_argv('install', '/r')
        self.assertEqual(a[1:], [os.path.join('/r', 'setup', 'run.py'), 'update', '--install', '--progress', 'jsonl'])

    def test_check_runs_dry(self):
        # the real run.py in --dry-run: no network, and it answers with an update event
        import subprocess
        r = subprocess.run([sys.executable, L.run_py(), 'update', '--check', '--dry-run', '--progress', 'jsonl'],
                           cwd=L.ROOT, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        info, err = L.update_summary(r.stdout.splitlines())
        self.assertIsNotNone(info, r.stdout + r.stderr)
        self.assertFalse(info['available'])


class Mods(unittest.TestCase):
    def test_list(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(L.list_mods(t), [])
            os.makedirs(os.path.join(t, 'mods'))
            open(os.path.join(t, 'mods', 'B.zip'), 'wb').write(b'12')
            open(os.path.join(t, 'mods', 'a.7z'), 'wb').write(b'1')
            open(os.path.join(t, 'mods', 'README.txt'), 'w').write('x')
            self.assertEqual([m['name'] for m in L.list_mods(t)], ['a.7z', 'B.zip'])


if __name__ == '__main__':
    unittest.main()
