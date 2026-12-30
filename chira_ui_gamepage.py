"""Game page (the Game tab): header with Back and ‹ n of N ›, a hero banner with the cover, title and the
Launch card, and small tabs: Overview (description and screenshots from the game's store or site page) ·
Launch settings · Saves & tools · Notes & tags."""
from chira_i18n import tr  # noqa: E402
from chira_common import *  # noqa: F401,F403
from chira_dialogs import *  # noqa: F401,F403
from PySide6.QtCore import QEasingCurve, QEvent, QRect, QVariantAnimation
from PySide6.QtGui import QKeySequence, QLinearGradient, QPainterPath, QShortcut, QTextLayout
from PySide6.QtWidgets import QSizePolicy
from chira_ui_theme import blur_pixmap
import chira_dupes as dupes
from chira_icons import menu_icon, set_icon


STATUS_DOT = {"not_started": "#8a8a8a", "playing": "#4aa3df", "completed": "#3fb36b", "dropped": "#d08a3c"}


HERO_RADIUS, HERO_CARD_RADIUS = 14, 12
FADE_MS = 180


def breakable(text):
    """Zero-width spaces after / _ - . and between a lower and an upper case letter, so a long name
    without spaces can wrap."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[/_\-.])", "\u200b", text or "")


class TitleLabel(QLabel):
    """A game's name on at most two lines; a longer one ends in … and is whole in the tooltip. text() is the whole."""

    def __init__(self):
        super().__init__()
        self.full = ""
        self.setWordWrap(True)
        self.setTextFormat(Qt.PlainText)

    def setText(self, text):
        self.full = text or ""
        self.fit()

    def text(self):
        return self.full

    def shown(self):
        return super().text()

    def fit(self):
        self.ensurePolished()
        width, fm = self.contentsRect().width(), self.fontMetrics()
        layout = QTextLayout(self.full, self.font())
        layout.beginLayout()
        starts, wide = [], False
        while len(starts) < 3 and (line := layout.createLine()).isValid():
            line.setLineWidth(max(width, 1))
            starts.append(line.textStart())
            wide = wide or line.naturalTextWidth() > width + 1        # a word longer than the line
        layout.endLayout()
        text = self.full
        if width > 40 and (len(starts) > 2 or wide):                  # narrower: not laid out yet
            parts = [text[:starts[1]].rstrip(), text[starts[1]:]] if len(starts) > 1 else [text]
            text = "\n".join(fm.elidedText(part, Qt.ElideRight, width) for part in parts)
        if text != super().text():
            super().setText(text)
        self.setToolTip(plain_tip(self.full.replace("\u200b", "")) if text != self.full else "")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.fit()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange):
            self.fit()


class HeroBanner(QWidget):
    """The game's cover, fading into the window colour toward the bottom left so the text reads on any cover
    (blurred if the theme asks for it). A soft shadow is painted under the launch card (self.card), and a new
    cover cross-fades over the old one."""

    def __init__(self):
        super().__init__()
        self.source = QPixmap()
        self.sharp = QPixmap()
        self.blurred = None
        self.blur = False             # Theme → "Blur the cover in the game page header"
        self.animate = True           # Theme → "Animations"
        self.key = None
        self.cache = None
        self.old = None               # previous cover while cross-fading
        self.fade = 1.0
        self.card = None
        self.card_shadow = None
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(FADE_MS)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.valueChanged.connect(self.on_fade)
        self.anim.finished.connect(self.end_fade)

    def on_fade(self, value):
        self.fade = float(value)
        self.update()

    def end_fade(self):
        self.old = None
        self.fade = 1.0
        self.update()

    def set_blur(self, on):
        if bool(on) != self.blur:
            self.blur = bool(on)
            self.pick_source()

    def set_cover(self, path):
        try:
            key = (str(path), path.stat().st_mtime) if path else None
        except OSError:
            key, path = None, None
        if key == self.key:
            return
        had = self.key is not None and self.cache is not None
        if had and self.animate and self.isVisible():
            self.old = self.cache
            self.fade = 0.0
            self.anim.stop()
            self.anim.start()
        self.key = key
        self.sharp = QPixmap(str(path)) if path else QPixmap()
        if self.sharp.width() > 1600:
            self.sharp = self.sharp.scaledToWidth(1600, Qt.SmoothTransformation)
        self.blurred = None
        self.pick_source()

    def pick_source(self):
        if self.blur and not self.sharp.isNull():
            if self.blurred is None:          # soft Gaussian blur, once per cover
                small = self.sharp.scaledToWidth(min(640, self.sharp.width()), Qt.SmoothTransformation)
                self.blurred = blur_pixmap(small, 6)
            self.source = self.blurred
        else:
            self.source = self.sharp
        self.cache = None
        self.update()

    def resizeEvent(self, event):
        self.cache = None
        self.old = None
        super().resizeEvent(event)

    def cover_layer(self, rect):
        """The cover cropped to fill rect, plus the fade toward the window colour (cached per size)."""
        if self.cache is not None and self.cache.size() == rect.size():
            return self.cache
        layer = QPixmap(rect.size())
        bg = QColor(self.palette().window().color())
        layer.fill(bg)
        p = QPainter(layer)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if not self.source.isNull():
            filled = self.source.scaled(rect.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            p.drawPixmap(0, 0, filled, (filled.width() - rect.width()) // 2,
                         (filled.height() - rect.height()) // 3, rect.width(), rect.height())
        else:
            p.fillRect(layer.rect(), QColor(theme.color("primary")).darker(300))

        def c(alpha):
            col = QColor(bg)
            col.setAlphaF(alpha)
            return col
        down = QLinearGradient(0, rect.height(), 0, 0)       # from the bottom up
        down.setColorAt(0, c(0.97))
        down.setColorAt(0.48, c(0.72))
        down.setColorAt(1, c(0.12))
        p.fillRect(layer.rect(), down)
        side = QLinearGradient(0, 0, rect.width(), 0)
        side.setColorAt(0, c(0.55))
        side.setColorAt(0.55, c(0.0))
        p.fillRect(layer.rect(), side)
        p.end()
        self.cache = layer
        return layer

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = self.rect()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), HERO_RADIUS, HERO_RADIUS)
        painter.setClipPath(clip)
        layer = self.cover_layer(rect)
        if self.old is not None and self.old.size() == rect.size() and self.fade < 1.0:
            painter.drawPixmap(0, 0, self.old)
            painter.setOpacity(self.fade)
        painter.drawPixmap(0, 0, layer)
        painter.setOpacity(1.0)
        if self.card is not None and self.card.isVisible():       # soft shadow under the launch card
            from chira_ui_library import soft_shadow
            g = self.card.geometry()
            if self.card_shadow is None or self.card_shadow[2] != g.size():
                pm, pad = soft_shadow(g.size(), HERO_CARD_RADIUS, blur=12, alpha=150)
                self.card_shadow = (pm, pad, g.size())
            pm, pad, _ = self.card_shadow
            painter.drawPixmap(g.x() - pad, g.y() - pad + 5, pm)
        painter.setClipping(False)
        painter.setPen(QColor(255, 255, 255, 18))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), HERO_RADIUS, HERO_RADIUS)


