"""Action icons: one bundled outline set (Lucide, ISC licence, icons/), drawn in the colour of the text next to
them, so they follow every theme, style and the disabled state without extra files.

Rules (from common icon-in-UI guidance): an icon goes with a text label, not instead of it (icon-only only for
tiny well-known toolbar controls, and those keep a tooltip); one set, one stroke, one size; no emoji (they render
with whatever colour-emoji font the distro has, ignore the theme colour and look different everywhere).
Dialog answers (OK, Cancel, Close, Back, Next, Not now) get no icon.
"""
import sys
from pathlib import Path

import shiboken6
from PySide6.QtCore import QByteArray, QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QIconEngine, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

try:                                     # a stripped PySide6 without QtSvg: no icons, the app still starts
    from PySide6.QtSvg import QSvgRenderer
except ImportError:
    QSvgRenderer = None

ICON_DIR = (Path(sys._MEIPASS) if hasattr(sys, "_MEIPASS") else Path(__file__).resolve().parent) / "icons"
FILLED = {"play", "square", "star"}      # solid shapes read better than outlines for these
# Plain text symbols (not colour emoji) for the icon-only buttons, used only if their icon can't be drawn.
FALLBACK = {"chevron-left": "‹", "chevron-right": "›", "chevron-up": "▲", "chevron-down": "▼",
            "ellipsis": "⋯", "ellipsis-vertical": "⋮", "list": "☰", "layout-grid": "▦",
            "shuffle": "⤮", "folder-open": "…", "arrow-up-down": "⇅"}
_svg = {}
_cache = {}


def _source(name):
    if name not in _svg:
        try:
            text = (ICON_DIR / f"{name}.svg").read_text(encoding="utf-8")
        except OSError:
            text = ""
        if text and name in FILLED:
            text = text.replace('fill="none"', 'fill="currentColor"', 1)
        _svg[name] = text
    return _svg[name]


def available(name):
    """True when the icon can be drawn (its file is there and Qt has SVG support)."""
    return QSvgRenderer is not None and bool(_source(name))


class _TintEngine(QIconEngine):
    """Paints the SVG in the owner widget's text colour (falls back to the app palette, e.g. in menus)."""

    def __init__(self, name, widget=None, menu=False, tab=False):
        super().__init__()
        self.name, self.widget, self.menu, self.tab = name, widget, menu, tab

    def _colour(self, mode, state=QIcon.Off):
        group = QPalette.Disabled if mode == QIcon.Disabled else QPalette.Active
        if self.tab and mode != QIcon.Disabled:
            import chira_styles
            import chira_theme
            if chira_styles.CURRENT[0] != "classic":     # main tabs: muted text, accent pill on the open one
                return QColor(chira_theme.color("on_primary" if state == QIcon.On else "text_muted"))
        w = self.widget
        if w is not None and shiboken6.isValid(w):
            return w.palette().color(group, QPalette.ButtonText)
        pal = QApplication.palette()
        if self.menu and mode in (QIcon.Active, QIcon.Selected):
            return pal.color(QPalette.HighlightedText)    # the highlighted menu row's text colour
        return pal.color(group, QPalette.WindowText)

    def scaledPixmap(self, size, mode, state, scale):
        scale = max(1.0, scale)
        colour = self._colour(mode, state)
        w, h = max(1, round(size.width() * scale)), max(1, round(size.height() * scale))
        key = (self.name, w, h, colour.rgba())
        pm = _cache.get(key)
        if pm is None:
            pm = QPixmap(w, h)
            pm.fill(Qt.transparent)
            svg = _source(self.name)
            if svg and QSvgRenderer is not None:
                svg = svg.replace("currentColor", colour.name())
                renderer = QSvgRenderer(QByteArray(svg.encode()))
                painter = QPainter(pm)
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setOpacity(colour.alphaF())
                side = min(w, h)
                renderer.render(painter, QRect((w - side) // 2, (h - side) // 2, side, side))
                painter.end()
            if len(_cache) > 400:
                _cache.clear()
            _cache[key] = pm
        out = QPixmap(pm)
        out.setDevicePixelRatio(scale)
        return out

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def paint(self, painter, rect, mode, state):
        scale = painter.device().devicePixelRatioF() if painter.device() else 1.0
        painter.drawPixmap(rect, self.scaledPixmap(rect.size(), mode, state, scale))

    def actualSize(self, size, mode, state):
        side = min(size.width(), size.height())
        return QSize(side, side)

    def clone(self):
        return _TintEngine(self.name, self.widget, self.menu, self.tab)


def icon(name, widget=None, menu=False):
    """A theme-coloured icon. widget: draw in its text colour (its QSS role's colour, e.g. white on Launch)."""
    return QIcon(_TintEngine(name, widget, menu))


def tab_icon(name):
    """For the main tabs (#mainTabs): coloured like the tab's text, open or not."""
    return QIcon(_TintEngine(name, tab=True))


def menu_icon(name):
    """For QMenu actions: text colour, highlighted-text colour on the hovered row."""
    return icon(name, menu=True)


def set_icon(button, name, size=None):
    """Put an icon on a QPushButton / QToolButton / QAction-less button, coloured like its text.
    An icon-only button whose icon can't be drawn shows a plain text symbol instead (FALLBACK)."""
    if not available(name):
        if not button.text() and name in FALLBACK:
            button.setText(FALLBACK[name])
        button.setIcon(QIcon())
        return button
    button.setIcon(icon(name, widget=button))
    if size:
        button.setIconSize(QSize(size, size))
    return button
