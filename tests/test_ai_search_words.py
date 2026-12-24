"""AI search words: what is sent to the helper and what is kept of its answer (the helper is faked)."""
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from _env import HOME  # noqa: F401  (sets HOME first)
import chira_common as common


def run(answer, titles):
    done = SimpleNamespace(stdout=answer)
    with mock.patch.object(common.subprocess, "run", return_value=done) as called, \
            mock.patch.object(common.ocsetup, "run_flags", return_value=[]):
        return common.ai_search_words("opencode", "model", titles), called.call_args[0][0][-1]


class SearchWords(unittest.TestCase):

    def test_the_answer_is_read_as_utf8_whatever_the_system_uses(self):
        with mock.patch.object(common.subprocess, "run", return_value=SimpleNamespace(stdout='{"1": ["a"]}')) as called, \
                mock.patch.object(common.ocsetup, "run_flags", return_value=[]):
            common._ai_json("opencode", "model", "t", "p", [{"id": "1"}], 5)
        self.assertEqual(called.call_args[1]["encoding"], "utf-8")

    def test_only_titles_are_sent(self):
        _, prompt = run('{"1": ["sr"]}', [{"id": 1, "titles": ["Stardew Ridge"]}])
        self.assertEqual(json.loads(prompt[prompt.index("["):]), [{"id": 1, "titles": ["Stardew Ridge"]}])

    def test_the_answer_is_cleaned(self):
        answer = ('Here you go:\n{"1": ["SR", " farming ", "farming", 5, "' + "x" * 60 + '"], '
                  '"2": "rpg", "9": ["unknown id"]}')
        words, _ = run(answer, [{"id": 1, "titles": ["A"]}, {"id": 2, "titles": ["B"]}])
        self.assertEqual(words, {"1": ["SR", "farming"]})

    def test_a_timeout_says_so_without_repeating_the_command(self):
        with mock.patch.object(common.subprocess, "run",
                               side_effect=common.subprocess.TimeoutExpired(["opencode", "titles"], 300)), \
                mock.patch.object(common.ocsetup, "run_flags", return_value=[]), \
                self.assertRaises(RuntimeError) as raised:
            common.ai_search_words("opencode", "model", [{"id": 1, "titles": ["A"]}])
        self.assertEqual(str(raised.exception), "no answer after 300 s")

    def test_no_json_is_an_error(self):
        with self.assertRaises(RuntimeError):
            run("Free usage limit reached", [{"id": 1, "titles": ["A"]}])


if __name__ == "__main__":
    unittest.main()
