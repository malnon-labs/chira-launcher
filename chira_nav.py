"""Arrow-key and controller navigation for every window of the app.

- An arrow key moves the focus to the nearest control in that direction (buttons, switches, fields, lists,
  tab bars), scrolling it into view. Lists, text fields, tab bars and sliders use the arrows themselves first;
  at their edge (the top row of the library, the start of a field) the arrow leaves them.
- Enter presses the focused button, opens a combo box or a button's menu, opens a list's item (like a
  double-click).
- A ring shows the focused control while the keyboard or a pad is used; a mouse click hides it.
- Controller presses (chira_gamepad) become those keys, plus: B back/close, X the right-click menu, Y the
  ⋯ menu (game page) or the search (library), LB/RB the main tabs, Start Launch, Select Game ⇄ Library. Only
  while one of the app's windows is the active one: never while a game has the focus.
"""
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractScrollArea, QAbstractSlider,
                               QAbstractSpinBox, QApplication, QComboBox, QLineEdit, QMenu, QPlainTextEdit,
                               QPushButton, QScrollArea, QTabBar, QTextEdit, QToolButton, QWidget)

import chira_theme as theme

ARROWS = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
ENTER = (Qt.Key_Return, Qt.Key_Enter)
PAD_KEYS = {"up": Qt.Key_Up, "down": Qt.Key_Down, "left": Qt.Key_Left, "right": Qt.Key_Right,
            "a": Qt.Key_Return, "b": Qt.Key_Escape}


def in_popup(widget):
    """True inside a menu or an open combo-box list: those handle every key themselves."""
    return widget.window().windowType() == Qt.Popup or isinstance(widget.window(), QMenu)


def uses_arrow(widget, dx, dy):
    """Whether the widget does something with this arrow itself (then it gets it first). A widget of the
    app's own can say so with a nav_state() method (left/right: the star rating)."""
    if hasattr(widget, "nav_state"):
        return dx != 0
    if isinstance(widget, (QAbstractItemView, QPlainTextEdit, QTextEdit)):
        return True
    if isinstance(widget, (QTabBar, QLineEdit)):
        return dx != 0
    if isinstance(widget, QAbstractSlider):
        return (dx != 0) == (widget.orientation() == Qt.Horizontal)
    if isinstance(widget, QAbstractSpinBox):
        return dy != 0
    return False


def state(widget):
    """What an arrow changes in a widget: compared before and after, so "nothing moved" means the edge."""
    if hasattr(widget, "nav_state"):
        return widget.nav_state()
    if isinstance(widget, QAbstractItemView):
        index = widget.currentIndex()
        return (index.row(), index.column(), widget.horizontalScrollBar().value(),
                widget.verticalScrollBar().value())
    if isinstance(widget, QTabBar):
        return widget.currentIndex()
    if isinstance(widget, QLineEdit):
        return widget.cursorPosition(), widget.selectedText()
    if isinstance(widget, (QPlainTextEdit, QTextEdit)):
        return (widget.textCursor().position(), widget.verticalScrollBar().value(),
                widget.horizontalScrollBar().value())
    if isinstance(widget, QAbstractSlider):
        return widget.value()
    if isinstance(widget, QAbstractSpinBox):
        return widget.text()
    return None


def focusable(widget):
    if not (widget.isVisible() and widget.isEnabled() and widget.focusPolicy() & Qt.TabFocus):
        return False
    if isinstance(widget, QAbstractScrollArea) and not isinstance(widget, (QAbstractItemView, QPlainTextEdit,
                                                                           QTextEdit)):
        return False                       # a plain scroll area is a frame, its controls are the stops
    parent = widget.parentWidget()
    while parent is not None:              # inside a QComboBox / QAbstractSpinBox: the box is the stop
        if isinstance(parent, (QComboBox, QAbstractSpinBox)):
            return False
        parent = parent.parentWidget()
    return True


