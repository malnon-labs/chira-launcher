"""Theme editor, background image (cover, blur, tint, parallax) and see-through panels."""
from chira_i18n import tr  # noqa: E402
from chira_common import *  # noqa: F401,F403
from chira_dialogs import *  # noqa: F401,F403
from chira_theme import COLOR_KEYS, THEME_PRESETS, preset_theme
from chira_icons import set_icon



THEME_DIR = DATA_DIR / "themes"
THEME_DEFAULTS = {
    "bg_enabled": True,
    "bg_source": "cover_or_image",   # cover | image | cover_or_image
    "bg_image": "",
    "bg_fit": "fill",            # fill | fit | stretch | center | tile
    "bg_align": "center",        # center | top | bottom | left | right
    "bg_offset_x": 0,
    "bg_offset_y": 0,
    "bg_blur": 8,                # px
    "bg_tint": 61,               # % of the window colour laid over the image
    "bg_pixelated": False,
    "bg_parallax": 77,           # 0..100
    "bg_parallax_reverse": True,
    "colors_enabled": False,
    "color_window": "",
    "color_accent": "",
    "color_launch": "",
    "color_tint": "",
    "color_text": "",            # minor colours: text, lists/fields/cards, borders (empty = automatic)
    "color_panel": "",
    "color_border": "",
    "library_opacity": 19,       # % library list / cards background
    "field_opacity": 90,         # % text boxes, dropdowns, buttons
    "panel_opacity": 55,         # % window-colour backdrop behind the tab content (over the image)
    "font_custom": False,
    "font_family": "",
    "font_size": 10,
    "hero_blur": False,
    "ui_style": "console",       # chira_styles: console (default) | tactile | classic (the v0.1.0 look)
    "card_opacity": 75,          # % library cards, Settings/Tools panels, the game page's launch card
    "animations": True,          # card hover fade, header cover cross-fade
}
THEME_FILE_KIND = "chira-theme"
OLD_THEME_FILE_KINDS = ("windows-game-launcher-theme",)   # exported before the rename; still imported


def clean_theme(cfg):
    """Keep only known keys with values of the right type (a hand-edited or foreign theme file can't
    break the dialog); numbers are clamped to 0…200 / -2000…2000."""
    out = {}
    for key, default in THEME_DEFAULTS.items():
        if key not in cfg:
            continue
        value = cfg[key]
        if isinstance(default, bool):
            if isinstance(value, bool):
                out[key] = value
        elif isinstance(default, int):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                limit = 2000 if key.startswith("bg_offset") else 200
                out[key] = max(-limit if key.startswith("bg_offset") else 0, min(limit, int(value)))
        elif isinstance(value, str):
            out[key] = value
    return out


def blur_pixmap(pix, radius):
    """Gaussian blur; the image is padded first so the edges don't fade to transparent."""
    if radius <= 0 or pix.isNull():
        return pix
    pad = int(radius * 2)
    w, h = pix.width(), pix.height()
    padded = QPixmap(w + 2 * pad, h + 2 * pad)
    padded.fill(Qt.transparent)
    p = QPainter(padded)
    p.drawPixmap(pad, pad, pix)
    # stretch the edge rows/columns into the padding
    p.drawPixmap(QRectF(0, pad, pad, h), pix, QRectF(0, 0, 1, h))
    p.drawPixmap(QRectF(pad + w, pad, pad, h), pix, QRectF(w - 1, 0, 1, h))
    p.drawPixmap(QRectF(pad, 0, w, pad), pix, QRectF(0, 0, w, 1))
    p.drawPixmap(QRectF(pad, pad + h, w, pad), pix, QRectF(0, h - 1, w, 1))
    for (x, y, sx, sy) in ((0, 0, 0, 0), (pad + w, 0, w - 1, 0), (0, pad + h, 0, h - 1), (pad + w, pad + h, w - 1, h - 1)):
        p.drawPixmap(QRectF(x, y, pad, pad), pix, QRectF(sx, sy, 1, 1))
    p.end()
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(padded)
    effect = QGraphicsBlurEffect()
    effect.setBlurRadius(radius)
    effect.setBlurHints(QGraphicsBlurEffect.QualityHint)
    item.setGraphicsEffect(effect)
    scene.addItem(item)
    out = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QPainter(out)
    scene.render(p, QRectF(0, 0, w, h), QRectF(pad, pad, w, h))
    p.end()
    return QPixmap.fromImage(out)


