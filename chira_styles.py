"""UI style prototypes (Theme → Style). Each is extra QSS laid over chira_theme's base stylesheet, using the same
colour tokens, so presets and the user's colours still apply. "classic" adds nothing.

Every style keeps Classic's sizes (buttons 38 px, dropdowns ~25 px), so switching never grows the window.
Qt style sheets have no box-shadow: Tactile's depth is a 1 px light catch at the top, a light-to-dark face and a
2 px darker lip at the bottom; pressing swaps the lip to the top (same total height, label moves down 1 px).
"""
from string import Template

from PySide6.QtGui import QColor

STYLES = (
    ("console", "Console", "Flat rounded pills without outlines, accent fill on hover (Steam Deck-like)"),
    ("tactile", "Tactile 3D", "Raised buttons with a soft light-to-dark face; they press in when clicked"),
    ("classic", "Classic (v0.1)", "The look of v0.1.0: system tabs, thin outlines, colours as picked"),
)
STYLE_NAMES = {k: n for k, n, _ in STYLES}


def _mix(a, b, t):
    a, b = QColor(a), QColor(b)
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t)).name()


def _rgba(colour, alpha):
    c = QColor(colour)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha:.2f})"


def extra_tokens(t):
    """Lighter/darker companions of the base tokens for the 3D looks."""
    x = dict(t)
    x["card"] = t["surface_card"]
    for name, colour in (("card", t["surface_card"]), ("success", t["success"]), ("primary", t["primary"]),
                         ("danger", t["danger"])):
        x[name + "_hi"] = _mix(colour, "#ffffff", 0.32)       # 1 px light catch at the top edge
        x[name + "_top"] = _mix(colour, "#ffffff", 0.12)
        x[name + "_soft"] = _mix(colour, "#ffffff", 0.22)
        x[name + "_bot"] = _mix(colour, "#000000", 0.12)
        x[name + "_rim"] = _mix(colour, "#000000", 0.30)
        x[name + "_lip"] = _mix(colour, "#000000", 0.52)
    x["accent_fill"] = _rgba(t["accent"], 0.85)
    return x


_COMMON_FIELDS = """
QComboBox { padding: 1px 24px 1px 8px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: center right; width: 22px; border: none;
                       background: transparent; }
QComboBox::down-arrow { image: url("$arrow"); width: 10px; height: 10px; }
QComboBox, QLineEdit { border-radius: ${r_field}px; color: $text; border: 1px solid $border_strong;
                       background: $surface_sunken; }
QLineEdit { padding: 1px 6px; }
QComboBox, QLineEdit { min-height: 21px; }
QComboBox:hover, QLineEdit:hover { border-color: $accent; }
QToolButton { border-radius: ${r_field}px; padding: 2px 6px; color: $text; border: 1px solid $border_strong;
              background: $card_top; }
QToolButton:hover { border-color: $accent; background: $hover_tint; }
QToolButton:pressed, QToolButton:checked { background: $pressed_tint; border-color: $accent; }
QToolButton:disabled { color: $text_disabled; border-color: $border_subtle; background: transparent; }
QToolButton::menu-indicator { image: none; width: 0; }
QPushButton[role]::menu-indicator { image: none; width: 0; }
QTabBar::tab { border-top-left-radius: ${r_tab}px; border-top-right-radius: ${r_tab}px; padding: 4px 11px;
               margin-right: 2px; color: $text; background: $card_bot; border: 1px solid $border_subtle;
               border-bottom: none; }
QTabBar::tab:selected { background: $card_top; border-color: $border_strong; }
QTabBar::tab:hover:!selected { background: $hover_tint; }
"""


def _raised(sel, colour, text):
    """Raised face for buttons matching sel: rim, light catch, face gradient, lip; hover lifts, pressed sinks."""
    return f"""
{sel} {{ color: {text}; border: 1px solid ${colour}_rim; border-bottom: 2px solid ${colour}_lip;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 ${colour}_hi, stop:0.07 ${colour}_top,
                                stop:1 ${colour}_bot); }}
{sel}:hover {{ border-color: ${colour}_rim; border-bottom-color: ${colour}_lip;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 ${colour}_hi, stop:0.07 ${colour}_soft,
                                stop:1 ${colour}_top); }}
{sel}:pressed {{ border-top: 2px solid ${colour}_lip; border-bottom: 1px solid ${colour}_rim;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 ${colour}_bot, stop:1 ${colour}_top); }}
"""


