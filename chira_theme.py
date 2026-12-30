"""Colour tokens + application stylesheet for the launcher (light/dark aware). From the ui-readability skill.

Only widgets with a `role` property are styled; everything else stays native Breeze."""
from chira_i18n import tr
from string import Template

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

TOKENS = {
    "light": dict(
        surface_card="#ffffff", surface_sunken="#e3e5e7", text_muted="#5b6168", text_disabled="#9aa1a8",
        border_subtle="#c3c7cb", border_strong="#757c84",
        accent="#1b6dac", accent_tint="#dbeaf6", accent_text="#0f4a78",
        primary="#1b6dac", primary_hover="#185d8f", primary_hover_border="#185d8f", primary_pressed="#124b73",
        on_primary="#ffffff", hover_tint="#e3eef8", pressed_tint="#cfe2f3",
        success="#1d7a3a", success_hover="#186a32", success_pressed="#145a2a",
        success_text="#1d7a3a", success_tint="#dff3e5",
        warning_text="#9c4f00", warning_tint="#fdf0dc",
        danger="#b8322a", danger_text="#b8322a", danger_text_on_tint="#8f2a22", danger_tint="#fbe7e5",
        badge_cpu="#5b6168", badge_gpu="#1b6dac", badge_allgpu="#7b3fa0"),
    "dark": dict(
        surface_card="#2a2e32", surface_sunken="#1a1d20", text_muted="#a9b1b9", text_disabled="#6e757c",
        border_subtle="#454a50", border_strong="#7d848c",
        accent="#5cbcf0", accent_tint="#1d3448", accent_text="#bfe3f8",
        primary="#1f78b8", primary_hover="#1f78b8", primary_hover_border="#5cbcf0", primary_pressed="#185d8f",
        on_primary="#ffffff", hover_tint="#2f3a45", pressed_tint="#1d3448",
        success="#1d7a3a", success_hover="#186a32", success_pressed="#145a2a",
        success_text="#5fcf80", success_tint="#1f3327",
        warning_text="#f5a742", warning_tint="#3a2f1c",
        danger="#b8322a", danger_text="#f2777a", danger_text_on_tint="#f2777a", danger_tint="#3a2224",
        badge_cpu="#5b6168", badge_gpu="#1b6dac", badge_allgpu="#7b3fa0"),
}

COLOR_KEYS = ("window", "accent", "launch", "tint", "text", "panel", "border")

SURFACE_MAX_SAT = 0.20     # window / panel / border: tinted neutrals, so the accent is the only strong colour
MUTE = [True]              # off in the Classic (v0.1) look: colours exactly as picked


def mute(colour, max_sat=SURFACE_MAX_SAT):
    """Same hue and lightness, saturation at most max_sat (HSL)."""
    c = QColor(colour)
    h, s, l, a = c.getHslF()
    if s <= max_sat:
        return c.name()
    return QColor.fromHslF(max(h, 0.0), max_sat, l, a).name()


def ladder(window, step):
    """window's hue and (muted) saturation, lightness + step (0..1); lighter steps for dark themes, darker
    for light ones."""
    c = QColor(mute(window))
    h, s, l, a = c.getHslF()
    l = min(1.0, l + step) if l < 0.5 else max(0.0, l - step)
    return QColor.fromHslF(max(h, 0.0), s, l, a).name()


def _ladder_preset(colors):
    """Preset surfaces as a lightness ladder at the window's hue: lists/fields one step up, borders well up."""
    if "window" not in colors:
        return colors
    out = dict(colors)
    out["window"] = mute(colors["window"])
    light = QColor(out["window"]).lightnessF() >= 0.5
    if not light:                     # dark: keep the window deep, so the accent reads on the lighter panels
        h, s, l, a = QColor(out["window"]).getHslF()
        out["window"] = QColor.fromHslF(max(h, 0.0), s, min(l, 0.12), a).name()
    out["panel"] = "#FFFFFF" if light else ladder(out["window"], 0.04)
    out["border"] = ladder(out["window"], 0.13 if light else 0.17)
    return {k: v.upper() if k in ("window", "panel", "border") else v for k, v in out.items()}