def rect_in(widget, top, item=True):
    """The widget's rectangle in the top-level window's coordinates; for a list (item=True), its current
    item's: where the focus is. As a target a list counts whole (item=False)."""
    if item and isinstance(widget, QAbstractItemView) and widget.currentIndex().isValid():
        r = widget.visualRect(widget.currentIndex())
        if r.isValid() and widget.viewport().rect().intersects(r):
            return QRect(widget.viewport().mapTo(top, r.topLeft()), r.size())
    return QRect(widget.mapTo(top, QPoint(0, 0)), widget.size())


def best_target(origin, candidates, dx, dy):
    """The candidate nearest to `origin` (QRect) in the direction: of the rectangles beyond its edge, those
    in line with it (overlapping sideways) first, nearest first; then the others, by the gap along the
    direction plus three times the sideways gap, and only those within 45° of the direction."""
    best, best_score = None, None
    for widget, r in candidates:
        if dx:
            ahead = r.center().x() > origin.center().x() if dx > 0 else r.center().x() < origin.center().x()
            gap = (r.left() - origin.right()) if dx > 0 else (origin.left() - r.right())
            side = max(0, max(r.top(), origin.top()) - min(r.bottom(), origin.bottom()))
            edge_ok = (r.left() >= origin.left() + 4) if dx > 0 else (r.right() <= origin.right() - 4)
        else:
            ahead = r.center().y() > origin.center().y() if dy > 0 else r.center().y() < origin.center().y()
            gap = (r.top() - origin.bottom()) if dy > 0 else (origin.top() - r.bottom())
            side = max(0, max(r.left(), origin.left()) - min(r.right(), origin.right()))
            edge_ok = (r.top() >= origin.top() + 4) if dy > 0 else (r.bottom() <= origin.bottom() - 4)
        if not (ahead and edge_ok) or (side and max(gap, 0) < side):
            continue                        # off to the side: only within 45° of the direction
        across = abs(r.center().y() - origin.center().y()) if dx else abs(r.center().x() - origin.center().x())
        # gaps in 16 px steps, so a toolbar's controls a pixel or two apart count as one row; among them
        # the one nearest the middle of where the focus was wins
        score = max(gap, 0) // 16 * 16 + 3 * side + (100000 if side else 0) + across / 1000
        if best_score is None or score < best_score:
            best, best_score = widget, score
    return best


class FocusRing(QWidget):
    """A rounded accent outline drawn over the focused control, in its window."""

    def __init__(self, window):
        super().__init__(window)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.hide()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(theme.color("primary")), 2.5)
        p.setPen(pen)
        p.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 8, 8)