class ToolGrid(QWidget):
    """Panels (a small heading and its buttons) in as many columns as the width allows (min ~240 px each)."""
    MIN_COLUMN = 240

    def __init__(self):
        super().__init__()
        self.panels = []
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(8, 8, 8, 8)
        self.grid.setSpacing(10)
        self.columns = 0

    def add_section(self, title, buttons):
        panel = QFrame()
        set_role(panel, "panel")
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(2)
        lay.addWidget(kicker_label(title))
        for b in buttons:
            lay.addWidget(b)
        lay.addStretch(1)
        self.panels.append(panel)
        self.columns = 0
        self.arrange()

    def arrange(self):
        width = self.width() - 16
        columns = max(1, min(len(self.panels), width // self.MIN_COLUMN)) if width > 0 else len(self.panels)
        if columns == self.columns:
            return
        self.columns = columns
        for panel in self.panels:
            self.grid.removeWidget(panel)
        for i, panel in enumerate(self.panels):
            self.grid.addWidget(panel, i // columns, i % columns)
        for c in range(len(self.panels)):
            self.grid.setColumnStretch(c, 1 if c < columns else 0)
        self.grid.setRowStretch(self.grid.rowCount(), 0)
        self.grid.setRowStretch((len(self.panels) - 1) // columns + 1, 1)     # spare height below, not inside

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()


class GamePageMixin:
    """Methods of Launcher (mixed in; self is the Launcher window)."""

    HERO_MIN, HERO_MAX = 130, 260

    def make_launch_buttons(self):
        self.launch_button = set_icon(QPushButton(tr("Launch")), "play", 20)
        self.launch_button.setMinimumHeight(46)
        self.launch_button.setDefault(True)
        set_role(self.launch_button, "launch")
        f = self.launch_button.font()
        f.setPointSizeF(f.pointSizeF() * 1.2)
        f.setBold(True)
        self.launch_button.setFont(f)
        self.launch_button.clicked.connect(
            lambda: self.launch_game() if self.game or self.library.games else self.add_folder())
        self.stop_button = set_icon(QPushButton(tr("Stop")), "square")
        self.stop_button.setEnabled(False)
        set_role(self.stop_button, "danger")
        self.stop_button.setToolTip(tr("Close the game") if WINDOWS else
                                    tr("Stop everything running in this game's prefix"))
        self.stop_button.clicked.connect(self.stop_game)
        self.diag_button = set_icon(QPushButton(tr("Diagnose")), "stethoscope")
        set_role(self.diag_button, "secondary")
        self.diag_button.setToolTip(tr("Why didn't it start / why did it crash? Reads the last launch's logs."))
        self.diag_button.clicked.connect(self.diagnose)
        self.tools_button = set_icon(QPushButton(tr("Tools")), "wrench")
        set_role(self.tools_button, "secondary")
        self.tools_button.clicked.connect(self.run_first_tool)
        for b in (self.stop_button, self.diag_button, self.tools_button):
            b.setMinimumHeight(32)

    def build_game_page(self, settings_page):
        """settings_page: the Launch settings form (engine, runtime, prefix, options), built in build_ui."""
        self.make_launch_buttons()
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(8, 8, 8, 8)
        box.setSpacing(8)

        # header: back + position in the library
        head = QHBoxLayout()
        back = QToolButton()                                 # a quiet toolbar button, like ‹ ›
        back.setText(tr("Library"))
        set_icon(back, "arrow-left")
        back.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        back.setToolTip(tr("Back to the library (Esc)"))
        back.clicked.connect(self.back_to_library)
        esc = QShortcut(QKeySequence(Qt.Key_Escape), page)
        esc.setContext(Qt.WidgetWithChildrenShortcut)          # only while the game page has focus
        esc.activated.connect(self.back_to_library)
        self.page_prev = QToolButton()
        set_icon(self.page_prev, "chevron-left")
        self.page_prev.setToolTip(tr("Previous game in the library"))
        self.page_prev.clicked.connect(lambda: self.page_step(-1))
        self.page_next = QToolButton()
        set_icon(self.page_next, "chevron-right")
        self.page_next.setToolTip(tr("Next game in the library"))
        self.page_next.clicked.connect(lambda: self.page_step(1))
        self.page_pos = set_role(QLabel(""), "muted")
        self.page_pos.setAlignment(Qt.AlignCenter)        # fixed width (see update_hero): arrows never move
        head.addWidget(back)
        head.addStretch(1)
        head.addWidget(self.page_prev)
        head.addWidget(self.page_pos)
        head.addWidget(self.page_next)
        box.addLayout(head)

        # hero
        self.hero = HeroBanner()
        hero = QHBoxLayout(self.hero)
        hero.setContentsMargins(16, 12, 12, 12)
        hero.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(2)
        left.addStretch(1)
        # status chip (click: pick another status) and rating, in the cover's empty top-left corner
        self.hero_status = QToolButton()
        self.hero_status.setPopupMode(QToolButton.InstantPopup)
        self.hero_status.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.hero_status.setCursor(Qt.PointingHandCursor)
        self.hero_status.setToolTip(tr("Library status: click to change it (filter on it in Library → Filter)"))
        status_menu = QMenu(self.hero_status)
        for key, name in lib.STATUSES:
            status_menu.addAction(self.status_dot(key), name, lambda k=key: self.set_game_status(k))
        self.hero_status.setMenu(status_menu)
        self.stars = StarRating()
        self.stars.changed.connect(self.set_rating)
        self.hero_kicker = QLabel()                 # ENGINE · ARCH, small caps above the title
        kf = self.hero_kicker.font()
        kf.setPointSizeF(max(7.5, kf.pointSizeF() - 1.5))
        kf.setWeight(QFont.DemiBold)
        kf.setCapitalization(QFont.AllUppercase)
        kf.setLetterSpacing(QFont.PercentageSpacing, 110)
        self.hero_kicker.setFont(kf)
        self.hero_title = TitleLabel()
        tf = self.hero_title.font()
        tf.setLetterSpacing(QFont.PercentageSpacing, 97)
        self.hero_title.setFont(tf)
        self.hero_title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.hero_facts = QLabel()
        self.hero_facts.setWordWrap(True)
        self.hero_vr = QLabel()                 # "plays without a headset" for games with Unity's VR simulator
        self.hero_vr.setWordWrap(True)
        self.hero_vr.setMinimumWidth(1)
        self.hero_vr.hide()
        for label in (self.hero_title, self.hero_facts):
            label.setMinimumWidth(1)       # a long name without spaces must not set the window's minimum width
        # "QLabel { }" selectors: a bare rule would also style the label's right-click menu (big white text)

        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(self.hero_status)
        top.addWidget(self.stars)
        self.hero_copies = QToolButton()              # the same game more than once: which copy this is, and the others
        self.hero_copies.setPopupMode(QToolButton.InstantPopup)
        self.hero_copies.setCursor(Qt.PointingHandCursor)
        self.hero_copies.setToolTip(tr("This game is in your library more than once: switch to another copy or remove one"))
        copies = QMenu(self.hero_copies)
        copies.setToolTipsVisible(True)
        copies.aboutToShow.connect(lambda: self.fill_copies_menu(copies, self.review_entry()))
        self.hero_copies.setMenu(copies)
        self.hero_copies.hide()
        top.addWidget(self.hero_copies)
        top.addStretch(1)
        left.insertLayout(0, top)
        left.addWidget(self.hero_kicker)
        left.addWidget(self.hero_title)
        left.addWidget(self.hero_facts)
        left.addWidget(self.hero_vr)
        hero.addLayout(left, 1)

        card = QFrame()
        card.setObjectName("heroCard")
        self.hero_card_frame = card
        self.style_hero_card()
        grid = QGridLayout(card)
        grid.setContentsMargins(12, 12, 12, 12)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.page_more = set_role(QToolButton(), "secondary")
        set_icon(self.page_more, "ellipsis-vertical")
        self.page_more.setToolTip(tr("More for this game"))
        self.page_more.setPopupMode(QToolButton.InstantPopup)
        self.page_more.setFixedWidth(40)
        self.page_more.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.page_more.setStyleSheet("QToolButton::menu-indicator { image: none; width: 0; }")
        more = QMenu(self.page_more)
        more.aboutToShow.connect(lambda: self.build_page_menu(more))
        self.page_more.setMenu(more)
        grid.addWidget(self.launch_button, 0, 0)
        grid.addWidget(self.page_more, 0, 1)
        # Diagnose · Tools · Stop: three equal buttons in their own row, each as wide as the widest label
        # ("⚠  Diagnose"), so a label change or a long tool name never moves or covers the others.
        row = QHBoxLayout()
        row.setSpacing(8)
        for b in (self.diag_button, self.tools_button, self.stop_button):
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            row.addWidget(b, 1)
        grid.addLayout(row, 1, 0, 1, 2)
        self.hero_card = card
        self.hero.card = card
        self.fit_hero_card()
        hero.addWidget(card, 0, Qt.AlignBottom)
        box.addWidget(self.hero)

        # small tabs
        self.page_tabs = QTabWidget()
        self.page_tabs.setDocumentMode(True)
        self.page_tabs.setObjectName("pageTabs")              # underlined tabs (chira_styles.ALWAYS)
        self.page_tabs.addTab(self.build_overview_tab(), tr("Overview"))
        self.page_tabs.addTab(self.scrolled(settings_page), tr("Launch settings"))
        self.page_tabs.addTab(self.build_tools_tab(), tr("Saves && tools"))
        self.page_tabs.addTab(self.build_notes_tab(), tr("Notes && tags"))
        box.addWidget(self.page_tabs, 1)

        page.installEventFilter(self)
        self.game_page_ref = page
        self.game_page = page
        return page

    ABOUT_RETRY = 7 * 86400        # a game nothing was found for is looked up again after a week

    def build_overview_tab(self):
        """The game's description and screenshots, from the page of the site it was found on (Steam, VNDB,
        DLsite, Ryuugames, Otomi). Looked up the first time the game is opened; kept in the cache."""
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(4, 8, 4, 4)
        box.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(6)
        self.overview_source = set_role(QLabel(), "muted")
        self.overview_source.setOpenExternalLinks(False)
        self.overview_source.linkActivated.connect(open_private)
        self.overview_source.setWordWrap(True)
        self.overview_source.setMinimumWidth(1)
        self.overview_translate = set_icon(QToolButton(), "languages")
        self.overview_translate.setText(tr("To English"))
        self.overview_translate.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.overview_translate.setToolTip(tr("Machine-translate the description (Google Translate)"))
        self.overview_translate.clicked.connect(self.translate_about)
        self.overview_pick = set_icon(QToolButton(), "globe")
        self.overview_pick.setText(tr("Choose page…"))
        self.overview_pick.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.overview_pick.setToolTip(tr("Pick the page the description and screenshots come from (a search "
                                         "result, or a pasted {PAGE_SITES} link)"
                                      ).format(PAGE_SITES=covers.PAGE_SITES))
        self.overview_pick.clicked.connect(self.choose_about_page)
        self.overview_refresh = set_icon(QToolButton(), "refresh-cw")
        self.overview_refresh.setToolTip(tr("Look for the description and screenshots again"))
        self.overview_refresh.clicked.connect(lambda: self.update_about(force=True))
        head.addWidget(self.overview_source, 1)
        head.addWidget(self.overview_translate)
        head.addWidget(self.overview_pick)
        head.addWidget(self.overview_refresh)
        box.addLayout(head)
        self.overview_text = QLabel()
        self.overview_text.setWordWrap(True)
        self.overview_text.setMinimumWidth(1)
        self.overview_text.setTextFormat(Qt.PlainText)
        self.overview_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.overview_text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.overview_strip = QListWidget()                 # screenshots in one row; click one to see it big
        self.overview_strip.setObjectName("aboutShots")
        self.overview_strip.setViewMode(QListWidget.IconMode)
        self.overview_strip.setFlow(QListWidget.LeftToRight)
        self.overview_strip.setWrapping(False)
        self.overview_strip.setMovement(QListWidget.Static)
        self.overview_strip.setIconSize(QSize(240, 135))
        self.overview_strip.setSpacing(4)
        self.overview_strip.setFrameShape(QFrame.NoFrame)
        self.overview_strip.setFixedHeight(135 + 30)
        self.overview_strip.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.overview_strip.setHorizontalScrollMode(QListWidget.ScrollPerPixel)
        self.overview_strip.viewport().setAutoFillBackground(False)
        pal = self.overview_strip.palette()          # see-through without a stylesheet (that would swap the
        pal.setColor(QPalette.Base, QColor(0, 0, 0, 0))  # scroll bar for Qt's plain one)
        self.overview_strip.setPalette(pal)
        self.overview_strip.itemClicked.connect(lambda item: self.show_screenshot(item.data(Qt.UserRole)))
        self.overview_strip.itemDoubleClicked.connect(lambda item: self.show_screenshot(item.data(Qt.UserRole)))
        box.addWidget(self.overview_strip)
        box.addWidget(self.overview_text)
        box.addStretch(1)
        self.overview_busy = set()
        self.overview_shown = None
        return self.scrolled(page)

    def update_about(self, force=False):
        """Show the current game's description; look it up when it has none yet (or force)."""
        if not hasattr(self, "overview_text"):
            return
        entry = self.review_entry()
        self.show_about(entry)
        if not entry or not self.game:
            return
        stale = time.time() - float(entry.get("about_tried") or 0) > self.ABOUT_RETRY
        if force or (not entry.get("about") and stale):
            self.fetch_about(entry)

    def show_about(self, entry):
        path = entry["path"] if entry else None
        about = (entry or {}).get("about") or {}
        if about and not covers.allowed(about.get("source", "")):
            about = {}                                   # its site was switched off since (adult sites)
        busy = path in self.overview_busy
        if about:
            cached = self.translated_about(about)
            english = cached if about.get("show_en") else None
            self.overview_text.setText(english or about.get("text") or tr("No description on that page."))
            link = about.get("link") or ""
            where = html_escape(about.get("source", ""))
            self.overview_source.setText(tr("From {where}").format(where=where) + (tr(" · <a href=\"{html_escape}\">Open its page ↗</a>"
                                                            ).format(html_escape=html_escape(link))
                                                          if link.startswith("http") else ""))
            self.overview_translate.setVisible(bool(about.get("text")) and bool(
                covers.has_japanese(about.get("text")) or cached or covers.LANGUAGE != "en"))
            self.overview_translate.setText(tr("Original") if english else self.translate_label())
        else:
            self.overview_translate.hide()
            self.overview_text.setText(
                tr("Looking for a description and screenshots…") if busy else
                tr("No description found. Choose page… picks the game's page (a search result or a link);"
                   " ⟳ looks again.") if entry else "")
            self.overview_source.setText("")
        self.overview_refresh.setEnabled(bool(entry) and not busy)
        self.overview_pick.setEnabled(bool(entry) and not busy)
        if about and (entry or {}).get("about_page"):
            self.overview_source.setText(self.overview_source.text().replace("From ", "From your chosen page on ", 1))
        key = (path, about.get("fetched"), bool(about))
        if key != self.overview_shown:                     # thumbnails only when they changed
            self.overview_shown = key
            self.overview_strip.clear()
            for shot in lib.about_shots(path, entry) if about else []:
                pm = QPixmap(str(shot))
                if pm.isNull():
                    continue
                item = QListWidgetItem(QIcon(pm.scaled(240, 135, Qt.KeepAspectRatio, Qt.SmoothTransformation)), "")
                item.setData(Qt.UserRole, str(shot))
                item.setToolTip(tr("Click to see it big"))
                self.overview_strip.addItem(item)
        self.overview_strip.setVisible(self.overview_strip.count() > 0)

    def fetch_about(self, entry):
        path = entry["path"]
        if path in self.overview_busy:
            return
        self.overview_busy.add(path)
        self.show_about(entry)
        snapshot = dict(entry)
        use_cover_page = self.profiles.get("ui", {}).get("about_from_cover", True)
        bridge().run(lambda: lib.find_about(snapshot, use_cover_page), lambda result: self.about_done(path, result))

    def about_done(self, path, result):
        if not shiboken6.isValid(self.overview_text):      # the window closed while looking
            return
        self.overview_busy.discard(path)
        entry = self.library.get(path)
        if entry is None:
            return
        if isinstance(result, Exception):
            entry["about_tried"] = time.time()
            note_error(result)
        else:
            lib.store_about(entry, *result)
        self.library.save()
        current = self.review_entry()
        if current is not None and current.get("path") == entry.get("path"):   # still this game's page
            self.show_about(current)

    def choose_about_page(self):
        entry = self.review_entry(create=True)
        if not entry:
            return
        dialog = AboutPagePicker(self, entry)
        accepted = dialog.exec() == QDialog.Accepted
        page, automatic = dialog.page, dialog.automatic
        dialog.deleteLater()
        if not accepted:
            return
        if automatic:
            entry.pop("about_page", None)
        elif page:
            entry["about_page"] = {k: page[k] for k in ("source", "id", "link", "title") if k in page}
        else:
            return
        entry.pop("about", None)
        self.library.save()
        self.update_about(force=True)
        if page and not automatic and self.profiles.get("ui", {}).get("about_from_cover", True):
            self.cover_from_page(entry, page, dict(entry["about_page"]))

    def cover_from_page(self, entry, page, chosen):
        """Settings: Cover and description from the same page. The chosen page's cover replaces the game's
        (kept as it was when the page has no picture or it can't be downloaded)."""
        path = entry["path"]
        self.set_status(tr("Getting the cover from the chosen page…"), "info")

        def work():
            url = covers.page_cover(page)
            return covers.download(url) if url else None

        def done(data):
            entry = self.library.get(path)
            if entry is None or entry.get("about_page") != chosen:
                return                                   # the game is gone, or another page was chosen
            if isinstance(data, Exception) or not data or cover_icon(data) is None:
                self.set_status(tr("The chosen page has no cover picture; the cover stays as it was."), "warn")
                return
            entry["cover_page"] = covers.page_of(page) or dict(chosen)
            self.save_cover(entry, data)
            self.update_library_entry(entry, ("cover",))
            if shiboken6.isValid(self.overview_text):
                self.update_hero()
            self.set_status(tr("Cover from {get}.").format(get=page.get('source', 'the chosen page')), "ok")

        bridge().run(work, done)

    @staticmethod
    def translated_about(about):
        """The stored translation of a description, if it is in the language asked for now."""
        return about.get("text_en") if about.get("text_lang", "en") == covers.LANGUAGE else None

    @staticmethod
    def translate_label():
        return tr("To English") if covers.LANGUAGE == "en" else tr("Translate")

    def translate_about(self):
        entry = self.review_entry()
        about = (entry or {}).get("about")
        if not about:
            return
        if self.translated_about(about):
            about["show_en"] = not about.get("show_en")
            self.library.save()
            self.show_about(entry)
            return
        self.overview_translate.setEnabled(False)
        self.overview_translate.setText(tr("Translating…"))
        text, target = about.get("text", ""), covers.LANGUAGE

        def done(result):
            if not shiboken6.isValid(self.overview_translate):
                return
            self.overview_translate.setEnabled(True)
            current = self.review_entry() is entry
            if isinstance(result, Exception) or not result:
                if current:
                    self.overview_translate.setText(self.translate_label())
                    failed = isinstance(result, Exception)
                    self.set_status(tr("Translation failed (no connection?)") if failed else
                                    tr("Nothing to translate: the text is already in that language"), "warn")
                return
            about["text_en"], about["text_lang"], about["show_en"] = result, target, True
            self.library.save()
            if current:                                 # not over another game's page
                self.show_about(entry)
        bridge().run(lambda: covers.translate(text, target), done)

    def show_screenshot(self, path):
        shots = [self.overview_strip.item(i).data(Qt.UserRole) for i in range(self.overview_strip.count())]
        viewer = ScreenshotViewer(self, shots, shots.index(path) if path in shots else 0)
        viewer.exec()
        viewer.deleteLater()        # else every viewing keeps a full-size picture until the app closes

    def build_tools_tab(self):
        """The game's tools as a grid of small panels (Saves · Files · Translation): side by side when the
        window is wide enough, so a small window shows them all without scrolling."""
        grid = ToolGrid()

        def tile(text, slot, description, icon):
            button = set_icon(ActionRow(text, description, compact=True), icon)
            button.clicked.connect(slot)
            return button
        grid.add_section(tr("Saves"), [
            tile(tr("Find save game…"), lambda: self.find_saves(), tr("Full / 100 % saves from save-sharing sites: "
                    "Get this save downloads one and puts it where the game keeps its saves"), "save"),
            tile(tr("Guides and fixes…"), lambda: self.open_forums(None, "guides"), tr("Steam guides, PCGamingWiki and, with adult "
                 "sites on, the game's thread on F95zone or ULMF"), "message-circle-question-mark"),
            tile(tr("AppData"), self.open_prefix_appdata, tr("Where many games keep saves and settings"),
                 "folder-cog") if WINDOWS else
            tile(tr("Prefix AppData"), self.open_prefix_appdata, tr("This game's prefix AppData folder (saves, "
                                                                "configs)"),
                 "folder-cog")])
        install = tile(tr("Install runtimes ▾") if WINDOWS else tr("Install into prefix ▾"), lambda: None,
                       tr("Visual C++, DirectX 9, .NET, RPG Maker RTP") if WINDOWS else
                       tr("Visual C++, Japanese fonts, RPG Maker RTP into this game's prefix"), "package-plus")
        menu = QMenu(install)
        menu.aboutToShow.connect(lambda: self.build_install_menu(menu))
        install.setMenu(menu)
        grid.add_section(tr("Files"), [
            tile(tr("Game folder"), self.open_game_folder, tr("Open the game's folder"), "folder-open"), install])
        grid.add_section(tr("Translation"), [
            tile(tr("Unity Translator"), self.install_unity_translator,
                 tr("Install / update BepInEx + XUnity AutoTranslator (with backup)"), "languages"),
            tile(tr("Undo Unity Translator…"), self.restore_unity_translator,
                 tr("Put back the game files from before an install (each install keeps a backup)"), "undo-2")])
        return self.scrolled(grid)

    def build_notes_tab(self):
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(4, 8, 4, 4)
        grid.setColumnStretch(1, 1)
        self.page_tags = QLabel()
        self.page_tags.setWordWrap(True)
        self.page_tags.setMinimumWidth(1)
        self.page_tags.setTextFormat(Qt.PlainText)
        edit_tags = set_icon(set_role(QPushButton(tr("Edit tags…")), "secondary"), "tags")
        edit_tags.clicked.connect(lambda: self.edit_tags([self.review_entry(create=True)])
                                  if self.review_entry(create=True) else None)
        grid.addWidget(QLabel(tr("Tags")), 0, 0)
        grid.addWidget(self.page_tags, 0, 1)
        grid.addWidget(edit_tags, 0, 2)
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText(tr("Notes / review: what you thought, routes, fixes that worked… "
                                              "(saved automatically; Library ⋯ → Export library)"))
        self.notes_edit.setTabChangesFocus(True)
        self.notes_edit.textChanged.connect(self.notes_changed)
        self.notes_edit.setMinimumHeight(40)
        self.notes_timer = QTimer(self)
        self.notes_timer.setSingleShot(True)
        self.notes_timer.setInterval(700)
        self.notes_timer.timeout.connect(self.save_notes)
        grid.addWidget(self.notes_edit, 1, 0, 1, 3)
        grid.setRowStretch(1, 1)
        return page

    def status_dot(self, key):
        """A small filled circle in the status colour (the chip's and the status menu's icon)."""
        size = 12
        pm = QPixmap(size * 2, size * 2)
        pm.setDevicePixelRatio(2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(STATUS_DOT[key]))
        p.drawEllipse(QRectF(2, 2, size - 4, size - 4))
        p.end()
        return QIcon(pm)

    def update_status_chip(self):
        entry = self.review_entry()
        copies = len(self.copies_of(entry)) if self.game and entry else 0
        self.hero_copies.setVisible(bool(copies))
        if not self.game:
            self.hero_status.hide()
            self.stars.hide()
            return
        status = lib.status_of(entry) if entry else "not_started"
        pal = QApplication.palette()                     # as in style_hero_card
        w, fg = pal.window().color(), pal.windowText().color().name()
        self.hero_status.setIcon(self.status_dot(status))
        self.hero_status.setText(f"{lib.STATUS_NAMES[status]}  ▾")
        if copies:
            version = dupes.version(entry)
            self.hero_copies.setText((tr("Version {version}").format(version=version) + "  ·  " if version else "")
                                     + tr("{count} copies").format(count=copies + 1) + "  ▾")
        chip = (
            f"QToolButton {{ color: {fg}; background: rgba({w.red()},{w.green()},{w.blue()},0.88); border: none;"
            " border-radius: 6px; padding: 2px 8px; }"
            f" QToolButton:hover {{ background: rgba({w.red()},{w.green()},{w.blue()},0.97); }}"
            " QToolButton::menu-indicator { image: none; width: 0; }")
        self.hero_status.setStyleSheet(chip)
        self.hero_copies.setStyleSheet(chip)
        self.hero_status.show()
        self.stars.show()

    def build_page_menu(self, menu):
        menu.clear()
        entry = self.review_entry()
        if not entry:
            menu.addAction(tr("No game selected")).setEnabled(False)
            return
        self.add_launch_with_menu(menu, str(self.game) if self.game else "")
        self.add_name_menu(menu, entry)
        menu.addAction(menu_icon("tag"), tr("Tags…"), lambda: self.edit_tags([entry]))
        self.add_status_menu(menu, [entry])
        menu.addAction(menu_icon("clock"), tr("Edit play time…"), lambda: self.edit_play_time(entry))
        menu.addSeparator()
        menu.addAction(menu_icon("image"), tr("Find cover && name…"), lambda: self.find_cover(entry))
        self.add_wrong_cover(menu, entry)
        if (entry.get("cover_page") or {}).get("link") and self.library.cover(entry["path"]):
            menu.addAction(menu_icon("globe"), tr("Open the cover's page ↗"),
                           lambda: open_private(entry["cover_page"]["link"]))
        menu.addAction(menu_icon("save"), tr("Find save game…"), lambda: self.find_saves(entry))
        menu.addAction(menu_icon("message-circle-question-mark"), tr("Guides and fixes…"), lambda: self.open_forums(entry, "guides"))
        menu.addAction(menu_icon("folder-open"), tr("Open game folder"), self.open_game_folder)
        menu.addSeparator()
        hidden = bool(entry.get("hidden"))
        menu.addAction(menu_icon("eye" if hidden else "eye-off"), tr("Unhide") if hidden else tr("Hide"),
                       lambda: self.set_hidden([entry], not hidden))
        menu.addAction(menu_icon("trash"), tr("Remove from library…"), lambda: self.remove_entries([entry]))

    # ------------------------------------------------------

    def page_order(self):
        """Games in the order the library shows them (its sort and filters)."""
        view = getattr(self, "library_list", None)
        if view is None:
            return []
        return [view.item(i).data(Qt.UserRole) for i in range(view.count()) if view.item(i).data(Qt.UserRole)]

    def page_step(self, delta):
        order = self.page_order()
        if not order:
            return
        here = str(self.game) if self.game else None
        i = order.index(here) + delta if here in order else 0
        path = order[i % len(order)]
        self.open_game_page(path)

    def open_game_page(self, path):
        if not path or not Path(path).is_file():
            return
        if str(self.game) != str(path):
            self.select_game(path)
        failed = str(path) in getattr(self, "failed_launches", set())
        self.page_tabs.setCurrentIndex(1 if failed else 0)
        self.tabs.setCurrentWidget(self.game_page)

    def back_to_library(self):
        self.tabs.setCurrentWidget(self.library_page)
        self.follow_game_in_library()
        self.library_list.setFocus()

    def fit_hero_card(self):
        """Card width from the widest of the small buttons' labels (in the current font and style)."""
        fm = self.diag_button.fontMetrics()
        each = max(fm.horizontalAdvance(t) for t in (tr("Diagnose"), tr("Stop"), "MTool  ")) + 34 + 22   # + icon and gap
        self.hero_card.setFixedWidth(3 * each + 2 * 8 + 24)

    def fit_hero(self):
        page = getattr(self, "game_page", None)
        if page is None:
            return
        h = max(self.HERO_MIN, min(self.HERO_MAX, int(page.height() * 0.42)))
        if self.hero.height() != h:
            self.hero.setFixedHeight(h)
        size = 15 + (h - self.HERO_MIN) * 11 // (self.HERO_MAX - self.HERO_MIN)     # 15..26 pt
        if getattr(self, "hero_font", None) != size:
            self.hero_font = size
            self.style_hero_text()
            self.hero_title.setMaximumHeight(int(size * 1.45 * 2 * 1.4))

    def style_hero_card(self):
        """Launch card: the window colour, mostly opaque, with a faint light rim (follows the theme)."""
        if not hasattr(self, "hero_card_frame"):
            return
        w = QApplication.palette().window().color()         # the window's own palette is one theme behind at start
        a = getattr(self, "theme_cfg", {}).get("card_opacity", 75) / 100
        self.hero_card_frame.setStyleSheet(
            f"QFrame#heroCard {{ background: rgba({w.red()},{w.green()},{w.blue()},{a:.2f}); border: 1px solid "
            f"rgba(255,255,255,0.10); border-radius: {HERO_CARD_RADIUS}px; }}")

    def style_hero_text(self):
        """Hero text in the theme's text colour: the cover fades into the window colour under it, so this
        reads on light and dark themes alike. "QLabel { }" selectors keep the right-click menu normal."""
        if not hasattr(self, "hero_title"):
            return
        fg = QApplication.palette().windowText().color()
        rgb = f"{fg.red()},{fg.green()},{fg.blue()}"
        size = getattr(self, "hero_font", 20)
        self.hero_title.setStyleSheet(f"QLabel {{ color: rgb({rgb}); background: transparent; "
                                      f"font-size: {size}pt; font-weight: 700; }}")
        self.hero_kicker.setStyleSheet(f"QLabel {{ color: rgba({rgb},0.70); background: transparent; }}")
        self.hero_facts.setStyleSheet(f"QLabel {{ color: rgba({rgb},0.82); background: transparent; }}")
        self.hero_vr.setStyleSheet(f"QLabel {{ color: {theme.color('accent_label')}; background: transparent; "
                                   "font-weight: 600; }")
        self.hero.cache = None
        self.hero.update()

    def update_vr_note(self):
        """The cover's line for games that ship Unity's VR simulator: they play on the desktop when no VR
        runtime is visible, which is what VR Off does."""
        if not hasattr(self, "hero_vr"):
            return
        entry = self.review_entry() if self.game else None
        has_sim = bool(entry) and engines.VR_SIMULATOR in (entry.get("engine") or "").split(" · ")
        if not has_sim:
            self.hero_vr.hide()
            return
        off = self.vr_combo.currentData() == "off"
        self.hero_vr.setText(tr("Plays without a VR headset") + ("" if off else tr(" · set VR to Off in Launch settings")))
        self.hero_vr.setToolTip(tr("This VR game ships Unity's VR simulator. With VR Off (Launch settings) the "
                                   "game finds no headset and starts the simulator on the desktop:\nW A S D to "
                                   "move, hold right-click and move the mouse to look, click to select.\nA "
                                   "game can ship it without using it: launch once to see."))
        self.hero_vr.show()

    def update_hero(self):
        if not hasattr(self, "hero"):
            return
        entry = self.review_entry()
        game = self.game
        self.hero.set_cover(self.library.cover(game) if game else None)
        empty = not game and not self.library.games          # nothing to launch: the main button fills the library
        if empty != self.launch_button.property("addFolder"):
            self.launch_button.setProperty("addFolder", empty)
            self.launch_button.setText(tr("Add folder…") if empty else tr("Launch"))
            set_role(self.launch_button, "primary" if empty else "launch")
            set_icon(self.launch_button, "folder-plus" if empty else "play", 20)
        self.diag_button.setEnabled(bool(game))
        if not game:
            self.hero_kicker.setText("")
            self.hero_title.setText(tr("No game yet"))
            self.hero_facts.setText(tr("Pick one in the Library, Add folder…, or drop an .exe on the window"))
            self.hero_vr.hide()
            self.update_status_chip()
            self.update_about()
        else:
            self.hero_title.setText(breakable(entry["name"] if entry else game.stem))
            facts = []
            self.hero_kicker.setText((entry or {}).get("engine") or "")
            if entry:
                if entry.get("play_seconds"):
                    facts.append(tr("{time_text} played").format(time_text=duration_text(entry["play_seconds"])))
                facts.append(tr("last played {ago}").format(ago=lib.ago(entry['last_played'])) if entry.get("last_played")
                             else tr("not played yet"))
                if not game.is_file():
                    facts.insert(0, tr("⚠ exe missing"))
            self.hero_facts.setText("  ·  ".join(facts))
            self.update_vr_note()
            self.update_status_chip()
            self.update_about()
            tags = (entry or {}).get("tags", [])
            self.page_tags.setText("  ".join(f"#{t}" for t in tags) if tags else tr("No tags yet"))
        order = self.page_order()
        here = str(game) if game else None
        position = tr("{value} of {count}")
        self.page_pos.setText(position.format(value=order.index(here) + 1 if here in order else "–", count=len(order)))
        widest = position.format(value=max(len(order), 999), count=max(len(order), 999))
        self.page_pos.setFixedWidth(self.page_pos.fontMetrics().horizontalAdvance(widest) + 12)
        for b in (self.page_prev, self.page_next):
            b.setEnabled(len(order) > 1 or (bool(order) and here not in order))
