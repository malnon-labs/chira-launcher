"""Library tab: list/cards, filters, sticky headers, reviews, names, tags and cover fetching."""
import os

from chira_i18n import date_format, tr  # noqa: E402
from chira_common import *  # noqa: F401,F403
from chira_dialogs import *  # noqa: F401,F403
from PySide6.QtCore import QPointF, QRect, QStandardPaths
from PySide6.QtGui import QFontMetrics, QLinearGradient, QPainterPath, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem
from chira_icons import menu_icon
import chira_dupes as dupes
import chira_savecarry as savecarry
import chira_saveinstall as saveinstall
import chira_search as search


CARD_MX, CARD_TOP, CARD_BOTTOM = 3, 2, 7     # room around a card for its shadow (item rect = card + these)
CARD_RADIUS = 10
CARD_TEXT_H = 46      # title + one detail line under the cover
CARD_COVER_W, CARD_COVER_H = 3, 2     # cover shape on cards (most covers are 4:3 to 16:9)
CARD_PAD = CARD_MX    # kept for callers: the smallest card is the cover width + 2 * CARD_PAD
CARD_ROLE = Qt.UserRole + 1     # dict with what a card shows (title, sub, badges)
ICON_ROLE = Qt.UserRole + 2     # (width, height, fill) of the row's cover, decoded when it is first painted
FOLDER_ROLE = Qt.UserRole + 3   # a folder header's group (library sorted by folder)
# not the accent: Cherry's is the red of "Exe missing"
STATUS_COLOURS = {"playing": "#4aa3df", "completed": "#3fb36b", "dropped": "#d08a3c"}
HOVER_MS = 120


def card_metrics(viewport_width, scrollbar_width, spacing, min_width):
    """Card size so the cards fill each row. The Size slider gives the smallest card width; the room for the
    scroll bar is always kept, so a scroll bar coming or going never changes the column count."""
    avail = max(60, viewport_width - scrollbar_width - spacing - 2)    # Qt wraps a few px early
    cols = max(1, avail // (min_width + spacing))
    width = max(60, avail // cols - spacing)
    cover_h = (width - 2 * CARD_MX) * CARD_COVER_H // CARD_COVER_W
    return cols, QSize(width, CARD_TOP + cover_h + CARD_TEXT_H + CARD_BOTTOM)


DATED_FOLDER = re.compile(r"(%s)\d{1,2}" % "|".join(lib.MONTHS))      # nov7: a folder of downloads
GAME_INSIDES = {"binaries", "engine", "tools", "bin"}     # where a game keeps its own further programs


def other_game_in(folder, exe):
    """The name of a subfolder under folder that may hold another game, or "". A loose exe in a category
    folder sits there like a game in its own folder, and a series folder holds several games side by side;
    the neighbours give it away. Any program outside the usual places for a game's own helpers counts:
    keeping too much is safe, trashing a game is not."""
    try:
        down = exe.parent.resolve().relative_to(folder).parts
    except ValueError:
        return ""
    level = folder
    for on_the_way in (*down, None):                 # every level from the folder down to the exe's own
        try:
            subfolders = sorted(p for p in level.iterdir() if os.path.isdir(p))
        except OSError:
            return ""
        unreal = os.path.isdir(level / "Engine")     # then <Project>/Binaries here belongs to this game
        for sub in subfolders:
            name = sub.name.lower()
            if sub.name == on_the_way or name in GAME_INSIDES | lib.SKIP_DIRS or name.endswith("_data"):
                continue
            for where, _exes in lib.scan_folder(sub):
                if not (unreal and "binaries" in {part.lower() for part in where.relative_to(level).parts}):
                    return sub.name
        if on_the_way is None:
            break
        level = level / on_the_way
    return ""


def user_folders():
    """Downloads, Desktop, Documents…: never one game's folder, also when a games folder holds them."""
    places = (QStandardPaths.DownloadLocation, QStandardPaths.DesktopLocation, QStandardPaths.DocumentsLocation,
              QStandardPaths.MusicLocation, QStandardPaths.PicturesLocation, QStandardPaths.MoviesLocation)
    found = {Path(p) for place in places if (p := QStandardPaths.writableLocation(place))}
    found |= {HOME / name for name in ("Downloads", "Desktop", "Documents", "Music", "Pictures", "Videos")}
    return {p.resolve() for p in found}


def soft_shadow(size, radius, blur=9, alpha=120):
    """A blurred rounded rectangle (drawn under a card); cached by size."""
    from chira_ui_theme import blur_pixmap
    pad = blur * 2
    pm = QPixmap(size.width() + 2 * pad, size.height() + 2 * pad)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, alpha))
    p.drawRoundedRect(QRectF(pad, pad, size.width(), size.height()), radius, radius)
    p.end()
    return blur_pixmap(pm, blur), pad


