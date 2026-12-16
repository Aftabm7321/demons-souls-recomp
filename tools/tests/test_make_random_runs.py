"""Tests for the randomiser's runs (tools/make_random.py, NOTES fix 260): no game files.

  python3 tools/tests/test_make_random_runs.py
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import make_random as mr                    # noqa: E402
from test_make_item_catalog import make_game   # noqa: E402  (its made-up game folder)


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)


class Runs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.out = contextlib.redirect_stdout(io.StringIO())
        self.out.__enter__()

    def tearDown(self):
        self.out.__exit__(None, None, None)
        self.tmp.cleanup()

    def test_run_numbers_are_digits(self):
        self.assertEqual(mr.run_number(' 7\n'), 7)
        for bad in ('', '0', '10000', '-1', '1a', '..', '1/2'):
            self.assertIsNone(mr.run_number(bad), bad)
        with self.assertRaises(SystemExit):
            mr.pick_run(self.d, '../1')

    def test_pick_run(self):
        self.assertEqual(mr.pick_run(self.d, None), 1)
        self.assertEqual(mr.pick_run(self.d, '12'), 12)
        os.makedirs(os.path.join(self.d, 'runs', '3'))
        put(os.path.join(self.d, 'last.txt'), '3\n')
        self.assertEqual(mr.pick_run(self.d, None), 3)

    def test_old_saves_move_into_a_run(self):
        put(os.path.join(self.d, 'seed.txt'), '1234\n')
        put(os.path.join(self.d, 'gamedata', 'SAVE'), 'x')
        mr.migrate(self.d)
        self.assertTrue(os.path.isfile(os.path.join(self.d, 'runs', '1', 'gamedata', 'SAVE')))
        self.assertTrue(os.path.isfile(os.path.join(self.d, 'runs', '1', 'seed.txt')))
        self.assertEqual(mr.pick_run(self.d, None), 1)

    def test_item_list_in_the_run_saves(self):
        game, saves = os.path.join(self.d, 'game'), os.path.join(self.d, 'runs', '2', 'gamedata')
        make_game(game)
        mr.item_catalog(game, saves)
        tsv = os.path.join(saves, 'modmenu', 'items.tsv')
        with open(tsv, 'rb') as f:
            self.assertTrue(f.read().startswith(b'DES_MODMENU_ITEMS 1 '))
        before = os.stat(tsv).st_mtime_ns
        mr.item_catalog(game, saves)
        self.assertEqual(os.stat(tsv).st_mtime_ns, before)

    def test_no_item_list_never_stops_the_launch(self):
        with contextlib.redirect_stderr(io.StringIO()):
            mr.item_catalog(os.path.join(self.d, 'nothing'), os.path.join(self.d, 'saves'))
        self.assertFalse(os.path.exists(os.path.join(self.d, 'saves', 'modmenu', 'items.tsv')))


if __name__ == '__main__':
    unittest.main()
