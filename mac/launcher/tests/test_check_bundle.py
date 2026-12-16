"""scripts/check_bundle.py: folders, bare files (the Windows launcher exe), the per-artifact size cap."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import check_bundle  # noqa: E402


class CheckBundle(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='ds-bundle-')

    def write(self, rel, data):
        p = os.path.join(self.d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(data)
        return p

    def test_a_clean_folder_and_a_clean_exe(self):
        self.write('app/launcher.exe', b'MZ' + b'\0' * 100)
        self.assertEqual(check_bundle.check(os.path.join(self.d, 'app')), [])
        self.assertEqual(check_bundle.check(os.path.join(self.d, 'app', 'launcher.exe')), [])

    def test_game_files_are_rejected_by_name_and_header(self):
        self.write('app/EBOOT.BIN', b'x')
        self.write('app/x.bin', b'SCE\0' + b'\0' * 60)
        self.write('app/USRDIR/a.txt', b'x')
        ppc = bytearray(b'\x7fELF' + b'\0' * 60)
        ppc[5] = 2
        ppc[18:20] = (21).to_bytes(2, 'big')
        self.write('app/lifted.o', bytes(ppc))
        why = sorted(w for _, w in check_bundle.check(os.path.join(self.d, 'app')))
        self.assertEqual(why, ['PS3 file header', 'PowerPC/SPU ELF', 'file name', 'folder name'])
        self.assertEqual(check_bundle.check(os.path.join(self.d, 'app', 'EBOOT.BIN')), [(os.path.join(self.d, 'app', 'EBOOT.BIN'), 'file name')])

    def test_the_size_cap_is_per_argument(self):
        big = self.write('DemonsSoulsLauncher.exe', b'MZ' + b'\0' * (17 << 20))
        self.assertEqual([w for _, w in check_bundle.check(big)], ['17 MB'])
        self.assertEqual(check_bundle.check(big, 40 << 20), [])
        self.assertEqual(check_bundle.main(['--max-mb', '40', big]), 0)
        self.assertEqual(check_bundle.main([big]), 1)


if __name__ == '__main__':
    unittest.main()
