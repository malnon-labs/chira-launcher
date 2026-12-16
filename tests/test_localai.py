"""Ask AI with a model in the user's Ollama (a local server stands in for Ollama and for the search)."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from _env import HOME  # noqa: F401
import chira_localai as local

RESULTS = ("Title: RTP guide | URL: https://example.org/rtp | Highlights:\nInstall the RTP.\n\n---\n\n"
           "Title: Wine [forum] | URL: https://example.org/wine | Highlights:\nCopy the DLL.")


class Handler(BaseHTTPRequestHandler):
    got, reply, status = [], b"", [200]

    def answer(self):
        status = Handler.status.pop(0) if len(Handler.status) > 1 else Handler.status[0]
        self.send_response(status)
        self.send_header("Content-Length", str(len(Handler.reply)))
        self.end_headers()
        self.wfile.write(Handler.reply)

    def do_GET(self):
        self.answer()

    def do_POST(self):
        Handler.got.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.answer()

    def log_message(self, *a):
        pass


class Local(unittest.TestCase):

    def setUp(self):
        Handler.got, Handler.reply, Handler.status = [], b"", [200]
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}"
        for name, value in (("OLLAMA", url), ("SEARCH", url + "/mcp")):
            patch = mock.patch.object(local, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_models_without_the_embedding_ones(self):
        Handler.reply = json.dumps({"models": [{"name": "gemma:2b"}, {"name": "nomic-embed-text"}]}).encode()
        self.assertEqual(local.models(), ["ollama/gemma:2b"])

    def test_ollamas_cloud_models_are_not_offered_as_local(self):
        Handler.reply = json.dumps({"models": [{"name": "gemma:2b"}, {"name": "gpt-oss:120b-cloud"}, {"name": "big:cloud"},
                                               {"name": "sneaky", "remote_host": "https://ollama.com"}]}).encode()
        self.assertEqual(local.models(), ["ollama/gemma:2b"])

    def test_no_ollama_is_an_empty_list(self):
        with mock.patch.object(local, "OLLAMA", "http://127.0.0.1:1"):
            self.assertEqual(local.models(), [])

    def test_search_reads_titles_links_and_text(self):
        payload = {"result": {"content": [{"type": "text", "text": RESULTS}]}}
        Handler.reply = ("event: message\ndata: " + json.dumps(payload) + "\n\n").encode()
        found = local.search("RGSS301.dll")
        self.assertEqual([r["url"] for r in found], ["https://example.org/rtp", "https://example.org/wine"])
        self.assertIn("Copy the DLL", found[1]["text"])
        self.assertIn("RGSS301.dll", Handler.got[0][1]["params"]["arguments"]["query"])

    def test_search_that_fails_is_an_empty_list(self):
        Handler.status = [500]
        self.assertEqual(local.search("x"), [])

    def stream(self, *parts):
        Handler.reply = "".join(json.dumps({"message": {"content": p}}) + "\n" for p in parts).encode()

    def test_the_answer_streams_and_the_model_is_unloaded(self):
        self.stream("Install ", "the RTP.")
        seen = []
        text = local.ask("ollama/gemma:2b", "why", seen.append, threading.Event())
        self.assertEqual(text, "Install the RTP.")
        self.assertEqual(seen, ["Install ", "Install the RTP."])
        path, body = Handler.got[0]
        self.assertEqual((path, body["model"], body["keep_alive"], body["think"]), ("/api/chat", "gemma:2b", 0, False))

    def test_a_model_that_refuses_the_think_switch_is_asked_without_it(self):
        self.stream("ok")
        Handler.status = [400, 200]
        self.assertEqual(local.ask("ollama/x", "why", lambda t: None, threading.Event()), "ok")
        self.assertNotIn("think", Handler.got[1][1])

    def test_cancel_stops_reading(self):
        self.stream("one", "two", "three")
        stop = threading.Event()
        self.assertEqual(local.ask("ollama/x", "why", lambda t: stop.set(), stop), "one")

    def test_an_error_from_ollama_is_raised_with_its_words(self):
        Handler.reply = json.dumps({"error": "model requires more system memory"}).encode() + b"\n"
        with self.assertRaisesRegex(RuntimeError, "more system memory"):
            local.ask("ollama/x", "why", lambda t: None, threading.Event())

    def test_prompt_holds_the_report_and_the_results(self):
        text = local.prompt("err: RGSS301.dll not found", "", [{"title": "RTP guide", "url": "https://e.org", "text": "Install the RTP."}])
        self.assertIn("RGSS301.dll not found", text)
        self.assertIn("Install the RTP.", text)

    def test_sources_are_the_search_results_and_only_web_links(self):
        text = local.sources([{"title": "A [b]", "url": "https://e.org/1", "text": ""},
                              {"title": "evil", "url": "file:///bin/sh", "text": ""}])
        self.assertIn("(https://e.org/1)", text)
        self.assertNotIn("file:", text)

    def test_a_link_the_model_writes_to_a_file_is_not_clickable(self):
        self.assertEqual(local.safe("see [here](file:///bin/sh) and [ok](https://e.org)"),
                         "see here and [ok](https://e.org)")


if __name__ == "__main__":
    unittest.main()
