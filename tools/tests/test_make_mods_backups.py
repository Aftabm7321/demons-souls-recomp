"""backup_saves keeps the newest KEEP_BACKUPS even when several are made in the same second (_2 ... _10 sort as numbers)."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import make_mods


class Backups(unittest.TestCase):
    def test_same_second_keeps_newest(self):
        import time
        real = time.strftime
        time.strftime = lambda fmt, *a: '2026-01-01_00-00-00'
        try:
            with tempfile.TemporaryDirectory() as g:
                sv = os.path.join(g, make_mods.SAVES_REL, 'X')
                os.makedirs(sv)
                for i in range(13):
                    open(os.path.join(sv, 'USR-DATA'), 'w').write(str(i))
                    make_mods.backup_saves(g, 'run %d' % i)
                left = sorted(os.listdir(os.path.join(g, 'mod_backups')))
                self.assertEqual(len(left), make_mods.KEEP_BACKUPS)
                whys = {open(os.path.join(g, 'mod_backups', d, 'WHY.txt')).read().split('\n')[0] for d in left}
                self.assertEqual(whys, {'run %d' % i for i in range(3, 13)})
        finally:
            time.strftime = real


if __name__ == '__main__':
    unittest.main()