# Preset looks (first-run setup and Theme → Preset). Only colours: the background image, opacity and font
# settings are kept. Every pair is checked in tests: text 7:1 on window and panel, accent 3:1 on window and
# panel, and the selection text 4.5:1 on the accent.
THEME_PRESETS = [
    {"id": "system", "name": tr("System"), "note": tr("Follow your desktop's colours"), "colors": {}},
    {"id": "cherry", "name": tr("Cherry"), "note": tr("Dark cherry, cherry red"),
     "colors": {"window": "#3A1620", "text": "#F3ECEF", "panel": "#260D14", "border": "#6E3445",
                "accent": "#D42A54"}},
    {"id": "wine", "name": tr("Wine"), "note": tr("Deep wine, rose"),
     "colors": {"window": "#1F0B16", "text": "#F7E9EF", "panel": "#140610", "border": "#4E2A3C",
                "accent": "#F0607F"}},
    {"id": "midnight", "name": tr("Midnight"), "note": tr("Ink blue, light blue"),
     "colors": {"window": "#141A28", "text": "#E6ECF7", "panel": "#0E1320", "border": "#34405C",
                "accent": "#7DB8F0"}},
    {"id": "pine", "name": tr("Pine"), "note": tr("Night forest, green"),
     "colors": {"window": "#12211C", "text": "#E5F0EA", "panel": "#0C1814", "border": "#2F5046",
                "accent": "#4FC08D"}},
    {"id": "graphite", "name": tr("Graphite"), "note": tr("Warm grey, amber"),
     "colors": {"window": "#222021", "text": "#EFEDEA", "panel": "#191718", "border": "#4A4647",
                "accent": "#E8883A"}},
    {"id": "cream", "name": tr("Cream"), "note": tr("Light: warm paper, cherry red"),
     "colors": {"window": "#FBF2EE", "text": "#2A1E22", "panel": "#FFFFFF", "border": "#D9C3BF",
                "accent": "#C2183C"}},
]


def preset_theme(preset_id):
    """The colour part of a theme for a preset id (unknown id = System), ready to merge into a theme."""
    preset = next((p for p in THEME_PRESETS if p["id"] == preset_id), THEME_PRESETS[0])
    colors = preset["colors"]
    out = {"colors_enabled": bool(colors)}
    for key in COLOR_KEYS:
        out["color_" + key] = colors.get(key, "")
    return out