class ColorButton(QPushButton):
    """Shows a colour swatch; click = pick, right-click = back to automatic."""
    changed = Signal()

    def __init__(self, auto_text=tr("Auto")):
        super().__init__()
        self.value = ""
        self.auto_text = auto_text
        self.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)     # a long translation widens it
        self.setToolTip(tr("Click to pick · right-click for automatic"))
        self.clicked.connect(self.pick)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda _p: self.set_value("", emit=True))

    def sizeHint(self):
        hint = super().sizeHint()
        hint.setWidth(max(116, hint.width()))     # room for a colour code; setMinimumWidth would cut long texts
        return hint

    def minimumSizeHint(self):
        return self.sizeHint()

    def set_value(self, value, emit=False):
        self.value = value or ""
        if self.value:
            swatch = QPixmap(28, 14)
            swatch.fill(QColor(self.value))
            self.setIcon(QIcon(swatch))
            self.setText(self.value)
        else:
            self.setIcon(QIcon())
            self.setText(self.auto_text)
        if emit:
            self.changed.emit()

    def pick(self):
        start = QColor(self.value) if self.value else self.palette().window().color()
        color = QColorDialog.getColor(start, self, tr("Pick a colour"))
        if color.isValid():
            self.set_value(color.name(), emit=True)


class ThemeDialog(QDialog):
    """Background and colour editor; every change previews live on the launcher."""

    def __init__(self, launcher):
        super().__init__(launcher)
        self.launcher = launcher
        self.original = dict(launcher.theme_cfg)
        self.setWindowTitle(tr("Theme"))
        box, outer = scroll_body(self)   # on a small screen the settings scroll, Save/Cancel stay visible
        self.loading = False

        def combo(items):
            c = QComboBox()
            for key, text in items:
                c.addItem(text, key)
            c.currentIndexChanged.connect(self.changed)
            return c

        self.slider_values = {}

        def slider(lo, hi, tip, unit=" %"):
            sl = QSlider(Qt.Horizontal)
            sl.setRange(lo, hi)
            sl.setToolTip(tip)
            sl.setMinimumWidth(160)
            value = self.slider_values[sl] = QLabel(f"{lo}{unit}")
            value.setMinimumWidth(48)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            sl.valueChanged.connect(lambda v: value.setText(f"{v}{unit}"))
            sl.valueChanged.connect(self.changed)
            return sl

        def check(text):
            cb = QCheckBox(text)
            cb.toggled.connect(self.changed)
            return cb

        # two columns, so everything is on screen at once: the picture on the left, the look on the right
        columns = QHBoxLayout()
        columns.setSpacing(32)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(8)
        right.setSpacing(8)
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        box.addLayout(columns)

        # --- background ---
        left.addWidget(set_role(QLabel(tr("Background")), "section"))
        self.bg_enabled = check(tr("Show a background image"))
        left.addWidget(self.bg_enabled)
        grid = QGridLayout()
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        self.bg_source = combo((("cover", tr("Selected game's cover")), ("image", tr("My image")),
                                ("cover_or_image", tr("Game cover, else my image"))))
        choose = set_icon(set_role(QPushButton(tr("Choose image…")), "secondary"), "image")
        choose.clicked.connect(self.choose_image)
        self.image_label = set_role(QLabel(), "hint")
        self.image_label.setWordWrap(True)
        self.bg_fit = combo((("fill", tr("Fill (crop)")), ("fit", tr("Fit")), ("stretch", tr("Stretch")),
                             ("center", tr("Original size")), ("tile", tr("Tile"))))
        self.bg_align = combo((("center", tr("Center")), ("top", tr("Top")), ("bottom", tr("Bottom")),
                               ("left", tr("Left")), ("right", tr("Right"))))
        self.offset_x, self.offset_y = QSpinBox(), QSpinBox()
        for sp in (self.offset_x, self.offset_y):
            sp.setRange(-2000, 2000)
            sp.setSuffix(" px")
            sp.valueChanged.connect(self.changed)
        self.bg_blur = slider(0, 40, tr("Blur radius"), " px")
        self.bg_tint = slider(0, 100, tr("How much of the window colour covers the image (higher = easier to read)"))
        self.bg_parallax = slider(0, 100, tr("Image follows the mouse a little"))
        self.bg_pixelated = check(tr("Pixelated (sharp pixels)"))
        self.bg_reverse = check(tr("Reverse parallax"))

        row = 0
        grid.addWidget(QLabel(tr("Image")), row, 0)
        grid.addWidget(self.bg_source, row, 1, 1, 3)
        row += 1
        grid.addWidget(choose, row, 1)
        grid.addWidget(self.image_label, row, 2, 1, 2)
        row += 1
        grid.addWidget(QLabel(tr("Size")), row, 0)
        grid.addWidget(self.bg_fit, row, 1)
        grid.addWidget(QLabel(tr("Align")), row, 2)
        grid.addWidget(self.bg_align, row, 3)
        row += 1
        grid.addWidget(QLabel(tr("Offset X")), row, 0)
        grid.addWidget(self.offset_x, row, 1)
        grid.addWidget(QLabel("Y"), row, 2, Qt.AlignRight)
        grid.addWidget(self.offset_y, row, 3)
        row += 1
        for label, widget in ((tr("Blur"), self.bg_blur), (tr("Tint"), self.bg_tint), (tr("Parallax"), self.bg_parallax)):
            line = QHBoxLayout()
            line.addWidget(widget, 1)
            line.addWidget(self.slider_values[widget])
            grid.addWidget(QLabel(label), row, 0)
            grid.addLayout(line, row, 1, 1, 3)
            row += 1
        grid.addWidget(self.bg_pixelated, row, 1)
        grid.addWidget(self.bg_reverse, row, 2, 1, 2)
        left.addLayout(grid)
        self.bg_widgets = [w for w in (self.bg_source, choose, self.bg_fit, self.bg_align, self.offset_x,
                                       self.offset_y, self.bg_blur, self.bg_tint, self.bg_parallax,
                                       self.bg_pixelated, self.bg_reverse)]

        # --- panels & text ---
        left.addSpacing(16)
        left.addWidget(set_role(QLabel(tr("Panels & text")), "section"))
        grid = QGridLayout()
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        self.library_opacity = slider(0, 100, tr("Library list / cards background (0 = fully see-through)"))
        self.field_opacity = slider(0, 100, tr("Text boxes, dropdowns and buttons (0 = fully see-through)"))
        self.panel_opacity = slider(0, 100, tr("Backdrop behind the tab content: the image stays vivid around it, "
                                               "controls stay readable on it"))
        self.card_opacity = slider(0, 100, tr("Library cards, Settings / Tools panels and the game page's launch "
                                              "card (lower = more of the background cover shows through)"))
        for n, (label, widget) in enumerate(((tr("Library"), self.library_opacity),
                                             (tr("Cards && panels"), self.card_opacity),
                                             (tr("Fields && buttons"), self.field_opacity),
                                             (tr("Content panel"), self.panel_opacity))):
            grid.addWidget(QLabel(label.replace("&&", "&")), n, 0)
            grid.addWidget(widget, n, 1)
            grid.addWidget(self.slider_values[widget], n, 2)
        self.font_custom = check(tr("Font"))
        self.font_family = QFontComboBox()
        self.font_family.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.font_family.setMinimumContentsLength(12)
        self.font_family.currentFontChanged.connect(self.changed)
        self.font_size = QSpinBox()
        self.font_size.setRange(6, 24)
        self.font_size.setSuffix(" pt")
        self.font_size.valueChanged.connect(self.changed)
        row = QHBoxLayout()
        row.addWidget(self.font_family, 1)
        row.addWidget(self.font_size)
        grid.addWidget(self.font_custom, 4, 0)
        grid.addLayout(row, 4, 1, 1, 2)
        left.addLayout(grid)
        left.addStretch(1)

        # --- colours ---
        head = QHBoxLayout()
        head.addWidget(set_role(QLabel(tr("Colours")), "section"))
        head.addStretch(1)
        self.preset = QComboBox()
        self.preset.addItem(tr("Preset…"), "")
        for p in THEME_PRESETS:
            self.preset.addItem(f"{p['name']} — {p['note']}", p["id"])
        self.preset.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.preset.setMinimumContentsLength(18)
        self.preset.setToolTip(tr("Replaces the colours below with a ready-made look; background and font stay"))
        self.preset.activated.connect(self.apply_preset)
        head.addWidget(self.preset)
        right.addLayout(head)
        self.colors_enabled = check(tr("Use my colours"))
        right.addWidget(self.colors_enabled)
        grid = QGridLayout()
        grid.setVerticalSpacing(8)
        self.color_window = ColorButton(tr("System"))
        self.color_accent = ColorButton(tr("Default"))
        self.color_launch = ColorButton(tr("Green"))
        self.color_tint = ColorButton(tr("Window"))
        self.color_text = ColorButton(tr("Automatic"))
        self.color_panel = ColorButton(tr("Automatic"))
        self.color_border = ColorButton(tr("Automatic"))
        for n, (label, button, tip) in enumerate((
                (tr("Window"), self.color_window, tr("Window, fields and buttons; text turns white or black to match")),
                (tr("Accent"), self.color_accent, tr("Selection, primary buttons, links, focus")),
                (tr("Launch button"), self.color_launch, tr("The ▶ Launch Game button")),
                (tr("Image tint"), self.color_tint, tr("Colour laid over the background image")),
                (tr("Text"), self.color_text, tr("Text colour (automatic: white or black)")),
                (tr("Lists and fields"), self.color_panel, tr("Library list, text boxes, cards")),
                (tr("Borders"), self.color_border, tr("Outlines of fields, cards and buttons")))):
            button.changed.connect(self.changed)
            button.setToolTip(tip + tr("\nClick to pick · right-click for automatic"))
            grid.addWidget(QLabel(label), n // 2, (n % 2) * 2)
            grid.addWidget(button, n // 2, (n % 2) * 2 + 1)
        restore = set_icon(set_role(QPushButton(tr("Restore colours")), "secondary"), "rotate-ccw")
        restore.clicked.connect(self.restore_colors)
        grid.addWidget(restore, 3, 2, 1, 2)
        right.addLayout(grid)
        self.color_widgets = [self.color_window, self.color_accent, self.color_launch, self.color_tint,
                              self.color_text, self.color_panel, self.color_border, restore]

        # --- style ---
        right.addSpacing(16)
        right.addWidget(set_role(QLabel(tr("Style")), "section"))
        import chira_styles
        self.ui_style = combo([(k, n) for k, n, _ in chira_styles.STYLES])
        for i, (_k, _n, note) in enumerate(chira_styles.STYLES):
            self.ui_style.setItemData(i, note, Qt.ToolTipRole)
        self.ui_style_note = set_role(QLabel(), "hint")
        self.ui_style_note.setWordWrap(True)                # a long note must not widen the dialog
        self.ui_style_note.setMinimumWidth(1)
        self.ui_style.currentIndexChanged.connect(
            lambda i: self.ui_style_note.setText(chira_styles.STYLES[i][2]))
        style_row = QHBoxLayout()
        style_row.addWidget(QLabel(tr("Buttons & fields")))
        style_row.addWidget(self.ui_style)
        style_row.addStretch(1)
        right.addLayout(style_row)
        right.addWidget(self.ui_style_note)

        # --- game page ---
        right.addSpacing(16)
        right.addWidget(set_role(QLabel(tr("Game page")), "section"))
        self.hero_blur = check(tr("Blur the cover in the header"))
        self.hero_blur.setToolTip(tr("Off: the cover is sharp and only darkened under the text"))
        right.addWidget(self.hero_blur)
        self.animations = check(tr("Animations (card hover fade, header cover cross-fade)"))
        right.addWidget(self.animations)
        right.addStretch(1)

        # --- buttons ---
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        set_role(buttons.button(QDialogButtonBox.Save), "primary")
        for text, slot in ((tr("Import…"), self.import_theme), (tr("Export…"), self.export_theme),
                           (tr("Reset all"), lambda: self.load(THEME_DEFAULTS))):
            b = set_role(buttons.addButton(text, QDialogButtonBox.ActionRole), "secondary")
            b.clicked.connect(slot)
        self.preview_button = set_icon(set_role(buttons.addButton(tr("Hold to preview"),
                                                                  QDialogButtonBox.ResetRole), "secondary"), "image")
        self.preview_button.setToolTip(tr("Hides this window and the launcher's contents while held, "
                                          "to see the background on its own"))
        self.preview_button.pressed.connect(lambda: self.preview_background(True))
        self.preview_button.released.connect(lambda: self.preview_background(False))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        guard_wheel(self)
        self.load(self.original)
        fit_to_screen(self)

    def load(self, cfg):
        cfg = {**THEME_DEFAULTS, **clean_theme(cfg)}
        self.loading = True
        self.bg_enabled.setChecked(bool(cfg["bg_enabled"]))
        for widget, key in ((self.bg_source, "bg_source"), (self.bg_fit, "bg_fit"), (self.bg_align, "bg_align")):
            widget.setCurrentIndex(max(widget.findData(cfg[key]), 0))
        self.image = cfg["bg_image"]
        self.offset_x.setValue(int(cfg["bg_offset_x"]))
        self.offset_y.setValue(int(cfg["bg_offset_y"]))
        self.bg_blur.setValue(int(cfg["bg_blur"]))
        self.bg_tint.setValue(int(cfg["bg_tint"]))
        self.bg_parallax.setValue(int(cfg["bg_parallax"]))
        self.bg_pixelated.setChecked(bool(cfg["bg_pixelated"]))
        self.bg_reverse.setChecked(bool(cfg["bg_parallax_reverse"]))
        self.colors_enabled.setChecked(bool(cfg["colors_enabled"]))
        self.hero_blur.setChecked(bool(cfg["hero_blur"]))
        self.animations.setChecked(bool(cfg["animations"]))
        import chira_styles
        i = self.ui_style.findData(cfg["ui_style"])
        self.ui_style.setCurrentIndex(i if i >= 0 else self.ui_style.findData(chira_styles.DEFAULT))
        for key in ("library_opacity", "card_opacity", "field_opacity", "panel_opacity"):
            getattr(self, key).setValue(int(cfg[key]))
        self.font_custom.setChecked(bool(cfg["font_custom"]))
        system = self.launcher.system_font
        self.font_family.setCurrentFont(QFont(cfg["font_family"] or system.family()))
        self.font_size.setValue(int(cfg["font_size"]) if cfg["font_custom"] else
                                max(6, round(system.pointSizeF() if system.pointSizeF() > 0 else 10)))
        for key in COLOR_KEYS:
            getattr(self, "color_" + key).set_value(cfg["color_" + key])
        self.loading = False
        self.changed()

    def values(self):
        v = {
            "bg_enabled": self.bg_enabled.isChecked(),
            "bg_source": self.bg_source.currentData(),
            "bg_image": self.image,
            "bg_fit": self.bg_fit.currentData(),
            "bg_align": self.bg_align.currentData(),
            "bg_offset_x": self.offset_x.value(),
            "bg_offset_y": self.offset_y.value(),
            "bg_blur": self.bg_blur.value(),
            "bg_tint": self.bg_tint.value(),
            "bg_pixelated": self.bg_pixelated.isChecked(),
            "bg_parallax": self.bg_parallax.value(),
            "bg_parallax_reverse": self.bg_reverse.isChecked(),
            "colors_enabled": self.colors_enabled.isChecked(),
            "library_opacity": self.library_opacity.value(),
            "card_opacity": self.card_opacity.value(),
            "field_opacity": self.field_opacity.value(),
            "panel_opacity": self.panel_opacity.value(),
            "font_custom": self.font_custom.isChecked(),
            "font_family": self.font_family.currentFont().family(),
            "font_size": self.font_size.value(),
            "hero_blur": self.hero_blur.isChecked(),
            "animations": self.animations.isChecked(),
            "ui_style": self.ui_style.currentData(),
        }
        for key in COLOR_KEYS:
            v["color_" + key] = getattr(self, "color_" + key).value
        return v

    def changed(self, *_):
        if self.loading:
            return
        on = self.bg_enabled.isChecked()
        for w in self.bg_widgets:
            w.setEnabled(on)
        for w in self.color_widgets:
            w.setEnabled(self.colors_enabled.isChecked())
        self.bg_reverse.setEnabled(on and self.bg_parallax.value() > 0)
        self.panel_opacity.setEnabled(on)      # the backdrop only exists over a background image
        self.font_family.setEnabled(self.font_custom.isChecked())
        self.font_size.setEnabled(self.font_custom.isChecked())
        self.image_label.setText(short_path(self.image) if self.image else tr("No image chosen"))
        self.launcher.apply_theme(self.values())

    def preview_background(self, on):
        self.launcher.tabs.setVisible(not on)
        self.launcher.status.setVisible(not on)
        self.setWindowOpacity(0.0 if on else 1.0)     # not hidden: the held button must get the release

    def apply_preset(self, _index=None):
        preset_id = self.preset.currentData()
        if preset_id:
            self.load({**self.values(), **preset_theme(preset_id)})
        self.preset.setCurrentIndex(0)

    def restore_colors(self):
        self.loading = True
        for key in COLOR_KEYS:
            getattr(self, "color_" + key).set_value("")
        self.loading = False
        self.changed()

    def choose_image(self):
        start = str(Path(self.image).parent) if self.image else str(HOME / "Pictures")
        path, _ = QFileDialog.getOpenFileName(self, tr("Background image"), start,
                                              (tr("Images") + " (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;" + tr("All files") + " (*)"))
        if path:
            self.image = path
            if self.bg_source.currentData() == "cover":
                self.bg_source.setCurrentIndex(self.bg_source.findData("cover_or_image"))
            self.changed()

    def export_theme(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("Export theme"), str(HOME / "launcher-theme.json"),
                                              (tr("Theme") + " (*.json)"))
        if not path:
            return
        data = {"kind": THEME_FILE_KIND, "version": 1, "theme": self.values()}
        image = Path(self.image) if self.image else None
        if image and image.is_file():
            data["image_name"] = image.name
            data["image_data"] = base64.b64encode(image.read_bytes()).decode()   # theme works on any PC
        try:
            Path(path).write_text(json.dumps(data, indent=1), encoding="utf-8")
            self.launcher.set_status(tr("Theme exported to {short_path}").format(short_path=short_path(path)), "ok")
        except OSError as e:
            QMessageBox.warning(self, tr("Export failed"), str(e))

    def import_theme(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Import theme"), str(HOME), (tr("Theme") + " (*.json)"))
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if data.get("kind") not in (THEME_FILE_KIND, *OLD_THEME_FILE_KINDS) or not isinstance(data.get("theme"), dict):
                raise ValueError(tr("not a launcher theme file"))
            cfg = clean_theme(data["theme"])
            if data.get("image_data"):
                raw = base64.b64decode(data["image_data"])
                THEME_DIR.mkdir(parents=True, exist_ok=True)
                suffix = Path(data.get("image_name") or "image.png").suffix or ".png"
                target = THEME_DIR / (hashlib.sha1(raw).hexdigest()[:16] + suffix)
                target.write_bytes(raw)
                cfg["bg_image"] = str(target)
            elif cfg.get("bg_image") and not Path(cfg["bg_image"]).is_file():
                cfg["bg_image"] = ""
        except (OSError, ValueError, TypeError, AttributeError, base64.binascii.Error) as e:
            QMessageBox.warning(self, tr("Import failed"), f"{short_path(path)}\n\n{e}")
            return
        self.load(cfg)

    def reject(self):
        self.launcher.apply_theme(self.original)
        super().reject()

class ThemeMixin:
    """Methods of Launcher (mixed in; self is the Launcher window)."""

    # ------------------------------------------------------
    # Theme: background image + colours (Settings → Theme…)
    # ------------------------------------------------------

    def edit_theme(self):
        dialog = ThemeDialog(self)
        if dialog.exec() == QDialog.Accepted:
            self.apply_theme(dialog.values())
            self.profiles.setdefault("ui", {})["theme"] = self.theme_cfg
            write_json(PROFILES_FILE, self.profiles)
            self.set_status(tr("Theme saved"), "ok")
        dialog.deleteLater()

    def apply_theme(self, cfg):
        self.theme_cfg = {**THEME_DEFAULTS, **cfg}
        c = self.theme_cfg
        theme.set_style(c["ui_style"])
        theme.set_overrides({k: c["color_" + k] for k in COLOR_KEYS if k != "tint"} if c["colors_enabled"] else {})
        self.apply_font()
        self.apply_panels()
        if hasattr(self, "library_list"):
            self.tint_selection(self.library_list)     # a stylesheet change re-polishes it: keep the accent
        # library rows get their colours when they are built: rebuild them when one changed
        text = (QApplication.palette().text().color().name(), theme.color("accent_label"))
        if text != getattr(self, "list_text_color", text) and hasattr(self, "library_list"):
            self.refresh_library()
        self.list_text_color = text
        if hasattr(self, "about_text"):
            self.style_about()
        if hasattr(self, "classic_cb"):
            self.classic_cb.blockSignals(True)
            self.classic_cb.setChecked(c["ui_style"] == "classic")
            self.classic_cb.blockSignals(False)
        if hasattr(self, "library_list"):
            self.library_list.viewport().update()      # card opacity / accent
        if hasattr(self, "hero"):
            self.hero.set_blur(c["hero_blur"])
            self.hero.animate = bool(c.get("animations", True))
            self.fit_hero_card()
            self.style_hero_card()               # window / text colours may have changed
            self.style_hero_text()                 # font or style changed: the small buttons' widths
        self.colours_seen = self.app_colours()
        self.bg_key = None
        self.update_game_cover()
        if c["bg_enabled"] and c["bg_parallax"] > 0:
            self.parallax_timer.start()
        else:
            self.parallax_timer.stop()
            self.bg_shift = (0.0, 0.0)

    def apply_font(self):
        c = self.theme_cfg
        font = QFont(self.system_font)
        if c["font_custom"] and c["font_family"]:
            font.setFamily(c["font_family"])
            font.setPointSize(int(c["font_size"]))
        if QApplication.font() != font:
            QApplication.setFont(font)
            theme._last[0] = None
            theme.apply()               # title/section/hint sizes follow the base font

    def main_widgets(self, *types):
        found = []
        for t in types:
            found += [w for w in self.findChildren(t) if w.window() is self and w not in found]
        return found

    def apply_panels(self):
        """See-through library and fields: the theme's opacity sliders, done with per-widget palettes."""
        if not hasattr(self, "library_list"):
            return
        c = self.theme_cfg
        app_pal = QApplication.palette()

        def alpha_palette(widget, roles, pct):
            pal = QPalette()                  # nothing resolved = inherit everything ...
            if pct < 100:
                for role in roles:            # ... except these roles, made see-through
                    col = QColor(app_pal.color(role))
                    col.setAlphaF(pct / 100)
                    pal.setColor(role, col)
            widget.setPalette(pal)

        alpha_palette(self.library_list, (QPalette.Base, QPalette.AlternateBase), c["library_opacity"])
        alpha_palette(self.library_list.viewport(), (QPalette.Base, QPalette.AlternateBase), c["library_opacity"])
        self.tint_selection(self.library_list)
        for w in (self.history_page.table, self.history_page.table.viewport()):
            alpha_palette(w, (QPalette.Base, QPalette.AlternateBase), c["library_opacity"])
        self.tint_selection(self.history_page.table)
        for w in self.main_widgets(QLineEdit, QSpinBox):
            if not isinstance(w.parent(), (QComboBox, QSpinBox)):
                alpha_palette(w, (QPalette.Base,), c["field_opacity"])
        for w in self.main_widgets(QComboBox):
            alpha_palette(w, (QPalette.Button, QPalette.Base), c["field_opacity"])
        if hasattr(self, "notes_edit"):
            alpha_palette(self.notes_edit, (QPalette.Base,), c["field_opacity"])
            alpha_palette(self.notes_edit.viewport(), (QPalette.Base,), c["field_opacity"])
        for w in self.main_widgets(QPushButton, QToolButton):
            w.setProperty("glass", True)
            if w.property("role") is None:
                alpha_palette(w, (QPalette.Button,), c["field_opacity"])
        self.apply_glass_style()

    def apply_glass_style(self):
        """Launcher-level stylesheet: see-through tab pane over the image, content panel, glass buttons."""
        c = self.theme_cfg
        rules = []
        # Without a picture too, else the desktop's style paints its own, lighter page. Classic in the desktop's own
        # colours keeps that page.
        if not self.bg_source.isNull() or c.get("ui_style") != "classic" or theme.OVERRIDES.get("window"):
            win = QApplication.palette().window().color()       # the window's own palette is one theme behind at start
            fill = (f"rgba({win.red()},{win.green()},{win.blue()},{c['panel_opacity'] / 100:.2f})"
                    if c["panel_opacity"] else "transparent")
            rules.append(f"QTabWidget#mainTabs::pane {{ background: {fill}; border: 1px solid "
                         f"{theme.color('border_subtle')}; border-radius: 6px; top: -1px; }}")
        if c.get("ui_style") == "classic":         # v0.1.0: sections were plain, not boxed
            rules.append('QFrame[role="panel"] { background: transparent; border: none; }')
        else:
            panel = QColor(theme.color("surface_card"))
            rules.append(f'QFrame[role="panel"] {{ background: rgba({panel.red()},{panel.green()},{panel.blue()},'
                         f'{c["card_opacity"] / 100:.2f}); border: 1px solid {theme.color("border_subtle")}; '
                         'border-radius: 12px; }')
        if c["field_opacity"] < 100 and c.get("ui_style", "classic") == "classic":
            card = QColor(theme.color("surface_card"))
            a = c["field_opacity"] / 100
            rules.append(
                f'QPushButton[role="secondary"][glass="true"] {{ background: '
                f'rgba({card.red()},{card.green()},{card.blue()},{a:.2f}); }}\n'
                f'QPushButton[role="secondary"][glass="true"]:hover {{ background: {theme.color("hover_tint")}; }}\n'
                f'QPushButton[role="secondary"][glass="true"]:pressed {{ background: {theme.color("pressed_tint")}; }}\n'
                f'QPushButton[role="secondary"][glass="true"]:disabled {{ background: transparent; }}')
        sheet = "\n".join(rules)
        if self.styleSheet() != sheet:
            self.setStyleSheet(sheet)

    def showEvent(self, event):
        # Showing the window polishes every widget with the stylesheet, which drops the per-widget palettes
        # (library / field opacity): set them again once it is on screen.
        super().showEvent(event)
        if not getattr(self, "panels_after_show", False) and hasattr(self, "library_list"):
            self.panels_after_show = True
            QTimer.singleShot(0, self.apply_panels)

    def changeEvent(self, event):
        # KDE light/dark switch (a window with a stylesheet of its own only gets PaletteChange)
        if event.type() in (QEvent.ApplicationPaletteChange, QEvent.PaletteChange) and hasattr(self, "colours_seen"):
            QTimer.singleShot(0, self.follow_colours)
        super().changeEvent(event)

    def app_colours(self):
        pal = QApplication.palette()
        return pal.window().color().name(), pal.text().color().name(), pal.base().color().name(), pal.button().color().name()

    def follow_colours(self):
        """The desktop's colours changed (not the theme: apply_theme has done all this already)."""
        if self.colours_seen == self.app_colours():
            return
        self.colours_seen = self.app_colours()
        self.apply_panels()
        if hasattr(self, "hero"):
            self.style_hero_card()
            self.style_hero_text()
            self.update_status_chip()
        self.refresh_library()

    def background_path(self):
        c = self.theme_cfg
        if not c["bg_enabled"]:
            return None
        cover = self.library.cover(self.game) if self.game else None
        image = Path(c["bg_image"]) if c["bg_image"] and Path(c["bg_image"]).is_file() else None
        return {"cover": cover, "image": image, "cover_or_image": cover or image}.get(c["bg_source"], cover)

    def update_game_cover(self):
        if not hasattr(self, "tabs"):
            return
        path = self.background_path()
        try:
            key = (str(path), path.stat().st_mtime if path else 0)
        except OSError:
            key, path = ("None", 0), None
        if key != self.bg_key:
            self.bg_key = key
            self.bg_source = QPixmap(str(path)) if path else QPixmap()
        self.bg_cache = None
        self.apply_glass_style()
        self.update()

    def parallax_tick(self):
        """Follows the mouse while it hovers the window (focused or not); eases back to the
        centre when it leaves."""
        if self.bg_source.isNull() or not self.isVisible() or self.isMinimized():
            return
        cursor = QCursor.pos()
        target = (0.0, 0.0)
        if self.frameGeometry().contains(cursor):
            pos = self.mapFromGlobal(cursor)
            target = (max(-1.0, min(1.0, pos.x() / max(self.width(), 1) * 2 - 1)),
                      max(-1.0, min(1.0, pos.y() / max(self.height(), 1) * 2 - 1)))
        sx, sy = self.bg_shift
        nx, ny = sx + (target[0] - sx) * 0.2, sy + (target[1] - sy) * 0.2
        if abs(nx - target[0]) < 0.004 and abs(ny - target[1]) < 0.004:
            nx, ny = target
        if (nx, ny) != (sx, sy):
            self.bg_shift = (nx, ny)
            self.update()
        resting = (nx, ny) == target and target == (0.0, 0.0)
        interval = 250 if resting else 33               # idle: 4 checks/s instead of 30
        if self.parallax_timer.interval() != interval:
            self.parallax_timer.setInterval(interval)

    def render_background(self):
        """The image scaled/blurred for the current size, plus the parallax margin. Cached per size."""
        c = self.theme_cfg
        w, h = self.width(), self.height()
        margin = int(max(w, h) * 0.06 * c["bg_parallax"] / 100)
        mode = Qt.FastTransformation if c["bg_pixelated"] else Qt.SmoothTransformation
        src = self.bg_source
        fit = c["bg_fit"]
        if fit == "tile" or fit == "center":
            pix = src
        else:
            target = QSize(w + 2 * margin, h + 2 * margin)
            aspect = {"fill": Qt.KeepAspectRatioByExpanding, "fit": Qt.KeepAspectRatio,
                      "stretch": Qt.IgnoreAspectRatio}[fit]
            pix = src.scaled(target, aspect, mode)
        pix = blur_pixmap(pix, c["bg_blur"])
        return pix, margin

    def paintEvent(self, event):
        if self.bg_source.isNull():
            return super().paintEvent(event)
        c = self.theme_cfg
        key = (self.size(), c["bg_fit"], c["bg_blur"], c["bg_pixelated"], c["bg_parallax"])
        if self.bg_cache is None or self.bg_cache[0] != key:
            self.bg_cache = (key, self.render_background())
        pix, margin = self.bg_cache[1]
        sign = 1 if c["bg_parallax_reverse"] else -1      # default: image moves against the mouse
        dx = sign * self.bg_shift[0] * margin + c["bg_offset_x"]
        dy = sign * self.bg_shift[1] * margin + c["bg_offset_y"]
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().window())
        if c["bg_fit"] == "tile":
            painter.drawTiledPixmap(self.rect(), pix, QPoint(int(-dx) % max(pix.width(), 1),
                                                             int(-dy) % max(pix.height(), 1)))
        else:
            align = c["bg_align"]
            x = (0 if align == "left" else self.width() - pix.width() if align == "right"
                 else (self.width() - pix.width()) / 2)
            y = (0 if align == "top" else self.height() - pix.height() if align == "bottom"
                 else (self.height() - pix.height()) / 2)
            # keep the parallax margin off-screen when the image is anchored to an edge
            if align == "left":
                x -= margin
            elif align == "right":
                x += margin
            if align == "top":
                y -= margin
            elif align == "bottom":
                y += margin
            painter.drawPixmap(int(x + dx), int(y + dy), pix)
        tint = QColor(c["color_tint"]) if c["colors_enabled"] and c["color_tint"] else \
            QColor(self.palette().window().color())
        tint.setAlphaF(c["bg_tint"] / 100)
        painter.fillRect(self.rect(), tint)
        painter.end()