_SUNKEN = """
QLineEdit, QPlainTextEdit, QTextEdit { border: 1px solid $card_rim; border-top: 2px solid $card_lip;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $card_bot, stop:0.12 $surface_sunken,
                                stop:1 $surface_sunken); border-radius: ${r_field}px; }
"""

QSS = {
    "classic": "",

    # Every button is raised (role buttons, plain dialog buttons, tool buttons, dropdowns, tabs); text fields
    # are sunken. Same outer sizes as Classic.
    "tactile": _COMMON_FIELDS
    + "QPushButton { border-radius: 8px; padding: 3px 14px 2px 14px; min-height: 30px; }\n"
    + _raised("QPushButton", "card", "$text")
    + _raised("QPushButton[role]", "card", "$text")
    + _raised('QPushButton[role="secondary"]', "card", "$text")
    + _raised('QPushButton[role="segment"]', "card", "$text")
    + _raised('QPushButton[role="launch"]', "success", "$on_primary")
    + _raised('QPushButton[role="primary"]', "primary", "$on_primary")
    + _raised('QPushButton[role="download"]', "success", "$on_primary")
    + _raised("QToolButton", "card", "$text")
    + _raised("QComboBox", "card", "$text")
    + _SUNKEN
    + """
QPushButton:hover, QToolButton:hover, QComboBox:hover { border-color: $accent; }
QPushButton[role="launch"]:hover, QPushButton[role="primary"]:hover, QPushButton[role="download"]:hover
    { border-color: $on_primary; }
QPushButton[role="segment"]:checked, QToolButton:checked { border-top: 2px solid $card_lip; border-bottom: 1px solid $accent;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $primary_bot, stop:1 $primary_top); color: $on_primary; }
QPushButton[role="danger"] { color: $danger_text; border: 1px solid $danger; border-bottom: 2px solid $danger_lip; }
QPushButton[role="danger"]:hover { color: $danger_text_on_tint; background: $danger_tint; }
QPushButton[role="danger"]:pressed { border-top: 2px solid $danger_lip; border-bottom: 1px solid $danger; }
QPushButton[role="attention"] { color: $warning_text; border-bottom: 2px solid $warning_text; }
QPushButton:focus { border-color: $accent; }
QPushButton:disabled, QToolButton:disabled, QComboBox:disabled { color: $text_disabled;
    border: 1px solid $border_subtle; border-bottom: 2px solid $border_subtle; background: $surface_window; }
QToolButton { padding: 2px 6px 1px 6px; }
QComboBox { padding: 1px 24px 0px 8px; }
QTabBar::tab { border: 1px solid $card_rim; border-bottom: none; color: $text;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $card_top, stop:1 $card_bot); }
QTabBar::tab:hover:!selected { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $card_soft,
                                                            stop:1 $card_top); }
QTabBar::tab:selected { border-top: 2px solid $accent; color: $text;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $card_hi, stop:0.1 $card_soft, stop:1 $card_top); }
""",

    "console": _COMMON_FIELDS + """
QDialog QPushButton { border-radius: 16px; border: none; padding: 4px 18px; min-height: 30px; background: $card_top; }
QDialog QPushButton:hover    { background: $accent_fill; color: #ffffff; }
QDialog QPushButton:pressed  { background: $accent; color: #ffffff; }
QDialog QPushButton:disabled { background: $card_bot; }
QPushButton[role] { border-radius: 16px; border: none; padding: 4px 18px; background: $card_top; }
QPushButton[role]:hover   { background: $accent_fill; color: #ffffff; }
QPushButton[role]:pressed { background: $accent; color: #ffffff; }
QPushButton[role]:focus   { border: 2px solid #ffffff; padding: 2px 16px; }
QPushButton[role="primary"] { background: $primary; color: $on_primary; }
QPushButton[role="primary"]:hover   { background: $primary_hover; color: $on_primary; }
QPushButton[role="primary"]:pressed { background: $primary_pressed; color: $on_primary; }
QPushButton[role="download"] { background: $success; color: $on_primary; }
QPushButton[role="download"]:hover { background: $success_soft; color: $on_primary; }
QPushButton[role="launch"] { border: none; background: $success; }
QPushButton[role="launch"]:hover { background: $success_soft; color: #ffffff; }
QPushButton[role="danger"] { border: none; background: $card_top; }
QPushButton[role="danger"]:hover { background: $danger; color: #ffffff; }
QPushButton[role]:disabled { border: none; background: $card_bot; }
QComboBox, QLineEdit { border: none; background: $card_top; }
QLineEdit, QComboBox { min-height: 26px; border-radius: 14px; }
QLineEdit { padding: 1px 12px; }
QComboBox { padding: 1px 26px 1px 12px; }
QComboBox::drop-down { width: 26px; }
QToolButton { border: none; min-height: 24px; border-radius: 14px; padding: 2px 10px; }
QTabBar::tab { border-radius: 12px; margin: 2px; border: none; background: transparent; padding: 4px 14px; min-height: 18px; }
QTabBar::tab:selected { background: $accent_fill; color: #ffffff; }
""",
}