QSS = Template("""
/* ---------- surfaces ---------- */
QFrame[role="card"]  { background: $surface_card; border: 1px solid $border_subtle; border-radius: 8px; }
QFrame[role="card"][state="current"]          { background: $accent_tint; border: 1px solid $accent; }
QFrame[role="card"][state="selected"]         { border: 2px solid $accent; }
QFrame[role="card"][state="current selected"] { background: $accent_tint; border: 2px solid $accent; }
QFrame[role="card"][state="warning"]          { background: $warning_tint; border: 1px solid $warning_text; }
QFrame[role="panel"] { background: $surface_sunken; border: 1px solid $border_subtle; border-radius: 8px; }
QGroupBox { background: $surface_card; border: 1px solid $border_subtle; border-radius: 8px;
            margin-top: 14px; padding: 12px 8px 8px 8px; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 10px; padding: 0 4px; }
QPlainTextEdit[role="log"] { background: $surface_sunken; border: 1px solid $border_subtle; border-radius: 6px; }

/* ---------- text ---------- */
QLabel[role="title"]   { font-size: ${fs_title}pt; font-weight: 600; }
QLabel[role="section"] { font-size: ${fs_section}pt; font-weight: 600; }
QLabel[role="cardtitle"] { font-size: ${fs_card}pt; font-weight: 700; }
QLabel[role="muted"]   { color: $text_muted; }
QLabel[role="hint"]    { color: $text_muted; font-size: ${fs_hint}pt; }
QLabel[role="rating"]  { color: $warning_text; letter-spacing: 1px; }
QLabel[role="kbd"]     { background: $surface_sunken; border: 1px solid $border_strong; border-radius: 4px;
                         padding: 1px 6px; font-weight: 600; }
QLabel[role="badge"]   { color: #ffffff; border-radius: 4px; padding: 1px 6px;
                         font-size: ${fs_hint}pt; font-weight: 600; }
QLabel[role="badge"][kind="cpu"]    { background: $badge_cpu; }
QLabel[role="badge"][kind="gpu"]    { background: $badge_gpu; }
QLabel[role="badge"][kind="allgpu"] { background: $badge_allgpu; }
QLabel[role="chip"] { border-radius: 4px; padding: 1px 6px; font-size: ${fs_hint}pt; font-weight: 600;
                      background: $surface_sunken; color: $text_muted; }
QLabel[role="chip"][kind="success"] { background: $success_tint; color: $success_text; }
QLabel[role="chip"][kind="warning"] { background: $warning_tint; color: $warning_text; }
QLabel[role="chip"][kind="accent"]  { background: $accent_tint;  color: $accent_text; }
QLabel[role="message"] { border-radius: 6px; padding: 8px 12px; background: $accent_tint; color: $accent_text;
                         border-left: 4px solid $accent; }
QLabel[role="message"][kind="warning"] { background: $warning_tint; color: $text; border-left-color: $warning_text; }
QLabel[role="message"][kind="error"]   { background: $danger_tint; color: $danger_text_on_tint;
                                         border-left-color: $danger; }

/* ---------- help bar ---------- */
QLabel[role="helpbar"] { background: $surface_sunken; border: none; border-top: 1px solid $border_subtle;
                         padding: 8px 12px; color: $text; }
QLabel[role="helpbar"][state="idle"]  { color: $text_muted; }
QLabel[role="helpbar"][state="error"] { background: $danger_tint; color: $danger_text_on_tint;
                                        border-top: 2px solid $danger; }

/* ---------- buttons (only widgets with a role; the rest stay native Breeze) ---------- */
QPushButton[role] { min-height: 30px; padding: 3px 14px; border-radius: 6px;
                    border: 1px solid $border_strong; background: $surface_card; color: $text; }
QPushButton[role]:hover   { background: $hover_tint; border-color: $accent; }
QPushButton[role]:pressed { background: $pressed_tint; }

QPushButton[role="primary"]         { background: $primary; border-color: $primary; color: $on_primary; font-weight: 600; }
QPushButton[role="primary"]:hover   { background: $primary_hover; border-color: $primary_hover_border; }
QPushButton[role="primary"]:pressed { background: $primary_pressed; border-color: $primary_pressed; }

QPushButton[role="download"]         { background: $success; border-color: $success; color: $on_primary; font-weight: 600; }
QPushButton[role="download"]:hover   { background: $success_hover; border-color: $success_hover; }
QPushButton[role="download"]:pressed { background: $success_pressed; border-color: $success_pressed; }

QPushButton[role="danger"]         { background: transparent; border-color: $danger; color: $danger_text; }
QPushButton[role="danger"]:hover   { background: $danger_tint; color: $danger_text_on_tint; }
QPushButton[role="danger"]:pressed { background: $danger_tint; border-width: 2px; padding: 2px 13px; }

QPushButton[role="quiet"]         { background: transparent; border-color: transparent; color: $accent_label; }
QPushButton[role="quiet"]:hover   { background: $hover_tint; border-color: transparent; }
QPushButton[role="quiet"]:pressed { background: $pressed_tint; }

/* segmented choosers: pos = first | mid | last | only */
QPushButton[role="segment"]               { border-radius: 0; padding: 3px 14px; }
QPushButton[role="segment"][pos="first"]  { border-top-left-radius: 6px; border-bottom-left-radius: 6px; }
QPushButton[role="segment"][pos="last"]   { border-top-right-radius: 6px; border-bottom-right-radius: 6px;
                                            border-left: 0; }
QPushButton[role="segment"][pos="mid"]    { border-left: 0; }
QPushButton[role="segment"][pos="only"]   { border-radius: 6px; }
QPushButton[role="segment"]:checked       { background: $primary; border-color: $primary; color: $on_primary;
                                            font-weight: 600; }
QPushButton[role="segment"]:checked:hover { background: $primary_hover; border-color: $primary_hover_border; }

/* launcher: green Play button (launcher convention), Diagnose needing attention */
QPushButton[role="launch"]         { background: $success; border-color: $success; color: $on_primary;
                                     font-weight: 600; font-size: ${fs_section}pt; }
QPushButton[role="launch"]:hover   { background: $success_hover; border-color: $success_hover; }
QPushButton[role="launch"]:pressed { background: $success_pressed; border-color: $success_pressed; }
QPushButton[role="attention"]       { background: $warning_tint; border-color: $warning_text; color: $warning_text;
                                      font-weight: 600; }
QPushButton[role="attention"]:hover { background: $warning_tint; border-width: 2px; padding: 2px 13px; }

/* panels (Tools, Settings, Saves & tools) and their small uppercase headings */
QLabel[role="kicker"] { color: $text_muted; padding: 2px 2px 4px 2px; font-size: ${fs_hint}pt; font-weight: 600; }
QListWidget#sectionIndex { background: transparent; border: none; padding: 4px; }
QListWidget#sectionIndex::item { padding: 6px 10px; border-radius: 8px; color: $text_muted; }
QListWidget#sectionIndex::item:hover { background: $hover_tint; color: $text; }
QListWidget#sectionIndex::item:selected { background: $primary; color: $on_primary; }

/* status text: kind = info | ok | warn | bad | accent */
QLabel[role="status"]              { color: $text_muted; }
QLabel[role="status"][kind="ok"]   { color: $success_text; }
QLabel[role="status"][kind="warn"] { color: $warning_text; }
QLabel[role="status"][kind="bad"]  { color: $danger_text; font-weight: 600; }
QLabel[role="status"][kind="accent"] { color: $accent_label; font-weight: 600; }

/* focus: after hover so it wins; filled buttons get a ring in the text colour (contrasts with the fill) */
QPushButton[role]:focus                    { border: 2px solid $accent; padding: 2px 13px; }
QPushButton[role="primary"]:focus,
QPushButton[role="download"]:focus,
QPushButton[role="launch"]:focus,
QPushButton[role="segment"]:checked:focus  { border: 2px solid $on_primary; }

/* disabled last so it always wins */
QPushButton[role]:disabled { background: $surface_window; border: 1px solid $border_subtle;
                             color: $text_disabled; font-weight: 400; }
""")


