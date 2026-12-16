"""The interface language and the language names and descriptions are translated into."""
import json
import unittest
from unittest import mock

from _env import HOME  # noqa: F401  (throwaway HOME first)
import chira_covers as covers
import chira_i18n as i18n


class Language(unittest.TestCase):

    def test_without_a_translation_the_english_text_stays(self):
        self.assertEqual(i18n.tr("Play history"), "Play history")

    def test_the_system_language_picks_the_closest_one(self):
        for system, code in (("es_AR", "es"), ("pt_PT", "pt_BR"), ("zh_HK", "zh_TW"), ("zh_SG", "zh_CN"),
                             ("de_AT", "de"), ("C", "en"), ("xx_YY", "en")):
            self.assertEqual(i18n.closest(system), code, system)

    def test_the_chosen_language_beats_the_system_one(self):
        with mock.patch.object(i18n, "_ui", return_value={"language": "fr"}), \
                mock.patch.object(i18n, "system_language", return_value="es"):
            self.assertEqual(i18n.language(), "fr")

    def test_translations_go_into_the_shown_language_unless_one_is_picked(self):
        with mock.patch.object(i18n, "shown", "es"):
            self.assertEqual(i18n.content_language({}), "es")
            self.assertEqual(i18n.content_language({"translate_to": "ja"}), "ja")

    def test_an_unknown_translation_code_falls_back_to_the_shown_language(self):
        self.assertEqual(i18n.content_language({"translate_to": "es_AR"}), i18n.shown)

    def test_a_damaged_settings_file_is_read_from_its_backup(self):
        folder = i18n.CONFIG_DIR
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "profiles-v2.json").write_text("{broken")
        (folder / "profiles-v2.json.bak").write_text(json.dumps({"ui": {"language": "fr"}}))
        self.addCleanup((folder / "profiles-v2.json").unlink)
        self.addCleanup((folder / "profiles-v2.json.bak").unlink)
        self.assertEqual(i18n.language(), "fr")

    def test_an_unreadable_settings_file_means_no_choice(self):
        with mock.patch.object(i18n.Path, "read_text", return_value="{broken"):
            self.assertEqual(i18n._ui(), {})


class Translate(unittest.TestCase):

    def asked(self, language, text="ゲーム"):
        with mock.patch.object(covers, "LANGUAGE", language), \
                mock.patch.object(covers, "_json", return_value=[[["Juego"]]]) as sent:
            self.assertEqual(covers.translate(text), "Juego")
        return sent.call_args[0][0]

    def test_machine_translation_uses_the_picked_language(self):
        self.assertIn("&tl=es&", self.asked("es"))
        self.assertIn("&tl=pt&", self.asked("pt_BR"))
        self.assertIn("&tl=zh-CN&", self.asked("zh_CN"))

    def test_a_chinese_title_is_not_taken_for_japanese_leftovers(self):
        with mock.patch.object(covers, "LANGUAGE", "zh_CN"), mock.patch.object(covers, "translate", return_value="冒险"):
            self.assertEqual(covers.best_title([], ["ぼうけん"])["title"], "冒险")

    def test_chinese_and_japanese_answers_are_kept(self):
        for language, kept in (("zh_CN", True), ("ja", True), ("en", False), ("es", False)):
            with mock.patch.object(covers, "LANGUAGE", language):
                self.assertEqual(bool(covers.usable_translation("冒険")), kept, language)

    def test_the_ai_is_asked_for_titles_in_that_language(self):
        import chira_common as common
        with mock.patch.object(covers, "LANGUAGE", "es"), \
                mock.patch.object(common, "_ai_json", return_value={}) as sent:
            common.ai_translate_titles("oc", "m", [])
        self.assertIn("Spanish title", sent.call_args[0][3])
        self.assertNotIn("English title for each", sent.call_args[0][3])


if __name__ == "__main__":
    unittest.main()
