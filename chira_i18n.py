"""The interface language. tr() gives a text in it, and the English text itself without a translation.

The translation is loaded when this module is imported, so texts set up at import time are translated too; a
change of language shows at the next start. Translations are Qt .qm files named chira_<code>.qm, in the app's
translations folder or in ~/.config/chira/translations (see translations/README.md).
"""
import json
from pathlib import Path

from PySide6.QtCore import QDate, QLibraryInfo, QLocale, QTranslator

from chira_settings import CONFIG_DIR

# code: (its own name, its English name, the code Google Translate knows it by)
LANGUAGES = {
    "en": ("English", "English", "en"), "es": ("Español", "Spanish", "es"),
    "pt_BR": ("Português (Brasil)", "Brazilian Portuguese", "pt"), "fr": ("Français", "French", "fr"),
    "de": ("Deutsch", "German", "de"), "it": ("Italiano", "Italian", "it"), "pl": ("Polski", "Polish", "pl"),
    "ru": ("Русский", "Russian", "ru"), "tr": ("Türkçe", "Turkish", "tr"), "ja": ("日本語", "Japanese", "ja"),
    "ko": ("한국어", "Korean", "ko"), "zh_CN": ("简体中文", "Simplified Chinese", "zh-CN"),
    "zh_TW": ("繁體中文", "Traditional Chinese", "zh-TW"),
}
FLAGS = {"en": "🇬🇧", "es": "🇪🇸", "pt_BR": "🇧🇷", "fr": "🇫🇷", "de": "🇩🇪", "it": "🇮🇹", "pl": "🇵🇱", "ru": "🇷🇺",
         "tr": "🇹🇷", "ja": "🇯🇵", "ko": "🇰🇷", "zh_CN": "🇨🇳", "zh_TW": "🇹🇼"}


def reply_language():
    """The line that asks an AI to answer in the interface's language (nothing for English)."""
    if shown == "en":
        return ""
    return (f"\nWrite the whole answer in {LANGUAGES[shown][1]}, headings included. Keep launch options, file names, "
            "commands and links exactly as they are.\n")


def label(code):
    """A language as the pickers show it: its flag and its own name."""
    return f"{FLAGS[code]}  {LANGUAGES[code][0]}"


FOLDERS = (CONFIG_DIR / "translations", Path(__file__).resolve().parent / "translations")


def _ui():
    for name in ("profiles-v2.json", "profiles-v2.json.bak"):      # the launcher recovers from the .bak too
        try:
            return dict(json.loads((CONFIG_DIR / name).read_text(encoding="utf-8")).get("ui") or {})
        except (OSError, ValueError, AttributeError, TypeError):
            pass
    return {}


def closest(locale):
    """The known language closest to a locale name like "es_AR"."""
    if locale in LANGUAGES:
        return locale
    base, _, region = locale.partition("_")
    if base == "zh":
        return "zh_TW" if region in ("TW", "HK", "MO") else "zh_CN"
    return next((code for code in LANGUAGES if code.split("_")[0] == base), "en")


def system_language():
    return closest(QLocale.system().name())


def language():
    """The language asked for: the chosen one, else the system's."""
    return _ui().get("language") or system_language()


def _file(code):
    return next((folder / f"chira_{code}.qm" for folder in FOLDERS if (folder / f"chira_{code}.qm").is_file()), None)


def available():
    """Codes the interface can be shown in."""
    return ["en"] + [code for code in LANGUAGES if code != "en" and _file(code)]


def content_language(ui):
    """What game names and descriptions are translated into: the picked one, else the interface's."""
    code = ui.get("translate_to")
    return code if code in LANGUAGES else shown


_translator = QTranslator()
shown = "en"                  # the language the interface is really in
if _file(language()) and _translator.load(str(_file(language()))):
    shown = language()


def QT_TR_NOOP(text):
    """Marks a text for the translators that is translated later, with tr(), where it is shown."""
    return text


def tr(text):
    return _translator.translate("", text) or text


def date_format(date, pattern):
    """A date with day and month names in the interface's language. pattern is Qt's ("ddd dd MMM")."""
    return QLocale(shown).toString(QDate(date.year, date.month, date.day), pattern)


def install(app):
    """Translate Qt's own texts too (the OK and Cancel of its dialogs)."""
    global _qt
    _qt = QTranslator(app)
    if shown != "en" and _qt.load(f"qtbase_{shown}", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(_qt)