# User colour overrides (launcher Theme editor): "window", "accent", "launch", and the minor colours "text",
# "panel" (lists, fields, cards), "border" -> "#rrggbb".
OVERRIDES = {}
_system_palette = [None]


def _mix(a, b, t):
    """Colour t of the way from a to b."""
    a, b = QColor(a), QColor(b)
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t)).name()


def _window_palette(base, window, text=None, panel=None, accent=None):
    """A full palette built around one window colour. Text is white or black, whichever reads better, unless
    `text` is given; `panel` is the colour of lists, text fields and buttons; `accent` is the selection colour."""
    win = QColor(window)
    dark = win.lightness() < 128
    text = QColor(text or ("#eef1f4" if dark else "#1b1e21"))
    pal = QPalette(base)
    pal.setColor(QPalette.Window, win)
    pal.setColor(QPalette.WindowText, text)
    if panel:
        pal.setColor(QPalette.Base, QColor(panel))
        pal.setColor(QPalette.AlternateBase, QColor(_mix(panel, win.name(), 0.4)))
        pal.setColor(QPalette.Button, QColor(_mix(panel, text.name(), 0.1)))
    else:
        pal.setColor(QPalette.Base, QColor(_mix(win, "#000000" if dark else "#ffffff", 0.35)))
        pal.setColor(QPalette.AlternateBase, QColor(_mix(win, "#000000" if dark else "#ffffff", 0.2)))
        pal.setColor(QPalette.Button, QColor(_mix(win, "#ffffff" if dark else "#000000", 0.08)))
    if accent:      # Fusion's own selection / link colour is the system blue otherwise
        pal.setColor(QPalette.Highlight, QColor(accent))
        pal.setColor(QPalette.HighlightedText, QColor(_readable_on(accent)))
        link = QColor(_as_text(accent, text, win, pal.color(QPalette.Base)))   # in labels and text views (default: dark blue)
        pal.setColor(QPalette.Link, link)
        pal.setColor(QPalette.LinkVisited, link)
    pal.setColor(QPalette.Text, text)
    pal.setColor(QPalette.ButtonText, text)
    pal.setColor(QPalette.ToolTipBase, win)
    pal.setColor(QPalette.ToolTipText, text)
    pal.setColor(QPalette.BrightText, QColor("#ffffff"))
    muted = QColor(_mix(text, win, 0.45))
    pal.setColor(QPalette.PlaceholderText, muted)
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, muted)
    for role, value in ((QPalette.Light, 0.25), (QPalette.Midlight, 0.15), (QPalette.Mid, -0.2),
                        (QPalette.Dark, -0.35), (QPalette.Shadow, -0.6)):
        pal.setColor(role, QColor(_mix(win, "#ffffff" if value > 0 else "#000000", abs(value))))
    return pal


