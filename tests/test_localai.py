"""Ask AI with a model in the user's Ollama (a local server stands in for Ollama and for the search)."""
import json
import os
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
        Handler.reply = ("".join(json.dumps({"message": {"content": p}}) + "\n" for p in parts)
                         + '{"message": {"content": ""}, "done": true}\n').encode()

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

    def test_an_answer_cut_off_by_the_length_limit_is_not_shown_as_complete(self):
        self.stream("Delete ")
        Handler.reply = Handler.reply.replace(b'"done": true', b'"done": true, "done_reason": "length"')
        with self.assertRaisesRegex(RuntimeError, "cut off"):
            local.ask("ollama/x", "why", lambda t: None, threading.Event())

    def test_cancel_stops_reading(self):
        self.stream("one", "two", "three")
        stop = threading.Event()
        self.assertEqual(local.ask("ollama/x", "why", lambda t: stop.set(), stop), "one")

    def test_cancel_hangs_up_while_the_model_is_still_loading(self):
        """Ollama drops the request and unloads the model when the caller is gone, so that must not wait for a word."""
        asked, gone, stop = threading.Event(), threading.Event(), threading.Event()

        def loading(handler):
            asked.set()
            handler.connection.settimeout(5)
            try:
                if handler.connection.recv(1) == b"":
                    gone.set()
            except OSError:
                pass
        got = []
        with mock.patch.object(Handler, "answer", loading):
            worker = threading.Thread(daemon=True, target=lambda: got.append(
                local.ask("ollama/x", "why", lambda t: None, stop)))
            worker.start()
            self.assertTrue(asked.wait(5))
            stop.set()
            worker.join(3)
            self.assertEqual(got, [""])
            self.assertTrue(gone.wait(3))

    def test_cancel_hangs_up_when_ollama_goes_silent_after_its_first_bytes(self):
        word = b'{"message": {"content": "one"}}\n'
        for start, text in ((b"HTTP/1.1 2", ""),
                            (b"HTTP/1.1 200 OK\r\nContent-Length: 999\r\n\r\n" + word, "one"),
                            (b"HTTP/1.1 200 OK\r\nContent-Length: 999\r\n\r\n" + word + b'{"mess', "one")):
            asked, gone, stop, got = threading.Event(), threading.Event(), threading.Event(), []

            def silent(handler):
                handler.connection.sendall(start)
                asked.set()
                handler.connection.settimeout(5)
                try:
                    if handler.connection.recv(1) == b"":
                        gone.set()
                except OSError:
                    pass
            with self.subTest(start), mock.patch.object(Handler, "answer", silent):
                worker = threading.Thread(daemon=True, target=lambda: got.append(
                    local.ask("ollama/x", "why", lambda t: None, stop)))
                worker.start()
                self.assertTrue(asked.wait(5))
                worker.join(0.5)                                 # it has read what there is and waits for more
                self.assertEqual(got, [])
                stop.set()
                worker.join(3)
                self.assertEqual(got, [text])
                self.assertTrue(gone.wait(3))

    def test_an_answer_cut_off_is_an_error(self):
        word = b'{"message": {"content": "Do not "}}\n'
        for reply in (word, word + b'{"message": {"con'):
            Handler.reply = reply
            with self.assertRaisesRegex(RuntimeError, "not complete"):
                local.ask("ollama/x", "why", lambda t: None, threading.Event())

        def chunked(handler):
            handler.connection.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n%x\r\n%s\r\n"
                                       % (len(word), word))
            handler.close_connection = True
        with mock.patch.object(Handler, "answer", chunked), self.assertRaisesRegex(RuntimeError, "not complete"):
            local.ask("ollama/x", "why", lambda t: None, threading.Event())

    def test_a_proxy_is_used_for_the_web_but_not_for_ollama(self):
        Handler.reply = json.dumps({"models": [{"name": "gemma:2b"}]}).encode()
        proxy = "http://127.0.0.1:1"
        with mock.patch.dict(os.environ, {"http_proxy": proxy, "https_proxy": proxy, "no_proxy": "", "NO_PROXY": ""}), \
                mock.patch.object(local.urllib.request, "_opener", None):
            self.assertEqual(local.models(), ["ollama/gemma:2b"])
            self.assertEqual(local.search("x"), [])                      # went to the proxy, where nobody is
        self.assertEqual(Handler.got, [])

    def test_an_error_from_ollama_is_raised_with_its_words(self):
        Handler.reply = json.dumps({"error": "model requires more system memory"}).encode() + b"\n"
        with self.assertRaisesRegex(RuntimeError, "more system memory"):
            local.ask("ollama/x", "why", lambda t: None, threading.Event())

    def test_prompt_holds_the_report_and_the_results(self):
        text = local.prompt("err: RGSS301.dll not found", "", [{"title": "RTP guide", "url": "https://e.org", "text": "Install the RTP."}])
        self.assertIn("RGSS301.dll not found", text)
        self.assertIn("Install the RTP.", text)

    def test_the_prompt_forbids_the_harmful_advice_models_gave(self):
        for windows in (False, True):
            with mock.patch.object(local, "WINDOWS", windows):
                text = local.prompt("report", "", [])
            for words in ("switching off the antivirus", "deleting system or game files",
                          "downloading or renaming single DLL files"):
                self.assertIn(words, text)
            self.assertNotIn("fixed by getting that file", text)            # read as: get the DLL from somewhere

    def test_gemma_is_a_local_model_and_answers_through_its_own_engine(self):
        from chira_gemma import MODEL
        self.assertTrue(local.is_local(MODEL))
        self.assertFalse(local.is_local("opencode/chira"))
        stop, busy = threading.Event(), []

        def ask(text, on_text, given):
            busy.append(local.GEMMA_BUSY.locked())
            on_text(text)
            return given is stop and "yes"
        seen = []
        with mock.patch.object(local.gemma, "ask", ask):
            self.assertEqual(local.ask(MODEL, "why", seen.append, stop), "yes")
        self.assertEqual((seen, busy, local.GEMMA_BUSY.locked(), Handler.got), (["why"], [True], False, []))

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
