import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from app.review_server import Server, register


class ReviewServerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.form = self.root / "form/review.html"
        self.form.parent.mkdir()
        self.form.write_bytes(b'<video src="../01.mp4"></video>')
        (self.root / "01.mp4").write_bytes(b"0123456789")
        (self.root / "02.mp4").write_bytes(b"not registered")
        self.url = urlsplit(register(self.form, "<sample>", 1, voice=True, root=self.root)).path
        self.prefix = self.url.split("form/")[0]
        self.server = Server(self.root, 0)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)

    def request(self, path, method="GET", **headers):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        headers.setdefault("Host", f"localhost:{self.server.server_port}")
        try:
            connection.request(method, path, headers=headers)
            r = connection.getresponse()
            return r.status, r.read(), r.headers
        finally:
            connection.close()

    def test_catalog_and_permissions(self):
        self.assertIn(b"&lt;sample&gt;", self.request("/")[1])
        status, body, headers = self.request(self.url)
        self.assertEqual((status, body), (200, self.form.read_bytes()))
        self.assertIn("microphone=(self)", headers["Permissions-Policy"])
        other = self.root / "review.html"
        other.write_bytes(b"silent")
        path = urlsplit(register(other, "second", 1, voice=False, root=self.root)).path
        self.assertIn("microphone=()", self.request(path)[2]["Permissions-Policy"])
        self.assertIn(path.encode(), self.request("/")[1])

    def test_seek_and_head(self):
        src = self.prefix + "01.mp4"
        for spec, data in [("0-1", b"01"), ("-2", b"89"), ("8-", b"89")]:
            status, body, headers = self.request(src, Range="bytes="+spec)
            self.assertEqual((status, body), (206, data))
            self.assertEqual(headers["Content-Length"], "2")
        self.assertEqual(self.request(src, Range="bytes=10-")[0], 416)
        self.assertEqual(self.request(src, "HEAD")[:2], (200, b""))

    def test_registered_only(self):
        self.assertEqual(self.request("/", Host="other.invalid")[0], 403)
        self.assertEqual(self.request("/", "POST")[0], 501)
        for bad in ("02.mp4", "plan.json", "../review.html", "%2e%2e/secret"):
            self.assertEqual(self.request(self.prefix+bad)[0], 404)
        self.form.write_bytes(b"changed")
        self.assertEqual(self.request(self.url)[0], 409)
