"""The Saves / Mods windows open and list (needs a display; skipped without one: the headless logic is in
test_launcher_data.py)."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

try:
    import tkinter
    _r = tkinter.Tk()
    _r.destroy()
    HAVE_TK = True
except Exception:   # no tkinter, or no display
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, 'no display')
class Windows(unittest.TestCase):
    def test_saves_and_mods(self):
        import launcher, launcher_data as D
        with tempfile.TemporaryDirectory() as t:
            os.environ['PS3_GAMEDATA_ROOT'] = os.path.join(t, 'gamedata')
            try:
                sd = os.path.join(D.savedata(), 'BLUS30443DEMONSS005')
                os.makedirs(sd)
                with open(os.path.join(sd, 'PARAM.PFD'), 'w') as f:
                    f.write('USR-DATA\n')
                r = tkinter.Tk()
                w = launcher.show_saves(r, lambda: True, lambda s: None)
                r.update()
                from tkinter import ttk
                def trees(x):
                    return [c for c in x.winfo_children() if isinstance(c, ttk.Treeview)]
                self.assertEqual(trees(w)[0].get_children(), ('BLUS30443DEMONSS005',))
                launcher.show_mods(r).destroy()
                w.destroy()
                r.destroy()
            finally:
                os.environ.pop('PS3_GAMEDATA_ROOT', None)


if __name__ == '__main__':
    unittest.main()