class Navigator(QObject):
    """Installed once on the QApplication (main()); the window gives the controller its app actions."""

    def __init__(self, app, window=None):
        super().__init__(app)
        self.app = app
        self.window = window
        self.keyboard = False             # the ring shows after a key or a pad press, until a mouse click
        self.inner = False                # an arrow we are handing to the widget itself
        self.rings = {}
        app.installEventFilter(self)
        app.focusChanged.connect(lambda *_: self.place_ring())
        self.timer = QTimer(self)         # follows scrolling and moving items while shown
        self.timer.setInterval(120)
        self.timer.timeout.connect(self.place_ring)
        self.pads = None

    # -- keys ------------------------------------------------------------------------------------------
    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (QEvent.MouseButtonPress, QEvent.Wheel) and self.keyboard:
            self.keyboard = False
            self.place_ring()
        if kind != QEvent.KeyPress or self.inner or obj is not self.app.focusWidget():
            return False
        key = event.key()
        if key in (Qt.Key_Tab, Qt.Key_Backtab):
            self.show_ring()
            return False
        mods = event.modifiers() & ~Qt.KeypadModifier
        if mods or in_popup(obj):
            return False
        if key in ARROWS:
            self.show_ring()
            return self.arrow(obj, event, *ARROWS[key])
        if key in ENTER:
            return self.enter(obj)
        return False

    def arrow(self, widget, event, dx, dy):
        if uses_arrow(widget, dx, dy):
            before = state(widget)
            self.inner = True
            try:
                QApplication.sendEvent(widget, event)
            finally:
                self.inner = False
            if self.app.focusWidget() is not widget or state(widget) != before:
                return True               # the widget moved inside itself
        self.move(widget, dx, dy)
        return True

    def move(self, widget, dx, dy):
        top = widget.window()
        origin = rect_in(widget, top)
        candidates = [(w, rect_in(w, top, item=False)) for w in top.findChildren(QWidget)
                      if w is not widget and focusable(w) and not w.isAncestorOf(widget)
                      and not widget.isAncestorOf(w) and w.window() is top]
        target = best_target(origin, candidates, dx, dy)
        if target is None:
            return False
        target.setFocus(Qt.TabFocusReason)
        if isinstance(target, QAbstractItemView) and not target.currentIndex().isValid() \
                and target.model() is not None and target.model().rowCount():
            target.setCurrentIndex(target.model().index(0, 0))
        parent = target.parentWidget()
        while parent is not None:          # scroll it into view (settings pages, the game page tabs)
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(target, 16, 24)
            parent = parent.parentWidget()
        self.place_ring()
        return True

    def enter(self, widget):
        if isinstance(widget, QComboBox):
            widget.showPopup()
            return True
        if isinstance(widget, QToolButton) and widget.menu() is not None \
                and widget.popupMode() == QToolButton.InstantPopup:
            widget.showMenu()
            return True
        if isinstance(widget, QPushButton) and widget.menu() is not None:
            widget.showMenu()
            return True
        if isinstance(widget, QAbstractButton):
            widget.animateClick()
            return True
        if isinstance(widget, QAbstractItemView) and not isinstance(widget, (QPlainTextEdit, QTextEdit)):
            index = widget.currentIndex()
            if index.isValid():
                widget.doubleClicked.emit(index)       # what a double-click does (open the game page…)
                return True
        return False

    # -- the ring --------------------------------------------------------------------------------------
    def show_ring(self):
        if not self.keyboard:
            self.keyboard = True
            self.timer.start()
        QTimer.singleShot(0, self.place_ring)

    def place_ring(self):
        widget = self.app.focusWidget()
        for top, ring in list(self.rings.items()):
            try:
                if not self.keyboard or widget is None or widget.window() is not top:
                    ring.hide()
            except RuntimeError:                       # its window was closed
                self.rings.pop(top, None)
        if not self.keyboard:
            self.timer.stop()
            return
        if widget is None or in_popup(widget):
            return
        top = widget.window()
        ring = self.rings.get(top)
        if ring is None:
            ring = self.rings[top] = FocusRing(top)
        r = rect_in(widget, top)
        clip = QRect(QPoint(0, 0), top.size())
        parent = widget.parentWidget()
        while parent is not None and parent is not top:   # only the part a scroll area shows
            if isinstance(parent, QAbstractScrollArea):
                view = parent.viewport()
                clip = clip.intersected(QRect(view.mapTo(top, QPoint(0, 0)), view.size()))
            parent = parent.parentWidget()
        shown = r.adjusted(-3, -3, 3, 3).intersected(clip)
        if shown.isEmpty():
            ring.hide()
            return
        ring.setGeometry(shown)
        ring.raise_()
        ring.show()
        ring.update()

    # -- controller ------------------------------------------------------------------------------------
    def use_pads(self, on):
        if on and self.pads is None:
            import chira_gamepad
            self.pads = chira_gamepad.Gamepads(self)
            self.pads.pressed.connect(self.pad)
        elif not on and self.pads is not None:
            self.pads.close()
            self.pads.deleteLater()
            self.pads = None

    def pad(self, name):
        if self.app.applicationState() != Qt.ApplicationActive or self.app.activeWindow() is None:
            return                          # a game (or another app) has the focus
        from PySide6.QtTest import QTest
        target = (self.app.activePopupWidget() or self.app.focusWidget() or self.app.activeModalWidget()
                  or self.app.activeWindow())
        self.show_ring()
        if name in PAD_KEYS:
            QTest.keyClick(target, PAD_KEYS[name])   # through Qt's shortcuts too (Esc: back to the library)
            return
        if self.app.activePopupWidget() or self.app.activeModalWidget():
            if name == "x":
                QTest.keyClick(target, Qt.Key_Menu)
            return                          # the rest are for the main window
        window = self.window
        if window is None or self.app.activeWindow() is not window:
            return
        action = getattr(window, "pad_action", None)
        if action is not None:
            action(name, self.app.focusWidget())