class CardDelegate(QStyledItemDelegate):
    """Draws library cards: full-bleed cover with badges, title and a detail line; on hover the card fades
    to a lighter fill with a soft shadow and an accent title (nothing moves). List rows and group headers are
    drawn by Qt, with a hover band."""

    def __init__(self, window):
        super().__init__(window.library_list)
        self.window = window
        self.scaled = {}            # icon key -> pixmap at the current cover size
        self.scaled_size = None
        self.shadows = {}
        self.painting = False
        self.hover_path = None
        self.progress = {}          # path -> 0..1 hover amount (animated)
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.tick)
        self.last_tick = 0.0
        window.library_list.viewport().installEventFilter(self)

    # --- hover tracking + fade -------------------------------------------------
    def eventFilter(self, obj, event):
        t = event.type()
        if t in (QEvent.MouseMove, QEvent.HoverMove, QEvent.Leave, QEvent.HoverLeave):
            view = self.window.library_list
            path = None
            if t in (QEvent.MouseMove, QEvent.HoverMove):
                index = view.indexAt(event.position().toPoint())
                path = index.data(Qt.UserRole) if index.isValid() else None
            if path != self.hover_path:
                self.hover_path = path
                if path is not None:
                    self.progress.setdefault(path, 0.0)
                if self.animations():
                    if not self.timer.isActive():
                        self.last_tick = time.monotonic()
                        self.timer.start()
                else:
                    self.progress = {path: 1.0} if path else {}
                    view.viewport().update()
        return False

    def animations(self):
        return bool(getattr(self.window, "theme_cfg", {}).get("animations", True))

    def tick(self):
        now = time.monotonic()
        step = (now - self.last_tick) * 1000 / HOVER_MS
        self.last_tick = now
        done = True
        for path in list(self.progress):
            target = 1.0 if path == self.hover_path else 0.0
            value = self.progress[path]
            value = min(target, value + step) if value < target else max(target, value - step)
            if value == 0.0 and target == 0.0:
                del self.progress[path]
                continue
            self.progress[path] = value
            if value != target:
                done = False
        if done:
            self.timer.stop()
        self.window.library_list.viewport().update()

    def hover_amount(self, index):
        x = self.progress.get(index.data(Qt.UserRole), 0.0)
        return 1 - (1 - x) ** 3                              # ease-out cubic

    # --- geometry -------------------------------------------------------------
    def is_card(self, index):
        view = self.window.library_list
        return view.viewMode() == QListWidget.IconMode and index.data(Qt.UserRole)

    def sizeHint(self, option, index):
        if self.is_card(index):
            return getattr(self.window, "card_size", QSize(200, 180))
        return super().sizeHint(option, index)

    @staticmethod
    def card_rect(rect):
        return rect.adjusted(CARD_MX, CARD_TOP, -CARD_MX, -CARD_BOTTOM)

    @staticmethod
    def cover_rect(rect):
        card = CardDelegate.card_rect(rect)
        return QRect(card.x(), card.y(), card.width(), card.width() * CARD_COVER_H // CARD_COVER_W)

    def cover_pixmap(self, icon, size):
        if self.scaled_size != (size.width(), size.height()):
            self.scaled.clear()
            self.scaled_size = (size.width(), size.height())
        key = icon.cacheKey()
        pm = self.scaled.get(key)
        if pm is None:
            sizes = icon.availableSizes()
            source = icon.pixmap(max(sizes, key=lambda s: s.width()) if sizes else size)
            pm = source.scaled(size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            if len(self.scaled) > 600:
                self.scaled.clear()
            self.scaled[key] = pm
        return pm

    def shadow(self, size):
        key = (size.width(), size.height())
        if key not in self.shadows:
            if len(self.shadows) > 8:
                self.shadows.clear()
            self.shadows[key] = soft_shadow(size, CARD_RADIUS)
        return self.shadows[key]

    # --- painting -------------------------------------------------------------
    @staticmethod
    def raised_key():
        """True in the Tactile style: the selected game is drawn as a raised accent key like the open tab."""
        import chira_styles
        return chira_styles.CURRENT[0] == "tactile"

    @staticmethod
    def paint_key(painter, rect, radius, clip=None):
        """The Tactile key (chira_styles' primary_* tokens): a dark lip under it, a top-to-bottom gradient,
        a dark rim and a light line at the top edge."""
        from chira_styles import _mix
        primary = theme.color("primary")
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        if clip is not None:
            painter.setClipPath(clip)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(_mix(primary, "#000000", 0.52)))              # lip
        painter.drawRoundedRect(rect, radius, radius)
        body = rect.adjusted(0, 0, 0, -2)
        grad = QLinearGradient(0, body.top(), 0, body.bottom())
        grad.setColorAt(0, QColor(_mix(primary, "#ffffff", 0.12)))
        grad.setColorAt(1, QColor(_mix(primary, "#000000", 0.12)))
        painter.setBrush(grad)
        painter.setPen(QPen(QColor(_mix(primary, "#000000", 0.30)), 1))     # rim
        painter.drawRoundedRect(body.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        painter.setPen(QPen(QColor(_mix(primary, "#ffffff", 0.32)), 1))     # light catch on top
        painter.drawLine(QPointF(body.left() + radius, body.top() + 1.5),
                         QPointF(body.right() - radius, body.top() + 1.5))
        painter.restore()

    def cover_for(self, index):
        """The row's cover icon, or None. Only painting asks, so a big library opens without decoding any."""
        entry = self.window.library.get(index.data(Qt.UserRole) or "")
        if entry is None or index.data(ICON_ROLE) is None:
            return None
        width, height, fill, stamp = index.data(ICON_ROLE)
        return self.window.icon_for(entry, QSize(width, height), fill=fill, stamp=stamp)

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if self.painting:                   # list rows (drawn by Qt): the cover in place of the blank
            icon = self.cover_for(index)
            if icon is not None:
                option.icon = icon

    def paint_row_hover(self, painter, option, index):
        amount = self.hover_amount(index)
        if amount <= 0 or option.state & QStyle.State_Selected:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        accent = QColor(theme.color("accent"))     # the theme's accent (the view palette can be reset)
        fill = QColor(accent)
        fill.setAlpha(int(40 * amount))
        accent.setAlpha(int(150 * amount))
        painter.setPen(QPen(accent, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(option.rect).adjusted(1.5, 1.5, -1.5, -1.5), 8, 8)
        painter.restore()

    def paint(self, painter, option, index):
        self.painting = True
        try:
            self.paint_item(painter, option, index)
        finally:
            self.painting = False

    def paint_item(self, painter, option, index):
        if not self.is_card(index):
            if index.data(Qt.UserRole):
                self.paint_row_hover(painter, option, index)
            if option.state & QStyle.State_Selected and index.data(Qt.UserRole) and self.raised_key():
                self.paint_key(painter, QRectF(option.rect).adjusted(1, 1, -1, -1), 8)
                opt = QStyleOptionViewItem(option)
                opt.state &= ~QStyle.State_Selected          # the key is the selection: no flat highlight on it
                opt.palette.setColor(QPalette.Text, QColor(theme.color("on_primary")))
                super().paint(painter, opt, index)
                return
            super().paint(painter, option, index)
            return
        info = index.data(CARD_ROLE) or {}
        pal = option.palette
        card = self.card_rect(option.rect)
        cardf = QRectF(card)
        selected = bool(option.state & QStyle.State_Selected)
        hover = self.hover_amount(index)
        accent = QColor(theme.color("accent"))     # the theme's accent (the view palette can be reset)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        # soft shadow under a hovered / selected card
        lift = max(hover, 0.7 if selected else 0.0)
        if lift > 0:
            pm, pad = self.shadow(card.size())
            painter.setOpacity(lift)
            painter.drawPixmap(card.x() - pad, card.y() - pad + 4, pm)
            painter.setOpacity(1.0)

        # card face: panel colour, one step lighter on hover; 1 px light line at the top
        base = QColor(pal.base().color())
        face = QColor(base)
        lighter = QColor(theme.ladder(base.name(), 0.06))
        face = QColor(round(base.red() + (lighter.red() - base.red()) * hover),
                      round(base.green() + (lighter.green() - base.green()) * hover),
                      round(base.blue() + (lighter.blue() - base.blue()) * hover))
        alpha = round(2.55 * getattr(self.window, "theme_cfg", {}).get("card_opacity", 75))
        face.setAlpha(alpha)
        tint = index.data(Qt.BackgroundRole)            # liked / disliked tags tint the face
        if tint is not None and tint.color().alpha():
            t = tint.color()
            face = QColor((face.red() + t.red()) // 2, (face.green() + t.green()) // 2,
                          (face.blue() + t.blue()) // 2, alpha)
        shape = QPainterPath()
        shape.addRoundedRect(cardf, CARD_RADIUS, CARD_RADIUS)
        painter.fillPath(shape, face)

        # cover: full width, top corners follow the card
        cover = self.cover_rect(option.rect)
        painter.save()
        top = QPainterPath()
        top.addRect(QRectF(cover))
        painter.setClipPath(shape.intersected(top))
        painter.fillRect(cover, QColor(0, 0, 0, 90))
        icon = self.cover_for(index)
        if icon is not None and not icon.isNull():
            pm = self.cover_pixmap(icon, cover.size())
            painter.drawPixmap(cover.x() + (cover.width() - pm.width()) // 2,
                               cover.y() + (cover.height() - pm.height()) // 2, pm)
        if info.get("dim"):
            painter.fillRect(cover, QColor(0, 0, 0, 110))
        elif hover > 0:
            painter.fillRect(cover, QColor(255, 255, 255, int(20 * hover)))

        small = QFont(option.font)
        small.setPointSizeF(max(7.0, option.font.pointSizeF() - 1.5))
        fm = QFontMetrics(small)
        bottom_l, bottom_r = info.get("bottom_left", ""), info.get("bottom_right", "")
        if bottom_l or bottom_r:
            shade_h = int((fm.height() + 10) * 1.6)
            grad = QLinearGradient(0, cover.bottom() - shade_h, 0, cover.bottom())
            grad.setColorAt(0, QColor(0, 0, 0, 0))
            grad.setColorAt(1, QColor(0, 0, 0, 200))
            painter.fillRect(QRect(cover.x(), cover.bottom() - shade_h, cover.width(), shade_h + 1), grad)
            painter.setFont(small)
            text_r = cover.adjusted(9, 0, -9, -6)
            if bottom_l:
                painter.setPen(QColor("#ffd257"))
                painter.drawText(text_r, Qt.AlignLeft | Qt.AlignBottom, bottom_l)
            if bottom_r:
                painter.setPen(QColor(255, 255, 255, 230))
                painter.drawText(text_r, Qt.AlignRight | Qt.AlignBottom,
                                 fm.elidedText(bottom_r, Qt.ElideRight, text_r.width() // 2))

        # badges: small chips with a coloured dot
        x = cover.x() + 7
        painter.setFont(small)
        window = QColor(pal.window().color())
        for text, colour in info.get("badges", []):
            w = fm.horizontalAdvance(text) + 22
            badge = QRectF(x, cover.y() + 7, w, fm.height() + 6)
            if badge.right() > cover.right() - 7:
                break
            chip = QColor(window)
            chip.setAlpha(225)
            painter.setPen(Qt.NoPen)
            painter.setBrush(chip)
            painter.drawRoundedRect(badge, 6, 6)
            dot = QColor(colour) if colour else QColor(accent)
            painter.setBrush(dot)
            painter.drawEllipse(QPointF(badge.x() + 9, badge.center().y()), 3, 3)
            painter.setPen(QColor(pal.text().color()))
            painter.drawText(badge.adjusted(15, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
            x += w + 4
        painter.restore()

        # thin light line at the top edge, selection ring
        painter.setPen(QPen(QColor(255, 255, 255, 16), 1))
        painter.drawLine(QPointF(card.x() + CARD_RADIUS, card.y() + 0.5),
                         QPointF(card.right() - CARD_RADIUS, card.y() + 0.5))
        key = selected and self.raised_key()
        if key:                                          # the title area becomes a raised accent key
            band = QRectF(card.x(), cover.bottom() + 1, card.width(), card.bottom() - cover.bottom())
            self.paint_key(painter, band.adjusted(0, -CARD_RADIUS, 0, 0), CARD_RADIUS, clip=shape)
            painter.setRenderHint(QPainter.Antialiasing)
        if selected:
            painter.setPen(QPen(accent, 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(cardf.adjusted(1, 1, -1, -1), CARD_RADIUS - 1, CARD_RADIUS - 1)

        # title + detail line
        text_rect = QRect(card.x() + 9, cover.bottom() + 6, card.width() - 18, card.bottom() - cover.bottom() - 8)
        title_font = QFont(option.font)
        title_font.setWeight(QFont.DemiBold)
        title_font.setPointSizeF(option.font.pointSizeF() + 0.5)
        title_font.setLetterSpacing(QFont.PercentageSpacing, 98)
        tfm = QFontMetrics(title_font)
        fg = index.data(Qt.ForegroundRole)
        fg = fg.color() if fg is not None else pal.text().color()
        if key:
            fg = QColor(theme.color("on_primary"))
        title_colour = QColor(fg)
        if hover > 0 and not info.get("dim") and not key:
            a = accent.lighter(115)
            title_colour = QColor(round(fg.red() + (a.red() - fg.red()) * hover),
                                  round(fg.green() + (a.green() - fg.green()) * hover),
                                  round(fg.blue() + (a.blue() - fg.blue()) * hover))
        painter.setFont(title_font)
        painter.setPen(title_colour)
        painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignTop,
                         tfm.elidedText(info.get("title", ""), Qt.ElideRight, text_rect.width()))
        sub = QColor(fg)
        sub.setAlphaF(sub.alphaF() * 0.6)
        painter.setFont(small)
        painter.setPen(sub)
        painter.drawText(text_rect.adjusted(0, tfm.height() + 2, 0, 0), Qt.AlignLeft | Qt.AlignTop,
                         fm.elidedText(info.get("sub", ""), Qt.ElideRight, text_rect.width()))
        painter.restore()


class ExportDialog(QDialog):
    """Library ⋯ → Export library: which games, and in which format (CSV unless another was used last)."""

    def __init__(self, parent, games, reviewed, last_format):
        super().__init__(parent)
        self.setWindowTitle(tr("Export library"))
        self.setMinimumWidth(420)
        box = QVBoxLayout(self)
        box.setSpacing(8)
        box.addWidget(QLabel(tr("Games")))
        self.which = QComboBox()
        self.which.addItem(tr("All games ({count})").format(count=games))
        if reviewed:
            self.which.addItem(tr("Only reviewed ({count})").format(count=reviewed))
            self.which.setToolTip(tr("All games includes removed ones. Reviewed means it has a rating or notes."))
        box.addWidget(self.which)
        box.addWidget(QLabel(tr("Format")))
        self.format = QComboBox()
        for name, ext in ((tr("CSV spreadsheet"), "csv"), (tr("Web page"), "html"), (tr("Markdown"), "md"),
                          (tr("Plain text"), "txt"), (tr("JSON"), "json"), (tr("XML"), "xml")):
            self.format.addItem(f"{name} (.{ext})", ext)
        self.format.setCurrentIndex(max(self.format.findData(last_format), 0))
        box.addWidget(self.format)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        go = set_role(QPushButton(tr("Export")), "primary")
        go.setDefault(True)
        go.clicked.connect(self.accept)
        for button in (cancel, go):
            button.setMinimumSize(120, 34)
            row.addWidget(button)
        box.addSpacing(6)
        box.addLayout(row)


class LibraryMixin:
    """Methods of Launcher (mixed in; self is the Launcher window)."""

    # ------------------------------------------------------
    # Search field extras + empty states
    # ------------------------------------------------------

    def build_search_extras(self):
        """Live "shown/total" count inside the search field (fixed width, so the text never jumps), Ctrl+F
        and "/" to search, Esc to clear (then to the list); and the message shown over an empty list."""
        from PySide6.QtGui import QKeySequence, QShortcut
        edit = self.search_edit
        self.search_count = set_role(QLabel(edit), "status")
        self.search_count.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.search_count.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        edit.installEventFilter(self)
        for keys in (QKeySequence.Find, QKeySequence("/")):
            sc = QShortcut(keys, self)
            sc.activated.connect(self.focus_search)


    def build_empty_box(self):
        """Message over the library when nothing is shown (called once the list exists)."""
        box = QFrame(self.library_list.viewport())
        box.setObjectName("emptyBox")
        box.setStyleSheet(f"QFrame#emptyBox {{ border: 1px dashed {theme.color('border_subtle')}; "
                          "border-radius: 12px; }")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(6)
        self.empty_title = QLabel()
        f = self.empty_title.font()
        f.setPointSizeF(f.pointSizeF() + 2)
        f.setWeight(QFont.DemiBold)
        self.empty_title.setFont(f)
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_title.setWordWrap(True)
        self.empty_hint = set_role(QLabel(), "muted")
        self.empty_hint.setAlignment(Qt.AlignCenter)
        self.empty_hint.setWordWrap(True)
        self.empty_button = set_role(QPushButton(), "secondary")
        self.empty_button.clicked.connect(lambda: self.empty_action and self.empty_action())
        lay.addWidget(self.empty_title)
        lay.addWidget(self.empty_hint)
        lay.addSpacing(6)
        lay.addWidget(self.empty_button, 0, Qt.AlignCenter)
        box.setMaximumWidth(380)
        self.empty_box = box
        self.empty_action = None
        box.hide()

    def update_empty_box(self, shown, total):
        if not hasattr(self, "empty_title"):
            self.build_empty_box()
        text = self.search_edit.text().strip()
        if shown:
            self.empty_box.hide()
            return
        if not total:
            title, hint, button, action = (tr("No games yet"), tr("Add a folder of games, or drop a game's .exe on "
                                                              "the window."), tr("Add folder…"), self.add_folder)
        elif text:
            title, hint, button, action = (tr("Nothing found for “{text}”").format(text=text), tr("Check the spelling or try a shorter "
                                              "name."), tr("Clear search"), self.search_edit.clear)
        else:
            title, hint, button, action = (tr("No games match the filters"), tr("Hidden games and filters can hide "
                                              "everything."), tr("Clear filters"), self.clear_all_filters)
        self.empty_title.setText(title)
        self.empty_hint.setText(hint)
        self.empty_button.setText(button)
        self.empty_action = action
        self.empty_box.show()
        self.place_empty_box()

    def clear_all_filters(self):
        self.tag_combo.setCurrentIndex(0)
        self.show_hidden = False
        self.clear_filters()

    def place_empty_box(self):
        box = getattr(self, "empty_box", None)
        if box is None or not box.isVisible():
            return
        vp = self.library_list.viewport()
        width = min(380, vp.width() - 32)
        box.setFixedWidth(max(200, width))
        box.adjustSize()
        box.move((vp.width() - box.width()) // 2, max(16, (vp.height() - box.height()) // 3))

    def update_search_count(self, shown, total):
        label = getattr(self, "search_count", None)
        if label is None:
            return
        label.setText(f"{shown}/{total}" if self.search_edit.text().strip() or shown != total else "")
        widest = label.fontMetrics().horizontalAdvance(f"{max(total, 999)}/{max(total, 999)}") + 4
        label.setFixedWidth(widest)
        self.place_search_count()

    def place_search_count(self):
        edit, label = self.search_edit, self.search_count
        clear = 26 if edit.text() else 4                 # room for the ✕ clear button
        label.setFixedHeight(edit.height())
        label.move(edit.width() - clear - label.width() - 6, 0)
        edit.setTextMargins(0, 0, label.width() + clear + 4 if label.text() else 0, 0)

    def focus_search(self):
        self.tabs.setCurrentWidget(self.library_page)
        self.search_edit.setFocus(Qt.ShortcutFocusReason)
        self.search_edit.selectAll()

    # ------------------------------------------------------
    # Library tab
    # ------------------------------------------------------

    def all_tags(self):
        return sorted({t for e in self.library.games.values() for t in e.get("tags", [])},
                      key=str.lower)

    def cover_size(self):
        height = self.size_slider.value()
        return QSize(height * 16 // 9, height)

    def library_item_args(self):
        cards = self.view_group.checkedButton().property("view") == "cards"
        return cards, self.sort_combo.currentData(), self.cover_size()

    def header_width(self):
        v = self.library_list
        return max(100, v.viewport().width() - 2 * v.spacing() - 2)

    def card_min_width(self):
        return self.cover_size().width() + 2 * CARD_PAD

    def update_card_size(self):
        v = self.library_list
        bar = v.style().pixelMetric(QStyle.PM_ScrollBarExtent)
        visible_bar = v.verticalScrollBar().isVisible()
        _, size = card_metrics(v.viewport().width() + (bar if visible_bar else 0), bar, v.spacing(),
                               self.card_min_width())
        changed = size != getattr(self, "card_size", None)
        self.card_size = size
        return changed

    def fit_card_headers(self):
        """Card view: cards stretch to fill each row and group headers span the viewport width
        (called when the list is resized)."""
        v = self.library_list
        if v.viewMode() != QListWidget.IconMode:
            return
        changed = self.update_card_size()
        for i in range(v.count()):
            it = v.item(i)
            if not it.data(Qt.UserRole) and it.sizeHint().width() != self.header_width():
                it.setSizeHint(QSize(self.header_width(), 28))
                changed = True
        if changed:
            v.doItemsLayout()
            v.viewport().update()

    def fill_library_item(self, item, entry, cards, sort, size):
        """Text, icon, colours and tooltip of one library row / card."""
        missing = tr("  ⚠ exe missing") if not os.path.isfile(entry["path"]) else ""
        tags = " ".join(f"#{t}" for t in entry.get("tags", []))
        liked, disliked = self.tag_marks(entry)
        rating = int(entry.get("rating") or 0)
        hidden = "  (hidden)" if entry.get("hidden") else ""
        if cards:
            label = entry["name"]
            badges = []
            status = lib.status_of(entry)
            if status != "not_started":
                badges.append((lib.STATUS_NAMES[status], STATUS_COLOURS.get(status)))
            if self.play_now.get(entry["path"]):
                badges.append((tr("Running"), theme.color("success")))
            if missing:
                badges.append((tr("Exe missing"), theme.color("danger")))
            if entry.get("hidden"):
                badges.append((tr("Hidden"), "#8a8a8a"))
            copies = len(self.copies_of(entry))
            if copies:
                badges.append((tr("{count} copies").format(count=copies + 1), "#8a8a8a"))
            sub = [entry.get("engine", "?").split(" · ")[0]]
            if sort != "folder" and entry.get("group"):
                sub.insert(0, entry["group"])
            if entry.get("notes", "").strip():
                sub.append("📝")
            if liked:
                sub.append("♥ " + ", ".join(liked[:2]))
            if disliked:
                sub.append("✕ " + ", ".join(disliked[:2]))
            last = entry.get("last_played")
            item.setData(CARD_ROLE, {
                "title": entry["name"],
                "sub": " · ".join(sub),
                "badges": badges,
                "bottom_left": "★" * rating if rating else "",
                "bottom_right": lib.ago(last) if last else tr("Not played yet"),
                "dim": bool(entry.get("hidden") or missing),
            })
            item.setSizeHint(QSize())             # the card delegate sizes cards
        else:
            details = [entry.get("engine", "?"), lib.ago(entry.get("last_played"))]
            if lib.status_of(entry) in ("completed", "dropped"):
                details.insert(0, lib.STATUS_NAMES[lib.status_of(entry)])
            if entry.get("play_count"):
                details.append(play_stats(entry))
            if rating:
                details.insert(0, "★" * rating)
            if entry.get("notes", "").strip():
                details.append("📝")
            if liked:
                details.append("♥ " + ", ".join(liked[:3]))
            if disliked:
                details.append("✕ " + ", ".join(disliked[:3]))
            if self.copies_of(entry):
                details.append(tr("{count} copies").format(count=len(self.copies_of(entry)) + 1))
            if sort != "folder":
                details.insert(0, entry.get("group", ""))
            label = f"{entry['name']}{missing}{hidden}\n" + " · ".join(details) + (f"   {tags}" if tags else "")
        item.setText(label)
        if cards:     # made 1.5x the smallest card, since cards stretch; cropped to the card's cover shape
            w = size.width() * 3 // 2
            spec = (w, w * CARD_COVER_H // CARD_COVER_W, True)
        else:
            spec = (size.width(), size.height(), False)
        item.setData(ICON_ROLE, (*spec, self.cover_stamp(entry)))      # painting then reads no disk
        item.setIcon(self.blank_icon(spec[0], spec[1]))         # keeps the row's room for the cover
        item.setData(Qt.UserRole, entry["path"])
        fg = QColor(theme.color('danger_text')) if missing else QApplication.palette().text().color()
        if entry.get("hidden") or disliked:
            fg = QColor(fg)
            fg.setAlphaF(0.6)
        item.setForeground(fg)
        if disliked or liked:
            tint = QColor(theme.color("danger" if disliked else "success"))
            tint.setAlpha(55)
            item.setBackground(tint)
        else:
            item.setBackground(QColor(0, 0, 0, 0))
        # Short tooltip (the game page has the rest): name, original name, status · engine · last played.
        original = ""
        if entry.get("name_original") and entry.get("name_original") != entry["name"]:
            original = f"\n{entry['name_original']}"
        running = " · " + tr("● running") if self.play_now.get(entry["path"]) else ""
        item.setToolTip(plain_tip(f"{entry['name']}{original}\n{lib.STATUS_NAMES[lib.status_of(entry)]} · "
                        f"{(entry.get('engine') or '?').split(' · ')[0]} · "
                        f"{lib.ago(entry.get('last_played'))}{running}"
                        + (f"\n{'★' * rating}{'☆' * (5 - rating)}" if rating else "")))

    def update_library_entry(self, entry, changed=()):
        """Refresh one game's row in place. Falls back to a full rebuild only when the change can move the
        game (rating sort, rated/notes filters) or the row is not shown."""
        f = self.filters()
        sort = self.sort_combo.currentData()
        if ("status" in changed and f["status"]) or \
                ("rating" in changed and (sort == "rating" or "rated" in f["only"])) or \
                ("notes" in changed and "notes" in f["only"]):
            self.refresh_library()
            return
        v = self.library_list
        for i in range(v.count()):
            it = v.item(i)
            if it.data(Qt.UserRole) == entry["path"]:
                self.fill_library_item(it, entry, *self.library_item_args())
                v.viewport().update()          # a new cover changes none of the item's data
                break
        if self.game and entry["path"] == str(self.game):
            self.update_hero()

    ICON_CACHE_MAX = 2000

    def blank_icon(self, width, height):
        if getattr(self, "blank_size", None) != (width, height):
            pixmap = QPixmap(width, height)
            pixmap.fill(Qt.transparent)
            self.blank, self.blank_size = QIcon(pixmap), (width, height)
        return self.blank

    def cover_stamp(self, entry):
        """When the game's cover file was written; 0 without one."""
        cover = self.library.cover(entry["path"])
        try:
            return cover.stat().st_mtime if cover else 0
        except OSError:
            return 0

    def icon_for(self, entry, size, fill=False, stamp=None):
        mtime = self.cover_stamp(entry) if stamp is None else stamp
        if getattr(self, "icons_size", None) != (size.width(), size.height()):
            self.icons.clear()                  # icons of other sizes are never shown again
            self.icons_size = (size.width(), size.height())
        key = (entry["path"], mtime, entry["name"] if not mtime else "", fill)
        icon = self.icons.pop(key, None)
        if icon is None:
            make = cover_fill_icon if fill else cover_icon
            icon = (make(lib.cover_path(entry["path"]), size) if mtime else None) \
                or placeholder_icon(entry["name"], size)
            while len(self.icons) >= self.ICON_CACHE_MAX:
                self.icons.pop(next(iter(self.icons)))
        self.icons[key] = icon                   # most recently used last
        return icon

    def on_view_changed(self, *_):
        if self.loading_view:
            return
        if self.sender() is getattr(self, "size_slider", None) and self.size_slider.isSliderDown():
            # dragging: rebuild once it rests for a moment, not on every step
            if not hasattr(self, "size_timer"):
                self.size_timer = QTimer(self)
                self.size_timer.setSingleShot(True)
                self.size_timer.setInterval(150)
                self.size_timer.timeout.connect(self.on_view_changed)
            self.size_timer.start()
            return
        ui = self.profiles.setdefault("ui", {})
        ui["view"] = self.view_group.checkedButton().property("view")
        ui["size"] = self.size_slider.value()
        ui["sort"] = self.sort_combo.currentData()
        ui["sub_sort"] = self.sub_combo.currentData()
        ui["tag"] = self.tag_combo.currentData()
        write_json(PROFILES_FILE, self.profiles)
        self.refresh_library()

    def edit_folder_order(self):
        groups = sorted({e.get("group", "?") for e in self.library.games.values()}, key=self.folder_key)
        dialog = FolderOrderDialog(self, groups)
        if dialog.exec() != QDialog.Accepted:
            return
        self.profiles.setdefault("ui", {})["folder_order"] = dialog.order()
        write_json(PROFILES_FILE, self.profiles)
        self.refresh_library()

    def folder_key(self, group):
        """Folders in the user's dragged order first, any other folder after them in the automatic order."""
        order = self.profiles.get("ui", {}).get("folder_order") or []
        if group in order:
            return (0, order.index(group), (0,))
        return (1, 0, lib.group_sort_key(group))

    def fill_tag_combo(self):
        wanted = self.profiles.get("ui", {}).get("tag")
        self.loading_view = True
        self.tag_combo.clear()
        self.tag_combo.addItem(tr("All tags"), None)
        self.tag_combo.addItem(tr("Untagged"), "__none__")
        for tag in self.all_tags():
            self.tag_combo.addItem(f"#{tag}", tag)
        self.tag_combo.setCurrentIndex(max(self.tag_combo.findData(wanted), 0))
        self.loading_view = False

    def refresh_library(self, *_):
        if hasattr(self, "history_page") and self.history_page.isVisible():
            self.history_page.refresh()
        if hasattr(self, "tabs"):
            self.update_game_cover()       # covers change through the library (fetch, picker, remove)
        if not hasattr(self, "tag_combo"):
            return
        self.find_copies()
        if self.tag_combo.count() != len(self.all_tags()) + 2:
            self.fill_tag_combo()
        text = self.search_edit.text().strip().lower()
        tag_filter = self.tag_combo.currentData()
        sort = self.sort_combo.currentData()
        sub = self.sub_combo.currentData()
        self.sub_combo.setVisible(sort == "folder")
        self.folder_order_button.setVisible(sort == "folder")
        cards = self.view_group.checkedButton().property("view") == "cards"
        size = self.cover_size()

        view = self.library_list
        # Same search/tag/sort/view as last time (a cover, name or play-time update): keep where the user
        # was scrolled to and what they had selected. A new view starts at the current game instead.
        state = (text, tag_filter, sort, sub, json.dumps(self.profiles.get("ui", {}).get("folder_order")), cards, size.width(), size.height(), json.dumps(self.filters()),
                 self.show_hidden)
        same_view = state == getattr(self, "library_state", None)
        self.library_state = state
        keep_scroll = view.verticalScrollBar().value() if same_view else None
        keep_selected = {it.data(Qt.UserRole) for it in view.selectedItems()} if same_view else set()
        view.setUpdatesEnabled(False)
        view.clear()
        if cards:
            view.setViewMode(QListWidget.IconMode)
            view.setResizeMode(QListWidget.Adjust)
            view.setMovement(QListWidget.Static)
            view.setWordWrap(True)
            view.setSpacing(4)                    # + the cards' own shadow margins: about 10 px between cards
            view.setGridSize(QSize())             # cards set their own size, so group headers can span a row
        else:
            view.setViewMode(QListWidget.ListMode)
            view.setWordWrap(False)
            view.setSpacing(1)
            view.setGridSize(QSize())
        view.setIconSize(size)
        # Smooth wheel: one notch (3 steps) moves about half a row, not 3 rows.
        view.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        row_h = getattr(self, "card_size", size).height() if cards else size.height() + 8
        view.verticalScrollBar().setSingleStep(max(6, row_h // 6))

        entries = []
        for entry in self.library.games.values():
            tags = entry.get("tags", [])
            if tag_filter == "__none__" and tags or tag_filter not in (None, "__none__") \
                    and tag_filter not in tags:
                continue
            if not self.passes_filters(entry):
                continue
            entries.append(entry)
        if text:        # after the filters: a game that isn't shown must not decide what counts as a typo
            hits = search.matches(text, [search.haystack(e, game_tags(e)) for e in entries])
            entries = [e for e, hit in zip(entries, hits) if hit]

        played = lambda e: -(e.get("last_played") or 0)     # noqa: E731
        if sort == "folder":
            groups = {}
            for e in entries:
                groups.setdefault(e.get("group", "?"), []).append(e)
            if sub == "added":
                self.fill_folder_dates(entries)
            when = lambda e: e.get("folder_date") or e.get("added") or 0        # noqa: E731
            name = lambda e: e["name"].lower()                                  # noqa: E731
            inner = {"played": lambda e: (played(e), name(e)),
                     "name": name,
                     "added": lambda e: (-when(e), name(e)),
                     "time": lambda e: (-(e.get("play_seconds") or 0), played(e)),
                     "rating": lambda e: (-int(e.get("rating") or 0), name(e))}[sub]
            ordered = [(g, sorted(groups[g], key=inner)) for g in sorted(groups, key=self.folder_key)]
        elif sort == "engine":
            groups = {}
            for e in entries:
                groups.setdefault(e.get("engine", "?").split(" · ")[0], []).append(e)
            ordered = [(g, sorted(groups[g], key=lambda e: e["name"].lower()))
                       for g in sorted(groups, key=str.lower)]
        elif sort == "tag":
            groups = {}
            for e in entries:
                for t in e.get("tags") or ["(untagged)"]:
                    groups.setdefault(t, []).append(e)
            ordered = [(g, sorted(groups[g], key=lambda e: e["name"].lower()))
                       for g in sorted(groups, key=lambda g: (g == "(untagged)", g.lower()))]
        elif sort == "added":
            self.fill_folder_dates(entries)
            when = lambda e: e.get("folder_date") or e.get("added") or 0        # noqa: E731
            groups = {}
            for e in entries:
                day = tr("Unknown")
                if when(e):
                    then = datetime.fromtimestamp(when(e))
                    day = f"{then:%Y-%m-%d} · {date_format(then, 'ddd')}"
                groups.setdefault(day, []).append(e)
            ordered = [(g, sorted(groups[g], key=lambda e: -when(e)))
                       for g in sorted(groups, reverse=True)]
        elif sort == "rating":
            groups = {}
            for e in entries:
                n = int(e.get("rating") or 0)
                groups.setdefault(n, []).append(e)
            ordered = [("★" * n + "☆" * (5 - n) if n else tr("Not rated"), sorted(groups[n], key=lambda e: e["name"].lower()))
                       for n in sorted(groups, reverse=True)]
        else:
            key = {"played": lambda e: (played(e), e["name"].lower()),
                   "time": lambda e: (-(e.get("play_seconds") or 0), played(e)),
                   "name": lambda e: e["name"].lower()}[sort]
            ordered = [(None, sorted(entries, key=key))]

        bold = QFont()
        bold.setBold(True)
        current = None
        reselect = []
        if cards:
            self.update_card_size()
        for group, members in ordered:
            if group is not None:
                header = QListWidgetItem(f"{group}   ({len(members)})")
                header.setFlags(Qt.NoItemFlags)
                if sort == "folder":
                    header.setData(FOLDER_ROLE, group)        # right-click: the folder's menu
                header.setFont(bold)
                header.setForeground(QColor(theme.color("accent_label")))
                if cards:                                  # a full-width row between the card rows
                    header.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    header.setSizeHint(QSize(self.header_width(), 28))
                view.addItem(header)
            for entry in members:
                item = QListWidgetItem()
                self.fill_library_item(item, entry, cards, sort, size)
                view.addItem(item)
                if current is None and self.game and entry["path"] == str(self.game):
                    current = item
                if entry["path"] in keep_selected:
                    reselect.append(item)
        if keep_scroll is None:
            if current is not None:
                view.setCurrentItem(current)          # scrolls to the current game
        else:
            view.setAutoScroll(False)                 # setting the current item must not scroll
            if reselect:
                for item in reselect:
                    item.setSelected(True)
                if current is not None:
                    view.setCurrentItem(current, QItemSelectionModel.NoUpdate)
            elif current is not None:
                view.setCurrentItem(current)
            view.setAutoScroll(True)
            view.doItemsLayout()                      # scroll range must be known before restoring
            bar = view.verticalScrollBar()
            bar.setValue(keep_scroll)
            QTimer.singleShot(0, lambda: bar.setValue(keep_scroll) if bar.value() != keep_scroll else None)
        view.setUpdatesEnabled(True)
        n_active = self.active_filter_count()
        self.filter_button.setText(tr("Filter ● {n_active}").format(n_active=n_active) if n_active else tr("Filter"))
        self.filter_button.setMinimumWidth(max(self.filter_button.minimumWidth(),
                                               self.filter_button.fontMetrics().horizontalAdvance(tr("Filter ● 99")) + 26))
        QTimer.singleShot(0, self.update_sticky_header)
        total = len(self.library.games)
        shown = len(entries)
        self.update_hero()
        self.update_search_count(shown, total)
        self.update_empty_box(shown, total)
        # The count is in the search field; the tab keeps one width so the tabs to its right never move.
        self.tabs.setTabText(self.tabs.indexOf(self.library_page), tr("Library"))

    # ------------------------------------------------------
    # Reviews: rating + notes + play info (Game tab)
    # ------------------------------------------------------

    def review_entry(self, create=False):
        if not self.game:
            return None
        entry = self.library.get(self.game)
        if entry is None and create and os.path.isfile(self.game):
            self.add_to_library(self.game)
            entry = self.library.get(self.game)
        return entry

    def load_review(self):
        if not hasattr(self, "notes_edit"):
            return
        self.save_notes()                       # pending text belongs to the previous game
        entry = self.review_entry()
        self.notes_game = self.game
        self.stars.setEnabled(self.game is not None)
        self.notes_edit.setEnabled(self.game is not None)
        self.stars.set_value(entry.get("rating") if entry else 0)
        self.show_game_status()
        self.notes_edit.blockSignals(True)
        self.notes_edit.setPlainText(entry.get("notes", "") if entry else "")
        self.notes_edit.blockSignals(False)
        self.update_play_info()

    def reload_review(self):
        """Show the current game's rating and notes again after they changed underneath (Find duplicate
        games); the notes typed were saved before that, so the editor's old text must not be saved back."""
        if hasattr(self, "notes_timer"):
            self.notes_timer.stop()
        self.notes_game = None
        self.load_review()

    def update_play_info(self):
        entry = self.review_entry()
        if not entry:
            self.hero_facts.setToolTip("")
            return
        parts = []
        if entry.get("first_played"):
            parts.append(tr("First {date_text}").format(date_text=date_text(entry['first_played'])))
        elif entry.get("last_played"):
            parts.append(tr("First: before tracking"))
        if entry.get("last_played"):
            parts.append(tr("last played {ago}").format(ago=date_text(entry['last_played'])))
        if entry.get("play_count"):
            parts.append(play_stats(entry))
        self.hero_facts.setToolTip(" · ".join(parts) if parts else tr("Never played"))

    def set_rating(self, n, entry=None):
        entry = entry or self.review_entry(create=True)
        if entry is None:
            return
        if n:
            entry["rating"] = int(n)
        else:
            entry.pop("rating", None)
        self.library.save()
        if self.game and entry["path"] == str(self.game):
            self.stars.set_value(n)
        self.update_library_entry(entry, ("rating",))

    def set_game_status(self, key, entries=None):
        """Library status (Not started / Playing / Completed / Dropped) of one or more games."""
        if entries is None:
            entry = self.review_entry(create=True)
            entries = [entry] if entry else []
        for entry in entries:
            entry["status"] = key
        if not entries:
            return
        self.library.save()
        if self.game and any(e["path"] == str(self.game) for e in entries):
            self.show_game_status()
        if len(entries) == 1:
            self.update_library_entry(entries[0], ("status",))
        else:
            self.refresh_library()

    def show_game_status(self):
        if hasattr(self, "hero_status"):
            self.update_status_chip()

    def notes_changed(self):
        self.notes_timer.start()

    def save_notes(self):
        if not hasattr(self, "notes_edit") or getattr(self, "notes_game", None) is None:
            return
        self.notes_timer.stop()
        entry = self.library.get(self.notes_game)
        text = self.notes_edit.toPlainText()
        if entry is None:
            if (not text.strip() or not os.path.isfile(self.notes_game)
                    or str(self.notes_game) in self.library.removed):
                return
            self.add_to_library(self.notes_game)
            entry = self.library.get(self.notes_game)
        if (entry.get("notes") or "") == text:
            return
        if text.strip():
            entry["notes"] = text
        else:
            entry.pop("notes", None)
        self.library.save()
        self.update_library_entry(entry, ("notes",))

    def edit_play_time(self, entry):
        dialog = PlayTimeDialog(self, entry)
        if dialog.exec() == QDialog.Accepted:
            entry["play_seconds"] = dialog.seconds()
            entry["play_count"] = dialog.sessions.value()
            self.library.save()
            self.refresh_library()
            self.update_play_info()
            self.set_status(tr("Play time of {name} set to {duration_text}"
                            ).format(name=entry['name'], duration_text=duration_text(entry['play_seconds'])), "ok")
        dialog.deleteLater()

    def export_library_dialog(self):
        games = self.library.history_entries()
        reviewed = [e for e in games if e.get("rating") or (e.get("notes") or "").strip()]
        ui = self.profiles.setdefault("ui", {})
        dialog = ExportDialog(self, len(games), len(reviewed), ui.get("export_format"))
        accepted = dialog.exec() == QDialog.Accepted
        only, fmt, label = dialog.which.currentIndex() == 1, dialog.format.currentData(), dialog.format.currentText()
        dialog.deleteLater()
        if not accepted:
            return
        chosen = reviewed if only else games
        stem = "game-reviews" if only else "game-library"
        folder = Path(ui["export_path"]).parent if ui.get("export_path") else HOME
        start = str(folder / f"{stem}-{datetime.now():%Y-%m-%d}.{fmt}")
        path, _ = QFileDialog.getSaveFileName(self, tr("Export library"), start, f"{label} (*.{fmt})")
        if not path:
            return
        if Path(path).suffix.lower() != f".{fmt}":          # "games 16.12" is a name, not a file type
            typed, n = path, 2
            path = f"{typed}.{fmt}"
            while os.path.exists(path):                     # the save window only asked about the typed name
                path, n = f"{typed} ({n}).{fmt}", n + 1
        try:
            n = export_reviews(path, chosen, "Game reviews" if only else "Game library")
        except OSError as error:
            QMessageBox.warning(self, tr("Export failed"), str(error))
            return
        ui["export_path"] = path
        ui["export_format"] = fmt
        write_json(PROFILES_FILE, self.profiles)
        self.set_status(tr("Exported {n} game{s} to {short_path}"
                        ).format(n=n, s='s' * (n != 1), short_path=short_path(path)), "ok")

    def play_report(self):
        self.history_page.report.anchor = datetime.now()
        self.history_page.show_view(1)
        self.tabs.setCurrentWidget(self.history_page)

    def history_cleared(self, ok):
        self.refresh_library()
        self.fill_game_combo_keep()
        if self.game:
            self.update_play_info()
        self.undo_action.setEnabled(bool(self.library.undo))
        if ok:
            self.set_status(tr("Removed from history"), "ok")
        else:
            self.set_status(tr("The history could not be fully removed: a file can't be written"), "bad")

    # ------------------------------------------------------
    # Hidden games, filters, random pick, tag preferences
    # ------------------------------------------------------

    def set_hidden(self, entries, hide):
        for e in entries:
            if hide:
                e["hidden"] = True
            else:
                e.pop("hidden", None)
        self.library.save()
        self.refresh_library()
        n = len(entries)
        self.set_status((tr("Hid {n} game{s} (Filter → Show hidden games)").format(n=n, s='s' * (n > 1)) if hide
                         else tr("{n} game{s} visible again").format(n=n, s='s' * (n > 1))), "ok")

    def filters(self):
        f = self.profiles.setdefault("ui", {}).setdefault("filters", {})
        f.setdefault("played", "")           # "", "played", "unplayed"
        f.setdefault("only", [])             # rated, notes, missing, liked
        f.setdefault("engines", [])
        f.setdefault("status", [])           # lib.STATUSES keys
        f.setdefault("hide_disliked", False)
        return f

    def active_filter_count(self):
        f = self.filters()
        return (bool(f["played"]) + len(f["only"]) + bool(f["engines"]) + bool(f["status"])
                + bool(f["hide_disliked"])
                + bool(self.show_hidden))

    @staticmethod
    def engine_family(entry):
        return (entry.get("engine") or "?").split(" · ")[0]

    def passes_filters(self, e):
        f = self.filters()
        if e.get("hidden") and not self.show_hidden:
            return False
        if f["played"] == "played" and not (e.get("play_count") or e.get("last_played")):
            return False
        if f["played"] == "unplayed" and (e.get("play_count") or e.get("last_played")):
            return False
        only = f["only"]
        if "rated" in only and not e.get("rating"):
            return False
        if "notes" in only and not (e.get("notes") or "").strip():
            return False
        if "missing" in only and os.path.isfile(e["path"]):
            return False
        if "vr_simulator" in only and engines.VR_SIMULATOR not in (e.get("engine") or "").split(" · "):
            return False
        liked, disliked = self.tag_marks(e)
        if "liked" in only and not liked:
            return False
        if f["hide_disliked"] and disliked:
            return False
        if f["engines"] and self.engine_family(e) not in f["engines"]:
            return False
        if f["status"] and lib.status_of(e) not in f["status"]:
            return False
        return True

    def build_filter_menu(self):
        m = self.filter_menu
        m.clear()
        f = self.filters()
        games = list(self.library.games.values())

        def toggle(text, checked, slot, count=None):
            act = m.addAction(text + (f"   ({count})" if count is not None else ""))
            act.setCheckable(True)
            act.setChecked(checked)
            act.toggled.connect(slot)
            return act

        def changed():
            write_json(PROFILES_FILE, self.profiles)
            self.refresh_library()

        def set_played(value, on):
            f["played"] = value if on else ""
            changed()

        def set_only(key, on):
            f["only"] = [k for k in f["only"] if k != key] + ([key] if on else [])
            changed()

        def set_engine(name, on):
            f["engines"] = [k for k in f["engines"] if k != name] + ([name] if on else [])
            changed()

        def set_status_filter(key, on):
            f["status"] = [k for k in f["status"] if k != key] + ([key] if on else [])
            changed()

        def set_flag(key, on):
            f[key] = on
            changed()

        def set_show_hidden(on):
            self.show_hidden = on
            self.refresh_library()

        played = sum(1 for e in games if e.get("play_count") or e.get("last_played"))
        m.addSection(tr("Show only"))
        toggle(tr("Unplayed"), f["played"] == "unplayed", lambda on: set_played("unplayed", on), len(games) - played)
        toggle(tr("Played"), f["played"] == "played", lambda on: set_played("played", on), played)
        toggle(tr("Rated ★"), "rated" in f["only"], lambda on: set_only("rated", on),
               sum(1 for e in games if e.get("rating")))
        toggle(tr("With notes 📝"), "notes" in f["only"], lambda on: set_only("notes", on),
               sum(1 for e in games if (e.get("notes") or "").strip()))
        toggle(tr("With a liked tag ♥"), "liked" in f["only"], lambda on: set_only("liked", on))
        toggle(tr("Exe missing ⚠"), "missing" in f["only"], lambda on: set_only("missing", on),
               sum(1 for e in games if not os.path.isfile(e["path"])))
        sim = sum(1 for e in games if engines.VR_SIMULATOR in (e.get("engine") or "").split(" · "))
        act = toggle(tr("VR games playable without a headset 🥽"), "vr_simulator" in f["only"],
                     lambda on: set_only("vr_simulator", on), sim)
        act.setToolTip(tr("Unity VR games that ship Unity's built-in VR simulator: with VR mode Off they can "
                          "start it and play on the desktop (W A S D, right-drag to look, click to select). "
                          "Library → ⋯ → Re-detect engines finds it in games added before."))
        m.addSection(tr("Status"))
        for key, name in lib.STATUSES:
            toggle(name, key in f["status"], lambda on, key=key: set_status_filter(key, on),
                   sum(1 for e in games if lib.status_of(e) == key))
        m.addSection(tr("Engine"))
        counts = {}
        for e in games:
            counts[self.engine_family(e)] = counts.get(self.engine_family(e), 0) + 1
        for name in sorted(counts, key=lambda n: (-counts[n], n.lower())):
            toggle(name, name in f["engines"], lambda on, name=name: set_engine(name, on), counts[name])
        m.addSection(tr("More"))
        toggle(tr("Hide games with a disliked tag ✕"), f["hide_disliked"], lambda on: set_flag("hide_disliked", on))
        toggle(tr("Show hidden games"), self.show_hidden, set_show_hidden,
               sum(1 for e in games if e.get("hidden")))
        hidden = [e for e in games if e.get("hidden")]
        if hidden:
            m.addAction(menu_icon("eye"), tr("Unhide all {count} hidden games").format(count=len(hidden)), lambda: self.set_hidden(hidden, False))
        m.addSeparator()
        clear = m.addAction(tr("Clear all filters"))
        clear.setEnabled(self.active_filter_count() > 0)
        clear.triggered.connect(self.clear_filters)

    def clear_filters(self):
        self.profiles.setdefault("ui", {})["filters"] = {}
        self.show_hidden = False
        write_json(PROFILES_FILE, self.profiles)
        self.refresh_library()

    def random_game(self):
        view = self.library_list
        items = [view.item(i) for i in range(view.count()) if view.item(i).data(Qt.UserRole)
                 and os.path.isfile(view.item(i).data(Qt.UserRole))]
        if not items:
            self.set_status(tr("No games shown to pick from"), "warn")
            return
        current = view.currentItem()
        pool = [i for i in items if i is not current] or items
        item = random.choice(pool)
        view.clearSelection()
        view.setCurrentItem(item)
        view.scrollToItem(item, QAbstractItemView.PositionAtCenter)
        self.select_game(item.data(Qt.UserRole))
        entry = self.library.get(item.data(Qt.UserRole))
        self.set_status(tr("🎲 {value} — press Launch to play"
                        ).format(value=entry['name'] if entry else tr('Picked')), "ok")

    def tag_prefs(self):
        tp = self.profiles.setdefault("ui", {}).setdefault("tag_prefs", {})
        return ({t.lower() for t in tp.get("liked", [])}, {t.lower() for t in tp.get("disliked", [])})

    def tag_marks(self, entry):
        liked, disliked = self.tag_prefs()
        if not liked and not disliked:
            return [], []
        tags = game_tags(entry)
        return [t for t in tags if t.lower() in liked], [t for t in tags if t.lower() in disliked]

    def edit_tag_prefs(self):
        counts = {}
        for e in self.library.games.values():
            for t in game_tags(e):
                key = next((k for k in counts if k.lower() == t.lower()), t)
                counts[key] = counts.get(key, 0) + 1
        if not counts:
            QMessageBox.information(self, tr("Tag preferences"), tr("No tags yet: add tags (right-click → Tags…) or "
                                                                "let the library fetch site tags first."))
            return
        tp = self.profiles.setdefault("ui", {}).setdefault("tag_prefs", {})
        dialog = TagPrefsDialog(self, counts, tp.get("liked", []), tp.get("disliked", []))
        if dialog.exec() == QDialog.Accepted:
            tp["liked"], tp["disliked"] = dialog.result_lists()
            write_json(PROFILES_FILE, self.profiles)
            self.refresh_library()
            self.set_status(tr("Tag preferences saved: {count} liked, {count2} disliked"
                            ).format(count=len(tp['liked']), count2=len(tp['disliked'])), "ok")
        dialog.deleteLater()

    # ------------------------------------------------------
    # Name cleanup rules
    # ------------------------------------------------------

    def derive_name(self, entry, rules):
        saved = list(lib.NAME_RULES)
        lib.NAME_RULES[:] = rules
        try:
            return lib.entry_name(entry, self.group_dir(entry))
        finally:
            lib.NAME_RULES[:] = saved

    def rederive_names(self):
        changed = False
        for entry in self.library.games.values():
            # (a game on a disk that is not there can't show its title now: it keeps the name it has)
            if not entry.get("custom_name") and (entry.get("site_name") or os.path.isfile(entry["path"])):
                name = lib.entry_name(entry, self.group_dir(entry))
                if name != entry["name"]:
                    entry["name"] = name
                    changed = True
        return changed

    def edit_name_rules(self):
        entries = [e for e in self.library.games.values() if not e.get("custom_name")]
        dialog = NameRulesDialog(self, self.profiles.get("ui", {}).get("name_rules", []), entries, self.derive_name)
        if dialog.exec() == QDialog.Accepted:
            rules = dialog.rules()
            self.profiles.setdefault("ui", {})["name_rules"] = rules
            write_json(PROFILES_FILE, self.profiles)
            lib.NAME_RULES[:] = rules
            before = {e["path"]: e["name"] for e in self.library.games.values()}
            if self.rederive_names():
                self.library.save()
            n = sum(1 for e in self.library.games.values() if before.get(e["path"]) != e["name"])
            self.refresh_library()
            self.fill_game_combo_keep()
            self.set_status(tr("Name rules saved · {n} games renamed").format(n=n), "ok")
        dialog.deleteLater()

    # ------------------------------------------------------
    # Sticky group header (library list view)
    # ------------------------------------------------------

    @staticmethod
    def group_dir(entry):
        """The dated folder a game was found in (None when it no longer exists)."""
        return lib.group_path(entry.get("group", ""))

    def game_folder(self, entry):
        """The game's own top folder: the first folder under its dated group folder, else the exe's folder."""
        exe = Path(entry["path"])
        group_dir = lib.group_path(entry.get("group", ""))
        try:
            rel = exe.relative_to(group_dir) if group_dir else Path()
            if group_dir and len(rel.parts) > 1:
                return group_dir / rel.parts[0]
        except ValueError:
            pass
        return exe.parent

    def fill_folder_dates(self, entries):
        """entry["folder_date"] = creation time of the game's folder (stat %W; modified time if unknown).
        One `stat` call in a worker thread for every game that has no date yet; kept in the library, and the
        list is sorted again when the dates arrive."""
        todo = [e for e in entries if not e.get("folder_date") and not e.get("folder_date_tried")]
        if not todo or getattr(self, "dates_busy", False):
            return
        self.dates_busy = True
        folders = {e["path"]: self.game_folder(e) for e in todo}

        def work():
            existing = sorted({str(f) for f in folders.values() if os.path.isdir(f)})
            born = {}
            if WINDOWS:
                for folder in existing:
                    try:
                        born[folder] = int(os.stat(folder).st_birthtime)
                    except (OSError, AttributeError):
                        pass
            elif existing:
                try:
                    out = subprocess.run(["stat", "--printf", "%W %Y %n\\0", "--", *existing],
                                         capture_output=True, text=True, timeout=20).stdout
                    for record in out.split("\0"):          # a folder name may contain a newline
                        try:
                            w, y, name = record.split(" ", 2)
                            born[name] = int(w) if int(w) > 0 else int(y)
                        except ValueError:
                            continue
                except (OSError, subprocess.SubprocessError):
                    pass
            return born

        def done(born):
            self.dates_busy = False
            if isinstance(born, Exception):
                born = {}
            now = time.time()
            for e in todo:
                date = born.get(str(folders[e["path"]]))
                if date:
                    e["folder_date"] = date
                else:
                    e["folder_date_tried"] = now        # no date: don't ask again on every refresh
            self.library.save()
            if self.sort_combo.currentData() == "added" or (
                    self.sort_combo.currentData() == "folder" and self.sub_combo.currentData() == "added"):
                self.refresh_library()

        bridge().run(work, done)

    def update_sticky_header(self, *_):
        view = self.library_list
        label = self.sticky
        if view.viewMode() != QListWidget.ListMode or view.count() == 0:
            label.hide()
            return
        index = view.indexAt(QPoint(6, 2))
        row = index.row() if index.isValid() else -1
        if row <= 0:
            label.hide()
            return
        header = None
        for r in range(row, -1, -1):
            it = view.item(r)
            if not it.data(Qt.UserRole) and not (it.flags() & Qt.ItemIsSelectable):
                header = it
                break
        if header is None or view.visualItemRect(header).top() >= 0:
            label.hide()
            return
        win = QColor(QApplication.palette().window().color())
        win.setAlphaF(0.94)
        sheet = (("background: rgba({red},{green},{blue},{alphaF:.2f});color: {name}; font-weight: "
                    "600;padding: 3px 6px; border-bottom: 1px solid {color};").format(red=win.red(), green=win.green(), blue=win.blue(), alphaF=win.alphaF(), name=theme.color("accent_label"), color=theme.color('border_subtle')))
        if label.styleSheet() != sheet:
            label.setStyleSheet(sheet)
        label.setText(header.text())
        h = label.sizeHint().height()
        # the next group's header pushes this one up instead of hiding under it
        top = 0
        for r in range(row + 1, view.count()):
            it = view.item(r)
            if not it.data(Qt.UserRole) and not (it.flags() & Qt.ItemIsSelectable):
                top = min(0, view.visualItemRect(it).top() - h)
                break
            if view.visualItemRect(it).top() > h:
                break
        label.setGeometry(0, top, view.viewport().width(), h)
        label.show()
        label.raise_()

    def library_clicked(self, item):
        """A click only picks the game (the page opens on a double-click). Ctrl/Shift-clicks select several."""
        path = item.data(Qt.UserRole)
        if not (path and os.path.isfile(path)):
            return
        if QApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
            return
        if str(self.game) != path:
            self.select_game(path)

    def library_current_changed(self, item, _previous=None):
        """Moving through the list with the keyboard picks the game too (a click goes to library_clicked).
        Only while the list has focus: rebuilding the list also moves its current item."""
        path = item.data(Qt.UserRole) if item else None
        if (path and self.library_list.hasFocus() and str(self.game) != path
                and os.path.isfile(path)):
            self.select_game(path)

    def library_double_clicked(self, item):
        """A double-click opens the game's page (Launch is on the page and in the right-click menu)."""
        path = item.data(Qt.UserRole)
        if path and os.path.isfile(path):
            self.open_game_page(path)

    def library_launch(self, item):
        path = item.data(Qt.UserRole)
        if path and os.path.isfile(path):
            self.select_game(path)
            self.launch_game()

    def header_group(self, item):
        """The library folder (group) a header row in the "folder" sort stands for, else None."""
        return item.data(FOLDER_ROLE) if item is not None else None

    def folder_menu(self, group):
        """Right-click on a folder's name (library sorted by folder)."""
        menu = QMenu(self)
        menu.addAction(menu_icon("save"), tr("Get saves for this folder…"), lambda: self.get_all_saves(group))
        return menu

    def library_menu(self, position):
        item = self.library_list.itemAt(position)
        path = item.data(Qt.UserRole) if item else None
        group = self.header_group(item)
        if not path and group is not None:
            self.folder_menu(group).exec(self.library_list.viewport().mapToGlobal(position))
            return
        if not path:
            return
        entry = self.library.get(path)
        selected = [self.library.get(i.data(Qt.UserRole)) for i in self.library_list.selectedItems()
                    if i.data(Qt.UserRole)]
        if entry not in selected:
            selected = [entry]
        menu = QMenu(self)
        hide_all = not all(e.get("hidden") for e in selected)
        hide_text = (tr("Hide") if hide_all else tr("Unhide")) + (" " + tr("{count} games").format(count=len(selected)) if len(selected) > 1 else "")
        if len(selected) > 1:
            menu.addAction(menu_icon("tag"), tr("Tags for {count} games…").format(count=len(selected)), lambda: self.edit_tags(selected))
            self.add_status_menu(menu, selected)
            menu.addAction(menu_icon("eye-off" if hide_all else "eye"), hide_text,
                           lambda: self.set_hidden(selected, hide_all))
            menu.addAction(menu_icon("trash"), tr("Remove {count} games from library…"
                                               ).format(count=len(selected)),
                           lambda: self.remove_entries(selected))
            menu.exec(self.library_list.viewport().mapToGlobal(position))
            return
        menu.addAction(menu_icon("play"), tr("Launch"), lambda: self.library_launch(item))
        self.add_launch_with_menu(menu, path)
        self.add_name_menu(menu, entry)
        menu.addAction(menu_icon("tag"), tr("Tags…"), lambda: self.edit_tags([entry]))
        self.add_status_menu(menu, [entry])
        rate = menu.addMenu(menu_icon("star"), tr("Rating"))
        for n in range(6):
            act = rate.addAction(("★" * n + "☆" * (5 - n)) if n else tr("No rating"),
                                 lambda n=n: self.set_rating(n, entry))
            act.setCheckable(True)
            act.setChecked(int(entry.get("rating") or 0) == n)
        menu.addAction(menu_icon("clock"), tr("Edit play time…"), lambda: self.edit_play_time(entry))
        menu.addAction(menu_icon("eye-off" if hide_all else "eye"), hide_text,
                       lambda: self.set_hidden([entry], hide_all))
        if self.copies_of(entry):
            self.fill_copies_menu(menu.addMenu(menu_icon("copy"), tr("{count} copies").format(
                count=len(self.copies_of(entry)) + 1)), entry)
        menu.addSeparator()
        menu.addAction(menu_icon("image"), tr("Find cover && name…"), lambda: self.find_cover(entry))
        self.add_wrong_cover(menu, entry)
        if (entry.get("cover_page") or {}).get("link") and self.library.cover(path):
            menu.addAction(menu_icon("globe"), tr("Open the cover's page ↗"),
                           lambda: open_private(entry["cover_page"]["link"]))
        menu.addAction(menu_icon("save"), tr("Find save game…"), lambda: self.find_saves(entry))
        if self.library.cover(path):
            menu.addAction(menu_icon("image-off"), tr("Remove cover"), lambda: self.remove_cover(entry))
        menu.addSeparator()
        if os.path.isfile(path):
            menu.addAction(menu_icon("folder-open"), tr("Open game folder"), lambda: open_path(Path(path).parent))
        else:
            menu.addAction(menu_icon("file-search"), tr("Locate exe… (game was moved)"), lambda: self.locate_exe(entry))
        menu.addAction(menu_icon("trash"), tr("Remove from library…"), lambda: self.remove_entries([entry]))
        menu.exec(self.library_list.viewport().mapToGlobal(position))

    def add_status_menu(self, menu, entries):
        sub = menu.addMenu(menu_icon("circle-check"), tr("Status"))
        current = {lib.status_of(e) for e in entries}
        for key, name in lib.STATUSES:
            act = sub.addAction(name, lambda key=key: self.set_game_status(key, entries))
            act.setCheckable(True)
            act.setChecked(current == {key})

    def edit_tags(self, entries):
        dialog = TagDialog(self, entries, self.all_tags())
        accepted = dialog.exec() == QDialog.Accepted
        if accepted:
            dialog.apply(entries)
        dialog.deleteLater()
        self.library.save()          # keeps fetched site tags even on Cancel
        if accepted:
            self.fill_tag_combo()
            self.refresh_library()

    def rename_entry(self, entry):
        name, ok = QInputDialog.getText(self, tr("Rename"), tr("Name:"), text=entry["name"])
        if ok and name.strip():
            entry["name"] = name.strip()
            entry["custom_name"] = True
            self.library.save()
            self.refresh_library()
            self.fill_game_combo_keep()

    def ai_names(self, entries=None, manual=False):
        """Romaji titles -> English with the Ask AI helper (opencode), in one batch.

        Automatic after a fetch when the helper is installed; manual from the menus.
        """
        if getattr(self, "ai_names_busy", False):
            if manual:
                self.set_status(tr("The AI helper is busy, try again in a moment"), "info")
            return
        if entries is None:
            entries = [e for e in self.library.games.values()
                       if e.get("site_name_romaji") and not e.get("custom_name")
                       and (manual or not e.get("ai_name_tried"))]
        entries = [e for e in entries if e.get("site_name") or e.get("name")]
        if not entries:
            if manual:
                self.set_status(tr("No romaji names left to translate"), "info")
            return
        opencode = ocsetup.find()
        if not opencode:
            if manual:
                self.set_status(tr("AI translation needs the Ask AI helper: open Diagnose → Ask AI once to set "
                                   "it up"),
                                "warn")
            return
        model = self.profiles.get("ui", {}).get("ai_model") or AI_DEFAULT_MODEL
        titles = []
        for n, e in enumerate(entries, 1):
            latin = list(e.get("name_latin") or [])
            machine = e.get("site_name_source") == "machine translation"
            own = None if machine or covers.has_japanese(e["name"]) or e.get("site_name") else e["name"]
            for t in (None if machine else e.get("site_name"), e.get("name_romaji"), own):
                if t and t not in latin and not covers.has_japanese(t):
                    latin.append(t)
            japanese = e.get("name_original") or (e["name"] if covers.has_japanese(e["name"]) else None)
            titles.append({"id": n, "japanese": japanese, "site_titles": latin[:4]})
        self.ai_names_busy = True
        custom_at_start = {id(e): bool(e.get("custom_name")) for e in entries}
        self.set_status(tr("Getting translated names for {count} games with AI ({model})…"
                        ).format(count=len(titles), model=model), "info")

        def finished(result):
            self.ai_names_busy = False
            now = time.time()
            for e in entries:
                e["ai_name_tried"] = now
            if isinstance(result, Exception):
                self.library.save()
                self.set_status(tr("AI name translation failed: {result}").format(result=result), "bad")
                QTimer.singleShot(0, self.ai_words)
                return
            done = 0
            for n, e in enumerate(entries, 1):
                english = result.get(str(n))
                if not covers.usable_translation(english):
                    continue
                if self.library.games.get(e["path"]) is not e:
                    continue                    # removed (or replaced) while the AI ran
                if e.get("custom_name") and not custom_at_start[id(e)]:
                    continue                    # renamed by hand while the AI ran: keep the user's name
                if e.get("site_name_source") != "machine translation" and e.get("site_name"):
                    e["name_romaji"] = e["site_name"]
                e["site_name"] = english
                e["site_name_source"] = "AI translation"
                e.pop("site_name_romaji", None)
                e.pop("custom_name", None)
                e["name"] = lib.entry_name(e)
                done += 1
            self.library.save()
            self.refresh_library()
            self.fill_game_combo_keep()
            self.set_status(tr("AI translated the names of {done}/{count} games (check them: right-click → "
                               "Name)").format(done=done, count=len(entries)), "ok")
            QTimer.singleShot(0, self.ai_words)

        bridge().run(lambda: ai_translate_titles(opencode, model, titles), finished)

    AI_WORDS_BATCH = 40

    @staticmethod
    def ai_word_titles(entry):
        names = (entry.get("name"), entry.get("name_original"), entry.get("name_romaji"))
        return list(dict.fromkeys(t for t in names if t))

    def ai_words(self):
        """Extra words to search by (nicknames, genre…) from the Ask AI helper: only titles are sent, one batch
        at a time, again when a game's titles change. Off unless switched on in Settings."""
        if not self.profiles.get("ui", {}).get("ai_words") or getattr(self, "ai_names_busy", False) \
                or self.cover_job:                  # names still being looked up: cover_all_done calls again
            return
        entries = [e for e in self.library.games.values()
                   if e.get("keywords_for") != self.ai_word_titles(e)][:self.AI_WORDS_BATCH]
        opencode = entries and ocsetup.find()
        if not opencode:
            return
        model = self.profiles.get("ui", {}).get("ai_model") or AI_DEFAULT_MODEL
        titles = [{"id": n, "titles": self.ai_word_titles(e)} for n, e in enumerate(entries, 1)]
        self.ai_names_busy = True
        self.set_status(tr("Getting AI search words for {count} games ({model})…"
                        ).format(count=len(entries), model=model), "info")

        def finished(result):
            self.ai_names_busy = False
            if not isinstance(result, Exception) and not result:
                result = RuntimeError(tr("the answer named none of the games"))
            if isinstance(result, Exception):        # not marked: asked again at the next start
                self.set_status(tr("AI search words failed: {result}").format(result=result), "warn")
                return
            done = 0
            for asked, (n, e) in zip(titles, enumerate(entries, 1)):
                if str(n) in result:
                    e["keywords"], e["keywords_for"] = result[str(n)], asked["titles"]
                    done += 1
            self.library.save()
            self.refresh_library()
            self.set_status(tr("AI search words added for {done} games").format(done=done), "ok")
            QTimer.singleShot(0, self.ai_next)

        bridge().run(lambda: ai_search_words(opencode, model, titles), finished)

    def ai_next(self):
        """Between two batches of search words: names that arrived meanwhile go first."""
        self.ai_names()
        self.ai_words()

    def folder_name(self, entry):
        return lib.display_name(entry["path"], self.group_dir(entry))

    def add_name_menu(self, menu, entry):
        """Name ▸ submenu: every choice shows the name it would give."""
        sub = menu.addMenu(menu_icon("pencil"), tr("Name"))
        current = entry["name"]
        short = lambda t: t if len(t) <= 50 else t[:48] + "…"     # noqa: E731
        if entry.get("site_name"):
            site = lib.title_name(entry["site_name"])
            how = entry.get("site_name_source", "site")
            if site != current or entry.get("custom_name"):
                sub.addAction(tr("Use site title ({how}): {short}").format(how=how, short=short(site)),
                              lambda: self.set_name(entry, site, follow_site=True))
            else:
                sub.addAction(tr("✓ Site title ({how})").format(how=how)).setEnabled(False)
        folder = self.folder_name(entry)
        if folder != current:
            sub.addAction(tr("Use folder name: {short}").format(short=short(folder)), lambda: self.set_name(entry, folder))
        original = entry.get("name_original")
        if original and original != current:
            sub.addAction(tr("Use original title: {short}").format(short=short(original)), lambda: self.set_name(entry, original))
        english_source = entry.get("site_name_source") in ("Steam", "F95zone", "machine translation")
        if covers.has_japanese(current) or (original and not english_source):
            sub.addAction(menu_icon("languages"), tr("Machine-translate the name"),
                          lambda: self.translate_name(entry, current if covers.has_japanese(current)
                                                      else original))
        if entry.get("name_romaji") and entry["name_romaji"] != current:
            sub.addAction(tr("Use romaji title: {short}").format(short=short(entry['name_romaji'])),
                          lambda: self.set_name(entry, lib.title_name(entry["name_romaji"])))
        if not covers.has_japanese(current) and entry.get("site_name_source") not in STORE_SOURCES:
            sub.addAction(menu_icon("sparkles"), tr("Translate the name with AI"), lambda: self.ai_names([entry], manual=True))
        sub.addSeparator()
        sub.addAction(tr("Type a name…"), lambda: self.rename_entry(entry))
        sub.addAction(menu_icon("refresh-cw"), tr("Look up the site title again"), lambda: self.lookup_name(entry))

    def set_name(self, entry, name, follow_site=False):
        entry["name"] = name
        if follow_site:
            entry.pop("custom_name", None)
        else:
            entry["custom_name"] = True
        self.library.save()
        self.refresh_library()
        self.fill_game_combo_keep()
        self.set_status(tr("Renamed to: {name}").format(name=name), "ok")

    def translate_name(self, entry, text):
        self.set_status(tr("Translating the name…"), "info")

        def finished(result):
            if isinstance(result, Exception) or not result:
                self.set_status(tr("Translation failed: {value}").format(value=result or tr('no result')), "bad")
            else:
                self.set_name(entry, lib.title_name(result))
        bridge().run(lambda: covers.translate(text), finished)

    def lookup_name(self, entry):
        """Forget the old lookup and the manual rename, then search the sites again."""
        for key in ("custom_name", "site_name", "site_name_source", "site_name_tried", "title_v",
                    "site_name_romaji", "ai_name_tried", "name_romaji"):
            entry.pop(key, None)
        self.set_status(tr("Looking up the site title for {name}…").format(name=entry['name']), "info")
        self.auto_covers([entry], force=True)

    def remove_entries(self, entries, ask=True, before=None):
        """Remove games from the library (covers stay, so re-adding a game brings its cover back). Library ⋯ →
        Undo remove puts them back with ratings, notes and play time. The files stay unless the user ticks
        "Delete the game files" (moved to the trash; see delete_game_files)."""
        if not entries:
            return
        self.save_notes()                  # notes typed in the last moment are part of the history
        delete = False
        if ask:
            kept = sum(1 for e in entries if e.get("rating") or (e.get("notes") or "").strip()
                       or e.get("play_seconds"))
            names = "\n".join("• " + covers.no_markup(e["name"]) for e in entries[:8]) + ("\n…" if len(entries) > 8 else "")
            extra = (tr("\n\nWith a rating, notes or play time: {kept}. That stays in History and comes "
                        "back if the game is added again.").format(kept=kept) if kept else "")
            if before is not None:             # a copy of a game: only what surely is a save is offered for copying
                extra += "\n\n" + tr("If you delete the files too, saves Chira does not recognise go to the trash with them.")
            box = QMessageBox(QMessageBox.Warning, tr("Remove from library"),
                              tr("Remove {count} game{s} from the library?\n\n{names}{extra}"
                              ).format(count=len(entries), s='s' * (len(entries) > 1), names=names, extra=extra), parent=self)
            remove = yes_no_buttons(box, tr("Remove"), tr("Keep"), danger=True)
            check = QCheckBox(tr("Delete the game files (moved to the trash)"))
            check.setToolTip(tr("Also moves each game's folder to the trash, for games inside your games folders. "
                                "Undo remove does not bring files back."))
            pal = check.palette()
            pal.setColor(QPalette.WindowText, QColor(theme.color("danger_text")))
            check.setPalette(pal)
            box.setCheckBox(check)
            box.exec()
            delete = check.isChecked()
            agreed = box.clickedButton() is remove
            box.deleteLater()
            if not agreed:
                return
        if before is not None and before() is False:
            return                         # (a copy of a game: its saves and history move first, once the user agreed)
        if not self.library.archive(entries):
            self.set_status(tr("Nothing removed: the history file can't be written"), "bad")
            return
        # the entries themselves (late fetch results still land), saved: Undo remove works after a restart too
        self.library.undo = list(entries)
        for e in entries:
            self.library.games.pop(e["path"], None)
            self.library.removed.add(e["path"])
        removed = {e["path"] for e in entries}
        if getattr(self, "notes_game", None) is not None and str(self.notes_game) in removed:
            self.notes_timer.stop()                  # unsaved notes of a removed game must not re-add it
            self.notes_game = None
        self.library.save()
        self.refresh_library()
        self.fill_game_combo_keep()
        self.undo_action.setEnabled(True)
        self.set_status(tr("Removed {count} game{s} · Library ⋯ → Undo remove"
                        ).format(count=len(entries), s='s' * (len(entries) > 1)), "ok")
        if delete:
            self.delete_game_files(entries)

    # ------------------------------------------------------
    # Copies of one game (chira_dupes): badge, game page, right-click
    # ------------------------------------------------------

    def find_copies(self):
        """Who has copies, for the whole library: {path: [entries, itself included]} (about 10 ms for 180 games)."""
        skip = self.profiles.get("ui", {}).get("not_duplicates", [])
        self.copies = {e["path"]: group for group in dupes.groups(self.library.games.values(), skip) for e in group}

    def copies_of(self, entry):
        """The other entries that are the same game."""
        return [e for e in getattr(self, "copies", {}).get(entry["path"], [])
                if e["path"] != entry["path"] and self.library.get(e["path"]) is e]

    def copy_label(self, entry):
        version = dupes.version(entry)
        folder = short_path(self.game_folder(entry))
        parts = [tr("Version {version}").format(version=version) if version else "",
                 folder if len(folder) <= 60 else folder[:28] + "…" + folder[-31:],
                 duration_text(entry.get("play_seconds") or 0),
                 "" if os.path.isfile(entry["path"]) else tr("⚠ exe missing")]
        return "  ·  ".join(p for p in parts if p).replace("&", "&&")

    def fill_copies_menu(self, menu, entry):
        """Every copy (a click opens its page), then remove one, or say they are different games."""
        for old in menu.findChildren(QMenu):
            old.deleteLater()               # clear() leaves submenus behind
        menu.clear()
        others = self.copies_of(entry)
        group = sorted([entry, *others], key=lambda e: e["path"].lower())
        for e in group:
            action = menu.addAction(self.copy_label(e), lambda e=e: self.open_game_page(e["path"]))
            action.setCheckable(True)
            action.setChecked(e is entry)
            action.setToolTip(e["path"])
            action.setEnabled(e is entry or os.path.isfile(e["path"]))
        menu.addSeparator()
        remove = menu.addMenu(menu_icon("trash"), tr("Remove a copy"))
        for e in group:
            remove.addAction(self.copy_label(e),
                             lambda e=e: self.remove_copy(e, [x for x in group if x is not e], None if e is entry else entry))
        menu.addAction(menu_icon("x"), tr("Not the same game"), lambda: self.not_the_same_game(group))

    def not_the_same_game(self, group):
        self.profiles.setdefault("ui", {}).setdefault("not_duplicates", []).append(dupes.group_key(group))
        write_json(PROFILES_FILE, self.profiles)
        self.refresh_library()
        self.update_hero()

    def remove_copy(self, gone, others, keep=None, ask=True):
        """Remove one copy (the usual Remove question, with Delete the game files); its rating, notes, status, tags
        and play time go to keep: given, the only other copy, or the user's pick. True when it was removed."""
        keep = keep or self.pick_keep(gone, others)
        if keep is None:
            return False
        self.save_notes()                   # the notes being typed belong to the copy shown, before anything moves
        shown = bool(self.game) and str(self.game) == gone["path"]      # removing switches to some other game
        copy = lambda data: json.loads(json.dumps(data))                 # noqa: E731
        merged = {}

        def merge():
            """Once the user agreed: play time and covers may have changed while the question was open."""
            if ask and not self.carry_saves(gone, keep):
                return False
            merged.update(path=keep["path"], before=copy(keep), gone=copy(gone),
                          saves=str(self.saves_copied) if ask and self.saves_copied else None)
            dupes.merge_into(keep, gone)
            merged["after"] = copy({k: keep.get(k) for k in lib.KEPT_FIELDS})
        self.remove_entries([gone], ask=ask, before=merge)
        if self.library.get(gone["path"]) is not None:    # Keep pressed, or the history couldn't be written
            if merged:
                for entry, old in ((keep, merged["before"]), (gone, merged["gone"])):
                    entry.clear()
                    entry.update(old)
                if ask and self.saves_copied:
                    try:
                        saveinstall.undo(self.saves_copied)
                    except (OSError, ValueError) as error:
                        note_error(error, "saves of a copy")
            return False
        self.library.undo = [dict(gone, merged_into=merged)]
        self.library.save()
        if shown and os.path.isfile(keep["path"]):
            self.select_game(keep["path"])
        self.reload_review()                 # the kept copy may be the game shown: its notes editor takes the merge
        self.update_hero()
        text = tr("{gone} removed; its play time, rating and notes are now on {keep}").format(gone=gone["name"], keep=keep["name"])
        if merged["saves"] and self.saves_replaced:
            text += " · " + tr("The replaced saves are in {folder}").format(folder=short_path(merged["saves"]))
        self.set_status(text, "ok")
        return True

    def carry_saves(self, gone, keep):
        """Offer to copy the saves of the copy being removed to the one kept (what they replace is backed up).
        False when copying failed or the question was closed: then nothing may be removed."""
        self.saves_copied, self.saves_replaced = None, False     # the backup of what was replaced, to take the copying back
        try:
            items = savecarry.plan(gone, keep, self.game_appdata(gone), self.game_appdata(keep))
            if not items:
                return True
            size = sum(source.stat().st_size for source, _, _ in items)
            replaced = [dest for _, dest, exists in items if exists]
            text = tr("{name} has {count} save files ({size} MB) that are missing or differ in the copy you keep, in:\n{folder}\n\n"
                      "Copy them to the copy you keep?").format(
                          name=gone["name"], count=len(items), size=f"{max(size / 1e6, 0.1):.1f}",
                          folder="\n".join(sorted({short_path(source.parent) for source, _, _ in items})[:4]))
            newer = any(dest.stat().st_mtime > source.stat().st_mtime for source, dest, exists in items if exists)
            if replaced:
                text += "\n\n" + tr("{count} files there are replaced; they are backed up first.").format(count=len(replaced))
                if newer:
                    text += " " + tr("The saves of the copy you keep are newer.")
            answer = self.ask_saves(text, copy_first=not newer)      # Enter never replaces newer progress
            if answer is None:
                return False
            if answer:
                self.saves_copied = saveinstall.install(items, DATA_DIR / "save-backups", keep["name"])
                self.saves_replaced = bool(replaced)
        except OSError as error:
            QMessageBox.warning(self, tr("Nothing was removed"),
                                tr("The saves could not be copied, so both copies stay: {error}").format(error=error))
            return False
        return True

    def ask_saves(self, text, copy_first=True):
        """True: copy, False: don't, None: Cancel, Esc or the window's X (the removal stops)."""
        if ask.answer is not None:
            return ask.answer
        box = QMessageBox(QMessageBox.Question, tr("Copy the saves too?"), text, parent=self)
        copy = box.addButton(tr("Copy the saves"), QMessageBox.AcceptRole)
        leave = box.addButton(tr("Don't copy"), QMessageBox.DestructiveRole)
        first = set_role(copy if copy_first else leave, "primary")
        box.setEscapeButton(box.addButton(QMessageBox.Cancel))
        box.setDefaultButton(first)
        box.exec()
        clicked = box.clickedButton()
        box.deleteLater()
        return True if clicked is copy else False if clicked is leave else None

    def pick_keep(self, gone, others):
        """The copy that takes over what gone had: the only other one, or the user's pick among several."""
        if len(others) == 1:
            return others[0]
        names = [f"{e['name']}  —  {short_path(e['path'])}" for e in others]     # with the exe: no two are alike
        name, ok = QInputDialog.getItem(self, tr("Find duplicate games"),
                                        tr("Which copy keeps the rating, notes and play time of {name}?"
                                           ).format(name=gone["name"]), names, 0, False)
        return others[names.index(name)] if ok and name in names else None

    def deletable_folder(self, entry):
        """The folder to trash for a removed game, or (None, reason) when that would take more than the game.
        Only a folder inside a games folder qualifies: anywhere else (a loose exe in Downloads, on a USB
        stick) nothing says that the folder around the exe belongs to the game."""
        folder = self.game_folder(entry)
        try:
            folder = folder.resolve()
        except OSError:
            pass
        if not os.path.isdir(folder):        # False without permission (Path.is_dir raises on 3.12)
            return None, tr("folder not found")
        games = [d.resolve() for d in P.games_dirs]
        if not any(d in folder.parents or d == folder for d in games):
            return None, tr("it is outside your games folders, so delete its files by hand ({folder})"
                         ).format(folder=folder)
        protected = {HOME.resolve(), *HOME.resolve().parents, *games}
        protected.update(parent for d in games for parent in d.parents)
        groups = {e.get("group", "") for e in self.library.games.values()} - {""}
        protected |= {d / g for d in games for g in groups}
        protected |= user_folders()
        if folder.parent in games and DATED_FOLDER.fullmatch(folder.name.lower()):
            protected.add(folder)
        if folder in protected or os.path.ismount(folder):
            return None, tr("it is not the game's own folder, so delete its files by hand ({folder})"
                         ).format(folder=folder)
        for other in self.library.games:
            if other == entry["path"]:
                continue
            try:
                Path(other).resolve().relative_to(folder)
                return None, tr("it also holds {name}").format(name=Path(other).name)
            except (ValueError, OSError):
                continue
        neighbour = other_game_in(folder, Path(entry["path"]))
        if neighbour:
            return None, tr("it also holds {neighbour}, so delete its files by hand ({folder})"
                         ).format(neighbour=neighbour, folder=folder)
        return folder, ""

    def delete_game_files(self, entries):
        """Move the folders of removed games to the trash; report what was left in place and why."""
        done, left = 0, []
        for e in entries:
            folder, reason = self.deletable_folder(e)
            if folder is None:
                left.append(f"• {e['name']}: {reason}")
                continue
            moved = QFile.moveToTrash(str(folder))
            if moved[0] if isinstance(moved, tuple) else moved:     # PySide6 returns bool or (bool, path)
                done += 1
            else:
                left.append(tr("• {name}: the trash refused it (another drive?), delete {folder} by hand"
                            ).format(name=e['name'], folder=folder))
        if left:
            QMessageBox.warning(self, tr("Some files were kept"),
                                tr("Moved {done} game folder{s} to the trash. Not deleted:\n\n"
                                ).format(done=done, s='s' * (done != 1))
                                + "\n".join(left))
        self.set_status(tr("Moved {done} game folder{s} to the trash").format(done=done, s='s' * (done != 1)), "ok" if not left else "bad")

    def undo_remove(self):
        back = self.library.undo
        if not back:
            return
        self.save_notes()
        restored, warnings = [], []
        for e in back:
            if e["path"] in self.library.games:      # added again meanwhile: keep the newer entry
                continue
            merged = e.pop("merged_into", None)      # removed by Find duplicate games: take back what moved
            if isinstance(merged, dict):
                e, warning = self.unmerge(e, merged)
                warnings += filter(None, (warning, self.saves_back(e, merged)))
            self.library.games[e["path"]] = e
            self.library.removed.discard(e["path"])
            restored.append(e["path"])
        self.library.undo = []
        if self.library.save():                      # back in the library: the history record can go
            self.library.forget_history(restored)
        self.undo_action.setEnabled(False)
        self.refresh_library()
        self.fill_game_combo_keep()
        self.reload_review()                         # the shown game may have taken back its notes
        if warnings:
            self.set_status(" · ".join(warnings), "warn")
        else:
            self.set_status(tr("Restored {count} game{s}").format(count=len(back), s='s' * (len(back) > 1)), "ok")

    def saves_back(self, entry, merged):
        """Undo remove: take back the saves that were copied to the kept copy, unless the game wrote there since or
        they are no longer in the removed copy (then the copied ones may be the only ones left). Returns a warning or None."""
        if not merged.get("saves"):
            return None
        if os.path.isfile(entry["path"]) and saveinstall.untouched(merged["saves"]):
            try:
                saveinstall.undo(merged["saves"])
                return None
            except (OSError, ValueError) as error:
                return str(error)
        name = (self.library.games.get(merged.get("path")) or {}).get("name") or Path(merged.get("path") or "").stem
        return tr("The saves copied to {name} stay there; the earlier ones are in {folder}").format(
            name=name, folder=short_path(merged["saves"]))

    def unmerge(self, entry, merged):
        """Undo remove of a duplicate: when the kept copy is as the merge left it, both go back to before;
        else (played since) the removed copy comes back without what moved, which stays on the kept copy.
        Returns (the entry to put back, a warning or None)."""
        kept = self.library.games.get(merged.get("path"))
        fields = lambda e: {k: e.get(k) for k in lib.KEPT_FIELDS}       # noqa: E731
        if kept is not None and fields(kept) == merged.get("after") and isinstance(merged.get("before"), dict) \
                and isinstance(merged.get("gone"), dict):
            for k in lib.KEPT_FIELDS:                # only what the merge changed (a rename since stays)
                if k in merged["before"]:
                    kept[k] = merged["before"][k]
                else:
                    kept.pop(k, None)
            return merged["gone"], None
        if kept is not None:
            return entry, tr("{name} was played since: the rating, notes and play time stay on it").format(
                name=kept["name"])
        return entry, None

    def save_cover(self, entry, data):
        try:
            lib.atomic_write(lib.cover_path(entry["path"]), data)
        except OSError as error:
            self.set_status(tr("Could not save the cover: {error}").format(error=error), "bad")
            return
        entry["cover_user_set"] = True
        entry.pop("cover_guess", None)
        self.library.save()
        self.update_game_cover()

    def remove_cover(self, entry):
        lib.cover_path(entry["path"]).unlink(missing_ok=True)
        entry["cover_user_set"] = True          # the background fetch must not put one back
        if entry.pop("cover_guess", None):
            entry.pop("cover_page", None)       # the page of another game: not for the description either
        self.library.save()
        self.update_library_entry(entry, ("cover",))
        self.update_game_cover()

    def find_cover(self, entry):
        dialog = CoverPicker(self, entry)
        accepted = dialog.exec() == QDialog.Accepted
        data, name = dialog.result_bytes, dialog.new_name()
        page, about_page = dialog.result_page, dialog.about_choice
        dialog.deleteLater()
        if not accepted:
            return
        if not about_page and data and page and page.get("source") in covers.ABOUT_ORDER \
                and self.profiles.get("ui", {}).get("about_from_cover", True):
            about_page = page                        # Settings: Description from the cover's page
        if about_page:                               # (or right-click → Use this page for the description)
            entry["about_page"] = about_page
            entry.pop("about", None)
        if data:
            if page:
                entry["cover_page"] = page
            else:
                entry.pop("cover_page", None)       # a pasted / file image: no page
            self.save_cover(entry, data)
        if about_page and hasattr(self, "update_about"):
            self.update_about(force=True)
        if name:
            self.set_name(entry, name)
        else:
            self.refresh_library()

    def add_wrong_cover(self, menu, entry):
        guess = entry.get("cover_guess")
        if guess and self.library.cover(entry["path"]):
            title = guess["title"] if len(guess["title"]) <= 40 else guess["title"][:39] + "…"
            menu.addAction(menu_icon("x"), tr("Wrong cover (found as “{title}” on {source})").format(
                title=title.replace("&", "&&"), source=guess["source"]), lambda: self.wrong_cover(entry))

    def wrong_cover(self, entry):
        """The guessed cover is of another game: never use that image again for this one, and look for the next."""
        guess = entry.pop("cover_guess", None)
        if not guess:
            return
        lib.cover_path(entry["path"]).unlink(missing_ok=True)
        rejected = entry.setdefault("cover_rejected", [])
        if guess["url"] not in rejected:
            rejected.append(guess["url"])
        entry.pop("cover_page", None)
        entry.pop("cover_tried", None)
        self.library.save()
        self.update_library_entry(entry, ("cover",))
        self.update_game_cover()
        if entry["path"] in self.cover_pending or self.cover_job and self.cover_cancel.is_set():
            self.cover_later = getattr(self, "cover_later", []) + [entry["path"]]     # when the running fetch ends
        else:
            self.auto_covers([entry], force=True)

    COVER_WORKERS = 5

    def auto_covers(self, entries=None, force=False):
        """Background fetch of missing covers (an exact match, else the closest one as a guess) and site tags.

        Games tried in the last 3 days (covers) / 7 days (empty site tags) are
        skipped unless force=True. Requests made while a fetch runs are added
        to it; every game's result is saved as soon as it arrives, so closing
        the launcher mid-fetch loses nothing already found.
        """
        if self.cover_job and self.cover_cancel.is_set():
            if force:
                self.set_status(tr("The last fetch is still stopping, try again in a moment"), "warn")
            return
        now = time.time()
        queued = set(self.cover_pending)
        if not hasattr(self, "cover_about"):
            self.cover_about = set()                         # paths whose description is looked up too
        jobs = []
        for e in (entries or list(self.library.games.values())):
            if e is None or e["path"] in queued:
                continue
            want_cover = e["path"] in self.cover_better or (not self.library.cover(e["path"])
                          and (force or now - (e.get("cover_tried") or 0) > 3 * 86400
                               or not e.get("cover_user_set")
                               and not (e.get("cover_suggestion") or {"tried": True}).get("tried")))
            want_tags = ("site_tags" not in e
                         or (not e["site_tags"] and (force or now - (e.get("site_tags_fetched") or 0) > 7 * 86400)))
            stale = (e.get("site_name") and (e.get("title_v") or 1) < TITLE_VERSION
                     and e.get("site_name_source") not in STORE_SOURCES)
            want_name = not e.get("custom_name") and (stale or not e.get("site_name") and (
                force or now - (e.get("site_name_tried") or 0) > 3 * 86400))
            want_about = force and not e.get("about")        # the menu's Fetch …: descriptions too
            if want_about:
                self.cover_about.add(e["path"])
            if want_cover or want_tags or want_name or want_about:
                jobs.append((e, want_cover, want_tags, want_name))
        if not jobs:
            if not force:
                return
            if self.cover_job:
                self.set_status(tr("Already fetching covers / site tags: {done}/{total} done…"
                                ).format(done=self.cover_stats['done'], total=self.cover_stats['total']), "info")
            else:
                self.set_status(tr("Nothing left to fetch: every game has a cover, a description and site tags "
                                   "(missing covers: right-click → Find cover & name…)"), "info")
            return
        if self.cover_job:
            with self.cover_lock:
                joining = getattr(self, "cover_accepting", False)
                if joining:
                    for e, want_cover, want_tags, want_name in jobs:
                        self.cover_pending[e["path"]] = (e, want_cover, want_tags, want_name)
                        self.cover_queue.append((e["path"], lib.search_query(e), want_cover, want_tags,
                                                 want_name, e["name"]))
            if not joining:
                # the workers have just finished: start these when the old fetch is wrapped up
                self.cover_later = getattr(self, "cover_later", []) + [j[0]["path"] for j in jobs]
                return
        else:
            for e, want_cover, want_tags, want_name in jobs:
                self.cover_pending[e["path"]] = (e, want_cover, want_tags, want_name)
                self.cover_queue.append((e["path"], lib.search_query(e), want_cover, want_tags,
                                         want_name, e["name"]))
        if self.cover_job:
            self.cover_stats["total"] += len(jobs)
            self.cover_stats["wanted_covers"] += sum(j[1] for j in jobs)
            self.cover_stats["wanted_tags"] += sum(j[2] for j in jobs)
            self.set_status(tr("Added {count} games to the running fetch ({done}/{total} done)"
                            ).format(count=len(jobs), done=self.cover_stats['done'], total=self.cover_stats['total']), "info")
            return

        self.cover_job = True
        self.steam_missed = {}                  # {path: was its description wanted}: Steam refused meanwhile
        self.cover_accepting = True
        self.cover_cancel.clear()
        self.cover_stats = {"total": len(jobs), "done": 0, "covers": 0, "tagged": 0,
                            "wanted_covers": sum(j[1] for j in jobs),
                            "wanted_tags": sum(j[2] for j in jobs)}
        self.set_status(tr("Fetching covers / site tags for {count} games in the background…"
                        ).format(count=len(jobs)), "info")
        use_cover_page = self.profiles.get("ui", {}).get("about_from_cover", True)

        def fetch_one(path, queries, want_cover, want_tags, want_name):
            got_cover, tags, title, guess, page, about = None, None, None, None, None, None
            described = path in self.cover_about
            found, near = [], []
            try:
                queries = lib.cover_queries(self.library.get(path) or {"path": path, "name": ""})
            except Exception as error:          # the game's own title is a help: keep the old names
                note_error(error)
            if want_cover or want_name:
                try:
                    found = covers.confident(path, queries, near)
                except Exception as error:
                    note_error(error)
                    found = []
            if want_name and found:
                try:
                    title = covers.best_title(found, queries)
                except Exception as error:
                    note_error(error)
                    title = None
            if want_cover:
                known = self.library.get(path) or {}
                older = known.get("cover_suggestion")    # found by an older version, which asked first
                if older and covers.allowed(older.get("source", "")):
                    near.append((0, older))
                got_cover, chosen, guessed = covers.pick_cover(found, near, known.get("cover_rejected", ()),
                                                               self.cover_cancel.is_set)
                if path in self.cover_better:
                    if guessed:                  # it has a guess already
                        got_cover = None
                elif not got_cover and not known.get("cover_user_set") and not self.cover_cancel.is_set():
                    try:
                        near = covers.web_guesses(queries)
                    except Exception as error:
                        note_error(error)
                        near = []
                    got_cover, chosen, guessed = covers.pick_cover([], near, known.get("cover_rejected", ()),
                                                                   self.cover_cancel.is_set)
                if got_cover:                    # written on the GUI thread (cover_one_done)
                    page = covers.page_of(chosen)
                    if guessed:
                        guess = {"url": chosen["url"], "title": chosen["title"], "source": chosen["source"]}
            if want_tags and not self.cover_cancel.is_set():
                try:
                    tags = covers.site_tags(path, queries)
                except Exception as error:
                    note_error(error)
                    tags = {}
            if path in self.cover_about and not self.cover_cancel.is_set():
                entry = self.library.get(path)
                try:
                    about = lib.find_about(dict(entry or {"path": path, "name": ""}), use_cover_page)
                except Exception as error:
                    note_error(error)
            if covers.steam_wait() and covers.allowed("Steam"):
                self.steam_missed[path] = described
            return got_cover, tags, title, guess, page, about

        state = {"alive": self.COVER_WORKERS}

        def worker():
            while True:
                with self.cover_lock:
                    job = self.cover_queue.pop(0) if self.cover_queue and not self.cover_cancel.is_set() else None
                    if job is None:
                        # Decided under the lock: auto_covers (GUI thread) queues under it too, so a job
                        # can't be added after the last worker looked and before the fetch is marked done.
                        state["alive"] -= 1
                        last = state["alive"] == 0
                        if last:
                            self.cover_accepting = False
                        break
                path, queries, want_cover, want_tags, want_name, name = job
                bridge().post(lambda n=name: self.cover_progress(n))
                try:
                    result = fetch_one(path, queries, want_cover, want_tags, want_name)
                except Exception as error:
                    note_error(error)
                    result = (False, None, None, None, None, None)
                if not self.cover_cancel.is_set():
                    bridge().post(lambda p=path, r=result: self.cover_one_done(p, r))
            if last:
                bridge().post(self.cover_all_done)

        for _ in range(self.COVER_WORKERS):
            threading.Thread(target=worker, daemon=True).start()

    def cover_progress(self, name):
        if self.cover_job:
            st = self.cover_stats
            self.set_status(tr("Fetching covers / site tags ({done}/{total} done) · {name}…"
                            ).format(done=st['done'], total=st['total'], name=name), "info")

    def cover_one_done(self, path, result):
        """GUI thread: store one game's fetch result and save right away."""
        job = self.cover_pending.pop(path, None)
        if job is None:
            return
        entry, want_cover, want_tags, want_name = job
        got_cover, tags, title, guess, page, about = result
        if path in self.cover_about:
            self.cover_about.discard(path)
            if about is not None and lib.store_about(entry, *about):
                self.cover_stats["described"] = self.cover_stats.get("described", 0) + 1
                current = self.review_entry() if hasattr(self, "review_entry") else None
                if current is not None and current.get("path") == path and hasattr(self, "show_about"):
                    self.show_about(current)
            elif about is not None:
                self.cover_stats["no_description"] = self.cover_stats.get("no_description", 0) + 1
        if got_cover:
            # The user may have picked or removed a cover meanwhile: never overwrite their choice.
            old = (entry.get("cover_guess") or {}).get("url")
            better = not guess and old and self.cover_better.get(path) == old
            if self.library.cover(entry["path"]) and not better or entry.get("cover_user_set"):
                got_cover = False
            else:
                try:
                    lib.atomic_write(lib.cover_path(entry["path"]), got_cover)
                    got_cover = True
                    entry.pop("cover_guess", None)
                    entry.pop("cover_page", None)
                    if guess:
                        entry["cover_guess"] = guess
                    if page:
                        entry["cover_page"] = page   # Open the cover's page; the Overview reads it first
                except OSError as error:
                    note_error(error, "cover save")
                    got_cover = False
        self.cover_better.pop(path, None)
        now = time.time()
        st = self.cover_stats
        st["done"] += 1
        if want_cover:
            entry["cover_tried"] = now
            st["covers"] += bool(got_cover)
            st["guessed"] = st.get("guessed", 0) + bool(got_cover and guess)
            older = entry.get("cover_suggestion")
            if older and (self.library.cover(entry["path"]) or entry.get("cover_user_set")
                          or older.get("url") in entry.get("cover_rejected", [])):
                del entry["cover_suggestion"]
            elif older:
                older["tried"] = True            # offline, or its site is off: again with the normal retry
        if tags is not None:
            entry["site_tags"] = tags
            entry["site_tags_fetched"] = now
            entry["site_tags_nsfw"] = covers.NSFW
            st["tagged"] += bool(tags)
        renamed = False
        if want_name:
            entry["site_name_tried"] = now
            entry["title_v"] = TITLE_VERSION
            if title:
                entry["site_name"] = title["title"]
                entry["site_name_source"] = title["source"]
                entry["name_latin"] = title.get("latin") or []
                if title.get("ai"):
                    entry["site_name_romaji"] = True      # the AI can improve it
                    entry.pop("ai_name_tried", None)
                else:
                    entry.pop("site_name_romaji", None)
                if title.get("original"):
                    entry["name_original"] = title["original"]
                if not entry.get("custom_name"):
                    name = lib.entry_name(entry)
                    if name != entry["name"]:
                        entry["name"] = name
                        st["renamed"] = st.get("renamed", 0) + 1
                        renamed = True
        self.library.save()
        if renamed:
            self.fill_game_combo_keep()
        if tags or renamed:
            self.refresh_library()            # tags/names can change grouping, filters and sorting
        elif got_cover:
            self.update_library_entry(entry, ("cover",))
            if self.game and entry["path"] == str(self.game):
                self.update_game_cover()

    def cover_all_done(self):
        getattr(self, "cover_about", set()).clear()     # a stopped fetch leaves none for the next one
        self.cover_job = False
        self.cover_accepting = False
        cancelled = self.cover_cancel.is_set()
        with self.cover_lock:
            self.cover_queue.clear()
        self.cover_pending.clear()
        st = self.cover_stats
        parts = []
        if st["wanted_covers"]:
            parts.append(tr("covers {done}/{total}").format(done=st['covers'], total=st['wanted_covers']))
        if st["wanted_tags"]:
            parts.append(tr("site tags for {tagged}/{wanted_tags}"
                         ).format(tagged=st['tagged'], wanted_tags=st['wanted_tags']))
        if st.get("renamed"):
            parts.append(tr("{renamed} renamed to their site title").format(renamed=st['renamed']))
        if st.get("described") or st.get("no_description"):
            parts.append(tr("descriptions for {get}/{value}"
                         ).format(get=st.get('described', 0), value=st.get('described', 0) + st.get('no_description', 0)))
        if st.get("guessed"):
            parts.append(tr("{count} of them a close match (not right? right-click → Wrong cover)"
                            ).format(count=st['guessed']))
        head = (tr("Fetch stopped after {done}/{total} games").format(done=st['done'], total=st['total']) if cancelled
                else tr("Background fetch done"))
        complete = not cancelled and st["covers"] >= st["wanted_covers"]
        self.set_status(head + (": " + ", ".join(parts) if parts else "")
                        + (". Missing covers: right-click → Find cover & name…"
                           if st["covers"] < st["wanted_covers"] else ""), "ok" if complete else "warn")
        self.refresh_library()
        if not cancelled and getattr(self, "steam_missed", None):
            missed, self.steam_missed = self.steam_missed, {}
            if self.steam_rounds < 6:
                self.steam_rounds += 1
                QTimer.singleShot(int(covers.steam_wait() * 1000) + 5000, lambda: self.steam_again(missed))
        later = [self.library.get(path) for path in getattr(self, "cover_later", [])]
        self.cover_later = []
        if self.cover_restart:                 # adult sites switched on during the fetch
            self.cover_restart = False
            QTimer.singleShot(0, lambda: self.auto_covers(force=True))
        elif any(later):
            QTimer.singleShot(0, lambda: self.auto_covers([e for e in later if e], force=True))
        elif not cancelled:
            QTimer.singleShot(3000, self.ai_names)
            QTimer.singleShot(4000, self.ai_words)          # if the names are busy, they call it when done

    cover_better = {}              # {path: address of its guessed cover}, which an exact match may replace
    steam_rounds = 0               # so a Steam that always refuses is not asked for ever

    def steam_again(self, missed):
        """Fetch again for the games looked up while Steam refused. Only a cover that was a guess is replaced."""
        entries = [(self.library.get(path), described) for path, described in missed.items()]
        self.cover_better = {e["path"]: e["cover_guess"]["url"] for e, _ in entries
                             if e and e.get("cover_guess") and not e.get("cover_user_set")}
        for wanted in (True, False):
            some = [e for e, described in entries if e and described == wanted]
            for e in some:
                e.pop("cover_tried", None)
                e.pop("site_name_tried", None)
                if not e.get("site_tags"):
                    e.pop("site_tags", None)
            if some:
                self.auto_covers(some, force=wanted)

    def stop_covers(self):
        if not self.cover_job:
            self.set_status(tr("No cover / site-tag fetch is running"), "info")
            return
        self.cover_cancel.set()
        self.cover_restart = False      # Stop means stop; callers that want a new fetch set it after this
        self.set_status(tr("Stopping the fetch after the games in progress…"), "warn")

    def run_busy(self, text, work, done):
        """Run work() in a worker thread with a status message; done(result) on the GUI thread."""
        if getattr(self, "busy_job", False):
            self.set_status(tr("Still busy with the last scan, try again in a moment"), "warn")
            return
        self.busy_job = True
        self.set_status(text, "info")

        def finished(result):
            self.busy_job = False
            if isinstance(result, Exception):
                self.set_status(tr("Failed: {result}").format(result=result), "bad")
                return
            done(result)

        def wrapped():
            try:
                return work()
            except Exception as error:
                note_error(error, "run_busy")
                return error

        bridge().run(wrapped, finished)

    def redetect_engines(self):
        paths = [e["path"] for e in self.library.games.values()]

        def work():
            return {p: engines.label(self.detect_engine(p)) for p in paths if os.path.isfile(p)}

        def done(found):
            for path, engine in found.items():
                entry = self.library.games.get(path)
                if entry is not None:
                    entry["engine"] = engine
            self.library.save()
            self.refresh_library()
            self.set_status(tr("Engines detected again for {count} games").format(count=len(found)), "ok")

        self.run_busy(tr("Detecting engines…"), work, done)

    def prune_library(self):
        gone = [e for p, e in self.library.games.items() if not os.path.isfile(p)]
        if not gone:
            self.set_status(tr("Every game's exe is still there"), "info")
            return
        self.remove_entries(gone)

    def add_folder(self):
        path = QFileDialog.getExistingDirectory(self, tr("Folder to scan for games"), str(P.games_root))
        if path:
            self.scan_and_add(Path(path))

    @staticmethod
    def same_game(exe, entry_path):
        """A missing library entry that is probably this exe after a move: same exe name and folder name."""
        a, b = Path(exe), Path(entry_path)
        return a.name.lower() == b.name.lower() and a.parent.name.lower() == b.parent.name.lower()

    def carry_settings(self, old, new):
        """A game's exe moved from old to new: its settings, own prefix and log go with it."""
        if new in self.profiles["games"]:
            return
        prof = self.profiles["games"].pop(old, None)
        if isinstance(prof, dict):
            # keep using the old per-game prefix (saves live there), even though the path changed
            if not prof.get("auto_prefix") and dedicated_prefix(old).exists():
                prof["auto_prefix"] = str(dedicated_prefix(old))
            self.profiles["games"][new] = prof
        elif dedicated_prefix(old).exists():
            self.profiles["games"][new] = {**self.new_game_settings(), "prefix": "auto",
                                           "auto_prefix": str(dedicated_prefix(old))}
        log_old, log_new = log_file(old), log_file(new)
        if log_old.is_file() and not log_new.exists():
            try:
                log_old.replace(log_new)
            except OSError:
                pass
        write_json(PROFILES_FILE, self.profiles)

    def relink_entry(self, entry, new_path):
        """Point a library entry (and its settings, cover and own prefix) at the exe's new place."""
        old = entry["path"]
        new = str(Path(new_path))
        if new in self.library.games:
            QMessageBox.warning(self, tr("Already in the library"), tr("{new}\n\nis already a library game."
                                                                ).format(new=new))
            return False
        if old in self.profiles["games"] or dedicated_prefix(old).exists():
            self.profiles["games"].pop(new, None)       # left over from a game that was there before
        self.carry_settings(old, new)
        self.library.relink(old, new)
        entry.pop("folder_date", None)
        self.library.save()
        if self.game and str(self.game) == old:
            self.game = Path(new)
        return True

    def locate_exe(self, entry):
        old = Path(entry["path"])
        start = next((str(p) for p in (old.parent, old.parent.parent, P.games_root) if p.is_dir()), str(HOME))
        path, _ = QFileDialog.getOpenFileName(self, tr("Where is {name} now?").format(name=old.name), start,
                                              (tr("Windows executables") + " (*.exe);;" + tr("All files") + " (*)"))
        if path and self.relink_entry(entry, path):
            self.refresh_library()
            self.fill_game_combo_keep()
            self.on_game_changed()
            self.set_status((tr("{name} now points to {short_path} (rating, notes, settings and cover kept)")
                             if WINDOWS else
                             tr("{name} now points to {short_path} (rating, notes, settings, cover and prefix "
                                "kept)")).format(name=entry['name'], short_path=short_path(path)), "ok")

    def scan_and_add(self, folders):
        """Scan one folder or a list of folders; one window lists what was found in all of them."""
        folders = [Path(folders)] if isinstance(folders, (str, Path)) else [Path(f) for f in folders]

        def work():
            results = []
            for folder in folders:
                results += lib.scan_folder(folder)
            return results

        label = short_path(folders[0]) + (tr(" and {value} more").format(value=len(folders) - 1) if len(folders) > 1 else "")
        self.run_busy(tr("Scanning {label} for games…").format(label=label), work,
                      lambda results: self.scan_results(folders[0], results))

    def scan_results(self, folder, results):
        if not results:
            QMessageBox.information(self, tr("No games found"), tr("No game .exe found in\n{folder}"
                                                            ).format(folder=folder))
            self.set_status(tr("No games found"), "info")
            return
        dialog = ScanDialog(self, folder, results, self.library)
        if dialog.exec() != QDialog.Accepted:
            self.set_status(tr("Scan cancelled"), "info")
            return
        chosen = dialog.selected()
        # Games that were moved: offer to move their library entries instead of adding new ones.
        missing = [e for p, e in self.library.games.items() if not os.path.isfile(p)]
        moves = []
        for exe in chosen:
            match = [e for e in missing if self.same_game(exe, e["path"])]
            if len(match) == 1 and match[0] not in [m for m, _ in moves]:
                moves.append((match[0], exe))
        if moves:
            names = "\n".join(f"• {e['name']}  →  {short_path(exe)}" for e, exe in moves[:10])
            if ask(self, tr("Moved games?"),
                   tr("These look like games already in the library whose folder moved:\n\n{names}\n\nMove "
                      "their library entries (keeps rating, notes, play time, settings, cover and prefix)?"
                   ).format(names=names), tr("Move their entries"), tr("Add them as new games")):
                for e, exe in moves:
                    self.relink_entry(e, exe)
                chosen = [exe for exe in chosen if str(exe) not in {str(x) for _, x in moves}]
        for exe in chosen:
            self.library.removed.discard(str(exe))

        def work():
            return {str(exe): engines.label(self.detect_engine(exe)) for exe in chosen}

        def done(found):
            for exe in chosen:
                self.library.add(exe, found.get(str(exe)), save=False)
            self.library.save()
            self.tabs.setCurrentWidget(self.library_page)
            self.refresh_library()
            self.fill_game_combo_keep()
            self.set_status(tr("Added {count} games").format(count=len(chosen)) + (", " + tr("moved {count}").format(count=len(moves)) if moves else ""), "ok")
            self.auto_covers([self.library.get(exe) for exe in chosen], force=True)

        if chosen:
            self.run_busy(tr("Detecting engines of the new games…"), work, done)
        else:
            self.refresh_library()
            self.fill_game_combo_keep()