def contrast(a, b):
    """WCAG contrast of two colours, 1 to 21; text needs 4.5."""
    def lum(c):
        c = QColor(c)
        return sum(w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
                   for w, v in zip((0.2126, 0.7152, 0.0722), (c.redF(), c.greenF(), c.blueF())))
    low, high = sorted((lum(a), lum(b)))
    return (high + 0.05) / (low + 0.05)


def _readable_on(background):
    """White or near-black text, whichever has more contrast on `background`."""
    return "#ffffff" if contrast("#ffffff", background) >= contrast("#111111", background) else "#111111"


def _as_text(accent, text, *backgrounds):
    """The accent for words: moved towards the text colour until it reads on every one of these backgrounds."""
    for step in range(11):
        c = _mix(accent, text, step / 10)
        if all(contrast(c, b) >= 4.6 for b in backgrounds):
            break
    return c


def _set_indicator_palette(app, pal, plain=False):
    """Fusion fills a check box / radio button with Base and outlines it a shade darker than the window:
    on a dark window colour both are near black and an unticked box disappears. Give these two classes a
    Base clearly lighter than the window (text fields and lists keep theirs). plain: back to `pal`."""
    ind = QPalette(pal)
    if not plain and pal.color(QPalette.Window).lightness() < 128:
        win, text = pal.color(QPalette.Window), pal.color(QPalette.WindowText)
        ind.setColor(QPalette.Base, QColor(_mix(win, text, 0.22)))
    for cls in ("QCheckBox", "QRadioButton"):
        app.setPalette(ind, cls)


def set_overrides(colors, app=None):
    """Apply (or clear, with {}) the user's window / accent / launch-button / text / panel / border colours."""
    app = app or QApplication.instance()
    colors = {k: v for k, v in (colors or {}).items() if v}
    for key in ("window", "panel", "border"):            # surfaces are tinted neutrals (not in Classic)
        if key in colors and MUTE[0]:
            colors[key] = mute(colors[key])
    if colors == OVERRIDES:
        return
    had_window = "window" in OVERRIDES
    if "window" in colors and not had_window:
        _system_palette[0] = QPalette(app.palette())     # remember the system palette to go back to
    OVERRIDES.clear()
    OVERRIDES.update(colors)
    # Only touch the app palette for a window colour, so KDE's live light/dark switch keeps working.
    if "window" in colors:
        pal = _window_palette(_system_palette[0], colors["window"], colors.get("text"), colors.get("panel"),
                              colors.get("accent"))
        app.setPalette(pal)
        _set_indicator_palette(app, pal)
    elif had_window and _system_palette[0] is not None:
        app.setPalette(_system_palette[0])
        _set_indicator_palette(app, _system_palette[0], plain=True)
    _last[0] = None
    apply(app)


for _p in THEME_PRESETS:
    _p["colors"] = _ladder_preset(_p["colors"])


def is_dark(pal=None):
    pal = pal or QApplication.palette()
    return pal.color(QPalette.Window).lightness() < 128   # works on every Qt 6; colorScheme() can be Unknown


