"""The bundled languages: every text translated, nothing that would break a screen."""
import re
import unittest
import xml.etree.ElementTree as ET
from collections import Counter

from _env import ROOT

from chira_i18n import LANGUAGES

FOLDER = ROOT / "translations"


def messages(path):
    """{(context, source): translation} of a .ts file."""
    return {(c.findtext("name"), m.findtext("source")): m.findtext("translation") or ""
            for c in ET.parse(path).iter("context") for m in c.iter("message")}


class BundledLanguages(unittest.TestCase):
    def test_every_offered_language_is_translated_completely(self):
        template = messages(FOLDER / "chira_template.ts")
        for code in LANGUAGES:
            if code == "en":
                continue
            with self.subTest(code):
                found = messages(FOLDER / f"chira_{code}.ts")
                self.assertEqual(set(found), set(template))
                self.assertEqual([s for (_, s), t in found.items() if not t.strip()], [])

    def test_placeholders_and_tags_survive(self):
        for path in FOLDER.glob("chira_*.ts"):
            if path.stem == "chira_template":
                continue
            for (_, source), text in messages(path).items():
                with self.subTest(path.stem, source=source[:60]):
                    have = Counter(re.findall(r"\{[^{}]*\}", text))
                    need = Counter(re.findall(r"\{[^{}]*\}", source))
                    self.assertFalse(have - need, "a placeholder the program does not fill")
                    self.assertFalse(set(need - have) - {"{s}"}, "a lost placeholder")
                    self.assertEqual(Counter(re.findall(r"<[^<>]+>", text)), Counter(re.findall(r"<[^<>]+>", source)))


if __name__ == "__main__":
    unittest.main()
