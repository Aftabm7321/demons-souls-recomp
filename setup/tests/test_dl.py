"""setup/dl.py against a local HTTP server (no internet): a bad hash, a resume after a cut, a 404, a good file not
downloaded again, download events, cancel.

Run: python -m unittest discover -s setup/tests   (from the repository root), or from setup/tests.
"""
import hashlib, http.server, io, json, os, sys, tempfile, threading, unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import dl  # noqa: E402
import progress  # noqa: E402

DATA = bytes(range(256)) * 4096   # 1 MB
SHA = hashlib.sha256(DATA).hexdigest()


class Handler(http.server.BaseHTTPRequestHandler):
    hits = []
    cut_first = False

    def log_message(self, *a):
        pass

    def do_GET(self):
        Handler.hits.append((self.path, self.headers.get('Range')))
        if self.path == '/missing':
            self.send_response(404)
            self.end_headers()
            return
        start = 0
        rng = self.headers.get('Range')
        if rng and rng.startswith('bytes='):
            start = int(rng[6:].split('-')[0])
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {start}-{len(DATA) - 1}/{len(DATA)}')
        else:
            self.send_response(200)
        body = DATA[start:]
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if Handler.cut_first and len(Handler.hits) == 1:
            self.wfile.write(body[:300000])   # the connection dies after 300 KB
            self.wfile.flush()
            self.connection.shutdown(2)
            return
        self.wfile.write(body)


class Downloads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.url = f'http://127.0.0.1:{cls.srv.server_address[1]}'
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        progress.set_root(self.tmp.name)
        progress._rate.clear()
        progress._state.update(step=None, error=None, cancel=False, cancel_t=0.0)
        Handler.hits, Handler.cut_first = [], False
        self.env = mock.patch.dict(os.environ, {'DS_PROGRESS': 'jsonl', 'DS_GUI': '1', 'NO_PROXY': '*',
                                                'no_proxy': '*'})
        self.env.start()
        self.sleep = mock.patch.object(dl.time, 'sleep', lambda s: None)
        self.sleep.start()
        self.dest = os.path.join(self.tmp.name, 'deps', 'thing.zip')

    def tearDown(self):
        self.sleep.stop()
        self.env.stop()
        progress.set_root(None)
        self.tmp.cleanup()

    def events(self, text):
        return [json.loads(l[5:]) for l in text.splitlines() if l.startswith('@@DS ')]

    def test_good_download_with_events(self):
        with redirect_stdout(io.StringIO()) as out:
            dl.fetch(self.url + '/thing.zip', self.dest, SHA, 'Thing 1.0', 'compiler')
        with open(self.dest, 'rb') as f:
            self.assertEqual(f.read(), DATA)
        self.assertFalse(os.path.exists(self.dest + '.part'))
        ev = self.events(out.getvalue())
        self.assertTrue(ev)
        self.assertEqual({e['ev'] for e in ev}, {'download'})
        self.assertEqual((ev[-1]['done'], ev[-1]['total'], ev[-1]['host'], ev[-1]['name'], ev[-1]['id']),
                         (len(DATA), len(DATA), '127.0.0.1', 'Thing 1.0', 'compiler'))

    def test_bad_hash(self):
        with redirect_stdout(io.StringIO()), self.assertRaises(progress.Failure) as cm:
            dl.fetch(self.url + '/thing.zip', self.dest, '0' * 64)
        self.assertEqual(cm.exception.code, 'download_hash')
        self.assertFalse(os.path.exists(self.dest))
        self.assertFalse(os.path.exists(self.dest + '.part'))

    def test_resume_after_a_cut(self):
        Handler.cut_first = True
        with redirect_stdout(io.StringIO()):
            dl.fetch(self.url + '/thing.zip', self.dest, SHA)
        with open(self.dest, 'rb') as f:
            self.assertEqual(f.read(), DATA)
        self.assertEqual(len(Handler.hits), 2)
        self.assertIsNone(Handler.hits[0][1])
        self.assertTrue(Handler.hits[1][1].startswith('bytes='), Handler.hits)

    def test_resume_a_part_left_by_a_killed_run(self):
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest + '.part', 'wb') as f:
            f.write(DATA[:500000])
        with redirect_stdout(io.StringIO()):
            dl.fetch(self.url + '/thing.zip', self.dest, SHA)
        self.assertEqual(Handler.hits, [('/thing.zip', 'bytes=500000-')])
        with open(self.dest, 'rb') as f:
            self.assertEqual(f.read(), DATA)

    def test_404_is_network_with_host(self):
        with redirect_stdout(io.StringIO()), self.assertRaises(progress.Failure) as cm:
            dl.fetch(self.url + '/missing', self.dest)
        self.assertEqual((cm.exception.code, cm.exception.extra['host'], cm.exception.extra['status']),
                         ('network', '127.0.0.1', 404))
        self.assertEqual(len(Handler.hits), 1)   # a 404 is not tried again

    def test_good_file_not_downloaded_again(self):
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest, 'wb') as f:
            f.write(DATA)
        dl.fetch(self.url + '/thing.zip', self.dest, SHA)
        self.assertEqual(Handler.hits, [])

    def test_offline_is_network(self):
        with redirect_stdout(io.StringIO()), self.assertRaises(progress.Failure) as cm:
            dl.fetch('http://127.0.0.1:9/x.zip', self.dest, tries=2, timeout=2)
        self.assertEqual((cm.exception.code, cm.exception.extra['host']), ('network', '127.0.0.1'))

    def test_cancel_stops_and_keeps_the_part(self):
        os.makedirs(os.path.join(self.tmp.name, 'logs'))
        open(os.path.join(self.tmp.name, 'logs', 'cancel.request'), 'w').close()
        with redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as cm:
            dl.fetch(self.url + '/thing.zip', self.dest, SHA)
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(self.events(out.getvalue())[-1]['code'], 'cancelled')
        self.assertFalse(os.path.exists(self.dest))

    def test_fetch_bytes(self):
        self.assertEqual(dl.fetch_bytes(self.url + '/thing.zip', SHA), DATA)
        with self.assertRaises(progress.Failure) as cm:
            dl.fetch_bytes(self.url + '/thing.zip', '1' * 64)
        self.assertEqual(cm.exception.code, 'download_hash')


if __name__ == '__main__':
    unittest.main()