def tokens():
    """The token set for the current palette; surfaces/text from the palette, semantic colours fixed."""
    pal = QApplication.palette()
    t = dict(TOKENS["dark" if is_dark(pal) else "light"])
    t["surface_window"] = pal.color(QPalette.Window).name()
    t["text"] = pal.color(QPalette.WindowText).name()
    if not is_dark(pal):
        t["surface_card"] = pal.color(QPalette.Base).name()
    if OVERRIDES.get("text"):
        t["text_muted"] = _mix(t["text"], t["surface_window"], 0.35)
        t["text_disabled"] = _mix(t["text"], t["surface_window"], 0.6)
    if OVERRIDES.get("panel"):
        t["surface_card"] = OVERRIDES["panel"]
        t["surface_sunken"] = _mix(t["surface_window"], OVERRIDES["panel"], 0.5)
    if OVERRIDES.get("border"):
        t["border_subtle"] = OVERRIDES["border"]
        t["border_strong"] = _mix(OVERRIDES["border"], t["text"], 0.4)
    accent = OVERRIDES.get("accent")
    if accent:
        a = QColor(accent)
        t.update(accent=accent, primary=accent, primary_hover=a.darker(115).name(),
                 primary_hover_border=a.lighter(130).name(), primary_pressed=a.darker(135).name(),
                 accent_tint=_mix(t["surface_window"], accent, 0.22), accent_text=_mix(accent, t["text"], 0.45),
                 hover_tint=_mix(t["surface_window"], accent, 0.14), pressed_tint=_mix(t["surface_window"], accent, 0.22),
                 on_primary=_readable_on(accent))
    t["accent_label"] = _as_text(t["accent"], t["text"], t["surface_window"], t["surface_card"], pal.color(QPalette.Base))
    launch = OVERRIDES.get("launch")
    if launch:
        c = QColor(launch)
        t.update(success=launch, success_hover=c.darker(115).name(), success_pressed=c.darker(135).name())
    base = QApplication.font().pointSizeF() if QApplication.font().pointSizeF() > 0 else 10.0
    t.update(fs_title="%.1f" % (base * 1.6), fs_section="%.1f" % (base * 1.2),
             fs_card="%.1f" % (base * 1.3), fs_hint="%.1f" % max(9.0, base - 1))
    return t


def color(name):
    """A token for inline rich text, e.g. "<span style='color:%s'>" % theme.color("danger_text")."""
    return tokens()[name]


_last = [None]


def apply(app=None):
    """Set the application stylesheet; skipped when nothing changed (a palette-change event can come back while the
    stylesheet is being set)."""
    app = app or QApplication.instance()
    import chira_styles
    t = tokens()
    qss = QSS.substitute(t) + chira_styles.style_qss(t)
    if qss == _last[0]:
        return
    _last[0] = qss
    app.setStyleSheet(qss)


def set_style(key, app=None):
    """UI style prototype (chira_styles): classic | tactile | clay | glass | console."""
    import chira_styles
    MUTE[0] = key != "classic"
    if chira_styles.set_style(key):
        apply(app)


def set_role(w, role=None, **props):
    """Give a widget a style role (and e.g. kind=, state=, pos=); re-polish so the QSS applies at once."""
    if role is not None:
        w.setProperty("role", role)
    for k, v in props.items():
        w.setProperty(k, v)
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()
    return w


def segment_row(buttons):
    """Mark buttons of one segmented chooser: role=segment and pos=first/mid/last/only; ✓ on the checked one."""
    n = len(buttons)
    for i, b in enumerate(buttons):
        pos = "only" if n == 1 else "first" if i == 0 else "last" if i == n - 1 else "mid"
        label = b.text().removeprefix("✓ ")
        b.setText(("✓ " + label) if b.isChecked() else label)
        b.toggled.connect(lambda on, b=b, label=label: b.setText(("✓ " + label) if on else label))
        set_role(b, "segment", pos=pos)
        # the checked state is bold and has "✓ ": reserve that width so the label never gets clipped
        f = b.font()
        f.setWeight(QFont.DemiBold)
        b.setMinimumWidth(max(b.minimumWidth(), QFontMetrics(f).horizontalAdvance("✓ " + label) + 34))
    return buttons


class _Follow(QObject):
    """Re-apply the stylesheet when the user switches light/dark (KDE changes the palette live)."""

    def eventFilter(self, obj, ev):
        if obj is QApplication.instance() and ev.type() == QEvent.ApplicationPaletteChange:
            apply()
        return False


def install(app):
    apply(app)
    app._theme_follow = _Follow(app)
    app.installEventFilter(app._theme_follow)
    hints = QGuiApplication.styleHints()
    if hasattr(hints, "colorSchemeChanged"):          # Qt >= 6.5
        hints.colorSchemeChanged.connect(lambda _s: apply(app))
