"""Send anonymously: what goes over the wire (a local server stands in for the Worker)."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from _env import HOME  # noqa: F401
import chira_update as update


class Handler(BaseHTTPRequestHandler):
    status, got, size = 201, [], 0

    def do_POST(self):
        Handler.size = int(self.headers["Content-Length"])
        Handler.got.append(json.loads(self.rfile.read(Handler.size)))
        self.send_response(Handler.status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


class Send(unittest.TestCase):

    def setUp(self):
        Handler.status, Handler.got = 201, []
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        patch = mock.patch.object(update, "REPORT_URL", f"http://127.0.0.1:{server.server_port}")
        patch.start()
        self.addCleanup(patch.stop)

    def test_only_the_text_contact_and_version(self):
        update.send_report("it broke", "me")
        self.assertEqual(Handler.got, [{"text": "it broke", "contact": "me", "version": update.APP_VERSION}])

    def test_other_alphabets_are_not_blown_up_on_the_wire(self):
        update.send_report("ж" * 12000, "")
        self.assertLess(Handler.size, 25000)

    def test_too_many(self):
        Handler.status = 429
        with self.assertRaisesRegex(RuntimeError, "Too many"):
            update.send_report("x", "")

    def test_server_error(self):
        Handler.status = 502
        with self.assertRaisesRegex(RuntimeError, "502"):
            update.send_report("x", "")


if __name__ == "__main__":
    unittest.main()