RADII = {"classic": (6, 6), "tactile": (7, 7), "console": (13, 13)}

DEFAULT = "console"
CURRENT = ["classic"]


def arrow_file(colour):
    """A small ▾ in the text colour (Qt style sheets need an image file for a styled dropdown arrow)."""
    from chira_settings import CACHE_DIR
    path = CACHE_DIR / "ui" / f"arrow-{QColor(colour).name()[1:]}.svg"
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" viewBox="0 0 10 10">'
                        f'<path d="M1 3 L5 7 L9 3" fill="none" stroke="{QColor(colour).name()}" '
                        'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    return path.as_posix()


def set_style(key):
    """Returns True when the style changed (the caller re-applies the stylesheet). An unknown key (e.g. the
    removed "clay" or "glass") falls back to the default (Console)."""
    key = key if key in QSS else DEFAULT       # a removed style (Clay, Liquid glass) -> the default
    if key == CURRENT[0]:
        return False
    CURRENT[0] = key
    return True


# Every style: two clearly different tab levels. The main tabs (Game · Library · …) are quiet text with an
# accent pill on the open one; tabs inside a page (#pageTabs: Overview · Launch settings · …) are underlined.
# The selector with the object name outranks each style's plain QTabBar::tab rules.
ALWAYS = """
QTabWidget#mainTabs > QTabBar::tab { background: transparent; border: none; border-radius: 10px; color: $text_muted;
    padding: 5px 14px; margin: 2px 2px 4px 0px; }
QTabWidget#mainTabs > QTabBar::tab:hover:!selected { background: $hover_tint; color: $text; }
QTabWidget#mainTabs > QTabBar::tab:selected { background: $primary; color: $on_primary; font-weight: 600; }
QTabWidget#pageTabs > QTabBar::tab { background: transparent; border: none; border-radius: 0px;
    border-bottom: 2px solid transparent; color: $text_muted; padding: 5px 12px 4px 12px; margin: 0px 4px 0px 0px; }
QTabWidget#pageTabs > QTabBar::tab:hover:!selected { color: $text; border-bottom-color: $border_subtle; }
QTabWidget#pageTabs > QTabBar::tab:selected { color: $text; border-bottom-color: $accent; font-weight: 600; }
"""

# Tactile: the open main tab is a raised accent key; tool buttons are flat until hovered (a calm toolbar).
EXTRA = {
    "tactile": """
QTabWidget#mainTabs > QTabBar::tab:selected { border: 1px solid $primary_rim; border-bottom: 2px solid $primary_lip;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $primary_hi, stop:0.08 $primary_top,
                                stop:1 $primary_bot); padding: 4px 13px 3px 13px; }
QListWidget#sectionIndex::item:selected { border: 1px solid $primary_rim; border-bottom: 2px solid $primary_lip;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $primary_hi, stop:0.08 $primary_top,
                                stop:1 $primary_bot); padding: 5px 9px 4px 9px; }
QToolButton { background: transparent; border: 1px solid transparent; border-bottom: 2px solid transparent; }
""" + _raised("QToolButton[role]", "card", "$text"),
}


def style_qss(tokens):
    key = CURRENT[0]
    if key == "classic":                  # v0.1.0: nothing on top of the base stylesheet
        return ""
    t = extra_tokens(tokens)
    t["r_field"], t["r_tab"] = RADII[key]
    t["arrow"] = arrow_file(t["text"])
    return Template(QSS[key] + ALWAYS + EXTRA.get(key, "")).substitute(t)
