"""Dialogs and small widgets of the launcher."""
from chira_common import *  # noqa: F401,F403



# ----------------------------------------------------------
# Cover picker
# ----------------------------------------------------------

def png_bytes(image):
    """QImage as PNG bytes. The QBuffer owns its data: QBuffer(QByteArray()) would write into a temporary that
    Python frees, and Qt aborts (heap corruption) when the image writer finishes."""
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if image is None or image.isNull() or not image.save(buffer, "PNG"):
        return b""
    return bytes(buffer.data())


class CoverPicker(QDialog):

    def __init__(self, parent, entry):
        super().__init__(parent)
        self.setWindowTitle(f"Cover & name — {entry['name']}")
        self.resize(640, 440)
        self.entry = entry
        self.generation = 0
        self.result_bytes = None
        self.result_title = None
        self.is_open = True
        self.picked = False          # True once the user chose a cover (click, keys, paste, file, drop)
        try:
            self.has_cover = bool(parent.library.cover(entry["path"]))
        except AttributeError:
            self.has_cover = False
        self.setAcceptDrops(True)

        box = QVBoxLayout(self)
        row = QHBoxLayout()
        self.query = QLineEdit(lib.search_query(entry)[0])
        self.query.returnPressed.connect(self.search)
        go = QPushButton("Search")
        go.clicked.connect(self.search)
        row.addWidget(self.query, 1)
        row.addWidget(go)
        box.addLayout(row)

        self.status = QLabel()
        set_role(self.status, "muted")
        box.addWidget(self.status)

        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(180, 100))
        self.grid.setGridSize(QSize(200, 150))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setWordWrap(True)
        self.grid.itemDoubleClicked.connect(lambda *_: (setattr(self, "picked", True), self.accept()))
        self.grid.itemClicked.connect(lambda *_: setattr(self, "picked", True))
        self.grid.itemActivated.connect(lambda *_: setattr(self, "picked", True))
        box.addWidget(self.grid, 1)

        self.generic = (entry["name"].lower() in lib.GENERIC_NAMES or len(entry["name"]) < 4)
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Name:"))
        self.name_edit = QLineEdit(entry["name"])
        self.name_edit.setToolTip("The game's name in the library. Change it here, or leave it.")
        name_row.addWidget(self.name_edit, 1)
        self.title_button = QPushButton("Use result's title")
        self.title_button.setToolTip("Copy the selected result's title into the name")
        self.title_button.setEnabled(False)
        self.title_button.clicked.connect(self.use_result_title)
        name_row.addWidget(self.title_button)
        self.english_button = QPushButton("To English")
        self.english_button.setToolTip("Machine-translate the name (Japanese → English)")
        self.english_button.clicked.connect(self.translate_name)
        name_row.addWidget(self.english_button)
        box.addLayout(name_row)
        self.grid.currentItemChanged.connect(self.on_pick)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        web = buttons.addButton("Search web ↗", QDialogButtonBox.ActionRole)
        web.setToolTip("Opens an image search (filters off) in a private browser window. Copy an "
                       "image there, then press Paste image, or drag it onto this window.")
        web_menu = QMenu(web)
        for name, template in covers.WEB_SEARCHES:
            web_menu.addAction(name, lambda t=template: open_private(
                covers.web_search_url(t, self.query.text().strip())))
        web.setMenu(web_menu)
        paste = buttons.addButton("Paste image", QDialogButtonBox.ActionRole)
        paste.setToolTip("Use an image or image link from the clipboard")
        paste.clicked.connect(self.paste_image)
        file_button = buttons.addButton("Image file…", QDialogButtonBox.ActionRole)
        file_button.clicked.connect(self.pick_file)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

        self.search(first=True)

    def search(self, first=False):
        self.generation += 1
        generation = self.generation
        self.grid.clear()
        self.status.setText("Searching…")
        queries = [self.query.text().strip()] if not first else lib.search_query(self.entry)
        path = self.entry["path"]

        def deliver(function, *args):
            bridge().post(lambda: function(*args) if alive(self) else None)

        def progress(text):
            deliver(self.show_progress, generation, text)

        def work():
            count = 0
            for candidate in covers.candidates(path, [q for q in queries if q], progress):
                if generation != self.generation or not self.is_open:
                    return
                try:
                    data = covers.download(candidate["url"])
                except Exception as error:
                    note_error(error)
                    continue
                count += 1
                deliver(self.add_candidate, (generation, candidate), data)
            deliver(self.add_candidate, (generation, None), count)

        threading.Thread(target=work, daemon=True).start()

    def show_progress(self, generation, text):
        if generation == self.generation and text:
            self.status.setText(f"{text}   ({self.grid.count()} found so far)")

    def use_bytes(self, data, title=None):
        if cover_icon(data) is None:
            QMessageBox.warning(self, "Not an image", "That is not an image Qt can read.")
            return
        self.result_bytes, self.result_title = data, title
        super().accept()

    def use_url(self, url):
        self.status.setText("Downloading…")
        def finished(data):
            if not alive(self):
                return
            if isinstance(data, Exception):
                self.status.setText(f"Download failed: {data}")
            else:
                self.use_bytes(data)
        bridge().run(lambda: covers.download(url), finished)

    def paste_image(self):
        mime = QApplication.clipboard().mimeData()
        if mime.hasImage():
            self.use_bytes(png_bytes(QApplication.clipboard().image()))
        elif mime.hasUrls() or mime.text().strip().startswith(("http://", "https://")):
            url = mime.urls()[0].toString() if mime.hasUrls() else mime.text().strip()
            self.use_url(url)
        else:
            self.status.setText("Clipboard has no image or image link. "
                                "In the browser: right-click the image → Copy Image.")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()

    def dropEvent(self, event):
        mime = event.mimeData()
        if mime.hasImage():
            self.use_bytes(png_bytes(mime.imageData()))
        elif mime.hasUrls():
            url = mime.urls()[0]
            if url.isLocalFile():
                self.use_bytes(Path(url.toLocalFile()).read_bytes())
            else:
                self.use_url(url.toString())

    def add_candidate(self, tagged, data):
        generation, candidate = tagged
        if generation != self.generation:
            return
        if candidate is None:
            self.status.setText(f"{data} results. Double-click one, or change the search text."
                                if data else "Nothing found. Try another name, or Search web ↗.")
            return
        icon = cover_icon(data, self.grid.iconSize())
        if icon is None:
            return
        item = QListWidgetItem(icon, f"{candidate['source']}: {candidate['title']}")
        item.setToolTip(f"{candidate['title']}\n{candidate['source']} {candidate.get('id', '')}")
        item.setData(Qt.UserRole, (data, candidate["title"]))
        self.grid.addItem(item)
        if self.grid.count() == 1:
            self.grid.setCurrentRow(0)

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Cover image", str(HOME / "Downloads"),
                                              "Images (*.png *.jpg *.jpeg *.webp *.bmp)")
        if path:
            self.use_bytes(Path(path).read_bytes())

    def on_pick(self, item, *_):
        self.title_button.setEnabled(item is not None)
        if item is not None and self.generic and self.name_edit.text() == self.entry["name"]:
            self.use_result_title()          # placeholder names like "Game" take the title

    def use_result_title(self):
        item = self.grid.currentItem()
        if item is not None:
            title = item.data(Qt.UserRole)[1]
            self.name_edit.setText(lib.title_name(title) or title)

    def translate_name(self):
        text = self.name_edit.text().strip()
        item = self.grid.currentItem()
        if not covers.has_japanese(text) and item is not None \
                and covers.has_japanese(item.data(Qt.UserRole)[1]):
            text = item.data(Qt.UserRole)[1]
        if not covers.has_japanese(text):
            self.status.setText("The name has no Japanese text to translate.")
            return
        self.status.setText("Translating…")
        self.english_button.setEnabled(False)

        def finished(result):
            if not alive(self):
                return
            self.english_button.setEnabled(True)
            if isinstance(result, Exception) or not result:
                self.status.setText(f"Translation failed: {result or 'no result'}")
            else:
                self.name_edit.setText(lib.title_name(result))
                self.status.setText("Machine translation, check it before saving.")
        bridge().run(lambda: covers.translate(re.sub(r"\[[^\]]*\]", " ", text).strip()), finished)

    def new_name(self):
        name = self.name_edit.text().strip()
        return name if name and name != self.entry["name"] else None

    def accept(self):
        item = self.grid.currentItem()
        if item is not None and self.has_cover and not self.picked:
            item = None                  # the auto-selected first hit never replaces an existing cover
        if item is None:
            if self.new_name() or self.grid.count():   # name change only (or nothing): cover stays
                super().accept()
            return
        self.result_bytes, self.result_title = item.data(Qt.UserRole)
        super().accept()

    def done(self, result):
        self.is_open = False      # late results from the search thread are dropped
        self.generation += 1
        super().done(result)


# ----------------------------------------------------------
# Tags dialog
# ----------------------------------------------------------

class TagDialog(QDialog):
    """Your tags (tick/untick) plus tags suggested by sites (tick to add)."""

    def __init__(self, parent, entries, all_tags):
        super().__init__(parent)
        self.entries = entries
        self.all_tags = all_tags
        self.is_open = True
        self.setWindowTitle("Tags" if len(entries) == 1 else f"Tags — {len(entries)} games")
        self.resize(380, 480)
        box = QVBoxLayout(self)
        self.list = QListWidget()
        box.addWidget(self.list, 1)
        self.new = QLineEdit()
        self.new.setPlaceholderText("New tags, comma separated (e.g. favorite, finished)")
        box.addWidget(self.new)
        self.info = WrapLabel(grey=True)
        box.addWidget(self.info)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        tick = buttons.addButton("Tick all site tags", QDialogButtonBox.ActionRole)
        tick.clicked.connect(self.tick_site_tags)
        self.refetch = buttons.addButton("Fetch from sites", QDialogButtonBox.ActionRole)
        self.refetch.clicked.connect(self.fetch)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.fill()
        if len(entries) == 1 and "site_tags" not in entries[0]:
            self.fetch()

    def header(self, text):
        item = QListWidgetItem(text)
        item.setFlags(Qt.NoItemFlags)
        font = QFont()
        font.setBold(True)
        item.setFont(font)
        self.list.addItem(item)

    def fill(self):
        self.list.clear()
        self.header("Your tags")
        for tag in sorted(self.all_tags, key=str.lower):
            have = sum(tag in e.get("tags", []) for e in self.entries)
            item = QListWidgetItem(tag)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if have == len(self.entries)
                               else Qt.PartiallyChecked if have else Qt.Unchecked)
            item.setData(Qt.UserRole, tag)
            self.list.addItem(item)
        suggestions = {}
        known = {t.lower() for t in self.all_tags}
        for entry in self.entries:
            for source, tags in visible_site_tags(entry).items():
                for tag in tags:
                    if tag.lower() not in known:
                        suggestions.setdefault(tag.lower(), [tag, []])
                        if source not in suggestions[tag.lower()][1]:
                            suggestions[tag.lower()][1].append(source)
        if suggestions:
            self.header("From sites — tick to add")
            for tag, sources in sorted(suggestions.values(), key=lambda v: (-len(v[1]), v[0].lower())):
                item = QListWidgetItem(f"{tag}    ({', '.join(sources)})")
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Unchecked)
                item.setData(Qt.UserRole, tag)
                self.list.addItem(item)
        fetched = [e for e in self.entries if "site_tags" in e]
        if not fetched:
            self.info.setText("Site tags not fetched yet.")
        elif not suggestions:
            self.info.setText("No site tags found for this game (it must match by id or exact title).")
        else:
            self.info.setText("Site tags come from pages where this exact game was found.")

    def fetch(self):
        if len(self.entries) != 1:
            self.info.setText("Fetching works on one game at a time (the library fetches the rest "
                              "in the background).")
            return
        entry = self.entries[0]
        path, queries = entry["path"], lib.search_query(entry)
        self.refetch.setEnabled(False)
        self.info.setText("Fetching tags from " + ("DLsite, F95zone, Ryuugames, Otomi, " if covers.NSFW else "")
                          + "Steam, GOG, Epic, itch.io, VNDB…")

        def store(tags):
            # The tags are kept even if the dialog was closed meanwhile.
            if isinstance(tags, Exception):
                tags = {}
            entry["site_tags"] = tags
            entry["site_tags_fetched"] = time.time()
            entry["site_tags_nsfw"] = covers.NSFW
            if alive(self):
                self.on_fetched()

        bridge().run(lambda: covers.site_tags(path, queries), store)

    def done(self, result):
        self.is_open = False
        super().done(result)

    def on_fetched(self):
        self.refetch.setEnabled(True)
        checked = self.checked_states()
        self.fill()
        self.restore_states(checked)

    def checked_states(self):
        return {self.list.item(i).data(Qt.UserRole): self.list.item(i).checkState()
                for i in range(self.list.count()) if self.list.item(i).data(Qt.UserRole)}

    def restore_states(self, states):
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item.data(Qt.UserRole) in states:
                item.setCheckState(states[item.data(Qt.UserRole)])

    def tick_site_tags(self):
        seen_header = 0
        for i in range(self.list.count()):
            item = self.list.item(i)
            if not item.data(Qt.UserRole):
                seen_header += 1
            elif seen_header == 2:
                item.setCheckState(Qt.Checked)

    def apply(self, entries):
        for i in range(self.list.count()):
            item = self.list.item(i)
            tag = item.data(Qt.UserRole)
            if not tag:
                continue
            for entry in entries:
                tags = entry.setdefault("tags", [])
                if item.checkState() == Qt.Checked and tag not in tags:
                    tags.append(tag)
                elif item.checkState() == Qt.Unchecked and tag in tags:
                    tags.remove(tag)
        for tag in (t.strip() for t in self.new.text().split(",")):
            if tag:
                for entry in entries:
                    if tag not in entry.setdefault("tags", []):
                        entry["tags"].append(tag)


# ----------------------------------------------------------
# Folder scan dialog
# ----------------------------------------------------------

class ScanDialog(QDialog):

    def __init__(self, parent, root, results, library):
        super().__init__(parent)
        self.setWindowTitle(f"Add games — {short_path(root)}")
        self.resize(640, 420)
        box = QVBoxLayout(self)
        info = QLabel(f"Found {len(results)} game folders. The likely exe is ticked; "
                      "other exes in the same folder are listed under it.")
        info.setWordWrap(True)
        box.addWidget(info)

        self.list = QListWidget()
        # Compare real paths, so a game reached through a symlink is not added a second time.
        known = {os.path.realpath(p) for p in library.games}
        for game_dir, exes in results:
            real = [os.path.realpath(exe) for exe in exes]
            folder_known = any(r in known for r in real)    # another exe of this game is in the library
            for index, exe in enumerate(exes):
                in_library = library.get(exe) is not None or real[index] in known
                if index == 0:
                    text = f"{lib.display_name(exe, root)}   —   {short_path(exe)}"
                else:
                    text = f"      ↳ {exe.name}"
                if in_library:
                    text += "   (in library)"
                elif folder_known and index == 0:
                    text += "   (this game is in the library with another exe)"
                item = QListWidgetItem(text)
                item.setData(Qt.UserRole, str(exe))
                item.setToolTip(str(exe))
                if in_library:
                    item.setFlags(Qt.ItemIsEnabled)
                else:
                    item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Checked if index == 0 and not folder_known else Qt.Unchecked)
                self.list.addItem(item)
        box.addWidget(self.list, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Add ticked")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

    def selected(self):
        return [Path(self.list.item(i).data(Qt.UserRole)) for i in range(self.list.count())
                if self.list.item(i).flags() & Qt.ItemIsUserCheckable
                and self.list.item(i).checkState() == Qt.Checked]


class DefaultsDialog(QDialog):
    """Runtime, prefix and options a game gets the first time it is opened."""

    def __init__(self, parent, protons, defaults, current):
        super().__init__(parent)
        self.setWindowTitle("New-game defaults")
        self.current = current
        box = QVBoxLayout(self)
        box.addWidget(set_role(QLabel("Defaults for new games"), "title"))
        info = QLabel("Used the first time you open a game. Games you already set up keep their own "
                      "settings; change those on their Game tab.")
        info.setWordWrap(True)
        info.setFixedWidth(440)
        set_role(info, "hint")
        box.addWidget(info)

        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        self.runtime = QComboBox()
        ge = latest_ge(protons)
        self.runtime.addItem(f"Latest GE-Proton (now {ge})" if ge else "Latest GE-Proton (none installed)",
                             GE_LATEST)
        self.runtime.insertSeparator(1)
        for name in protons:
            self.runtime.addItem(name, name)
        self.runtime.addItem("System Wine", "wine")
        self.prefix = QComboBox()
        self.prefix.addItem(shared_label(), "shared")
        self.prefix.addItem("Per-game (created automatically)", "auto")
        self.options = QLineEdit()
        self.options.setPlaceholderText("empty = none")
        grid.addWidget(QLabel("Runtime"), 0, 0)
        grid.addWidget(self.runtime, 0, 1)
        grid.addWidget(QLabel("Prefix"), 1, 0)
        grid.addWidget(self.prefix, 1, 1)
        grid.addWidget(QLabel("Launch options"), 2, 0)
        grid.addWidget(self.options, 2, 1)
        box.addLayout(grid)
        self.checks = {
            "jp_locale": QCheckBox("Japanese locale (ja_JP.UTF-8)"),
            "proton_log": QCheckBox("Proton log"),
            "gamescope": QCheckBox("Gamescope (1920×1080)"),
            "nvapi_off": QCheckBox("Disable NVAPI"),
        }
        for cb in self.checks.values():
            box.addWidget(cb)
        vr = QLabel("VR is always off for a new game.")
        set_role(vr, "muted")
        box.addWidget(vr)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        set_role(buttons.button(QDialogButtonBox.Save), "primary")
        copy = set_role(buttons.addButton("Copy from this game", QDialogButtonBox.ActionRole), "secondary")
        copy.setEnabled(current is not None)
        copy.clicked.connect(lambda: self.load(self.current, keep_ge=True))
        reset = set_role(buttons.addButton("Reset", QDialogButtonBox.ResetRole), "secondary")
        reset.clicked.connect(lambda: self.load(NEW_GAME_DEFAULTS))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        box.setSizeConstraint(QVBoxLayout.SetFixedSize)
        self.load({**NEW_GAME_DEFAULTS, **defaults})

    def load(self, s, keep_ge=False):
        s = {**NEW_GAME_DEFAULTS, **(s or {})}
        runtime = s["runtime"]
        if keep_ge and runtime == latest_ge([self.runtime.itemData(i) or "" for i in range(self.runtime.count())]):
            runtime = GE_LATEST          # copying a game on the newest GE keeps "latest"
        i = self.runtime.findData(runtime)
        self.runtime.setCurrentIndex(i if i >= 0 else 0)
        i = self.prefix.findData(s["prefix"])
        self.prefix.setCurrentIndex(i if i >= 0 else 0)   # named prefixes are per game, not a default
        self.options.setText(s["launch_options"])
        for key, cb in self.checks.items():
            cb.setChecked(bool(s[key]))

    def values(self):
        v = {"runtime": self.runtime.currentData(), "prefix": self.prefix.currentData(),
             "launch_options": self.options.text().strip()}
        v.update({key: cb.isChecked() for key, cb in self.checks.items()})
        return v


class StarRating(QWidget):
    """Five clickable stars; click the current value again to clear it."""
    changed = Signal(int)

    def __init__(self):
        super().__init__()
        self.value = 0
        self.hover = 0
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Your rating (click the same star again to clear)")
        f = self.font()
        f.setPointSizeF(f.pointSizeF() * 1.5 if f.pointSizeF() > 0 else 15)
        self.setFont(f)
        self.step = self.fontMetrics().horizontalAdvance("★") + 4
        self.setFixedSize(self.step * 5 + 2, self.fontMetrics().height() + 2)

    def set_value(self, value):
        self.value = int(value or 0)
        self.update()

    def star_at(self, x):
        return max(1, min(5, int(x // self.step) + 1))

    def mouseMoveEvent(self, event):
        self.hover = self.star_at(event.position().x()) if self.isEnabled() else 0
        self.update()

    def leaveEvent(self, event):
        self.hover = 0
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or not self.isEnabled():
            return
        n = self.star_at(event.position().x())
        self.value = 0 if n == self.value else n
        self.update()
        self.changed.emit(self.value)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setFont(self.font())
        on = QColor(theme.color("warning_text"))
        off = QColor(theme.color("text_muted"))
        if not self.isEnabled():
            on.setAlphaF(0.4)
            off.setAlphaF(0.4)
        shown = self.hover or self.value
        for i in range(5):
            p.setPen(on if i < shown else off)
            p.drawText(QRectF(i * self.step, 0, self.step, self.height()), Qt.AlignCenter,
                       "★" if i < shown else "☆")
        p.end()


class PlayTimeDialog(QDialog):
    def __init__(self, parent, entry):
        super().__init__(parent)
        self.setWindowTitle("Edit play time")
        box = QVBoxLayout(self)
        box.addWidget(set_role(QLabel(entry["name"]), "section"))
        seconds = int(entry.get("play_seconds") or 0)
        grid = QGridLayout()
        self.hours, self.minutes, self.sessions = QSpinBox(), QSpinBox(), QSpinBox()
        self.hours.setRange(0, 99999)
        self.hours.setSuffix(" h")
        self.minutes.setRange(0, 59)
        self.minutes.setSuffix(" min")
        self.sessions.setRange(0, 99999)
        self.hours.setValue(seconds // 3600)
        self.minutes.setValue(seconds % 3600 // 60)
        self.sessions.setValue(int(entry.get("play_count") or 0))
        grid.addWidget(QLabel("Play time"), 0, 0)
        grid.addWidget(self.hours, 0, 1)
        grid.addWidget(self.minutes, 0, 2)
        grid.addWidget(QLabel("Sessions"), 1, 0)
        grid.addWidget(self.sessions, 1, 1)
        box.addLayout(grid)
        hint = set_role(QLabel("The play report's daily history is not changed."), "hint")
        box.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        set_role(buttons.button(QDialogButtonBox.Save), "primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

    def seconds(self):
        return self.hours.value() * 3600 + self.minutes.value() * 60


class TagPrefsDialog(QDialog):
    """Mark tags as liked (♥) or disliked (✕); click a tag to cycle."""

    STATES = ("", "liked", "disliked")

    def __init__(self, parent, counts, liked, disliked):
        super().__init__(parent)
        self.setWindowTitle("Tag preferences")
        self.resize(420, 520)
        self.state = {t.lower(): "liked" for t in liked}
        self.state.update({t.lower(): "disliked" for t in disliked})
        box = QVBoxLayout(self)
        info = set_role(QLabel("Click a tag: ♥ liked → ✕ disliked → neutral. Games with a liked tag get a green "
                               "tint in the library, games with a disliked tag a red one (and the Filter menu can "
                               "hide them)."), "hint")
        info.setWordWrap(True)
        box.addWidget(info)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search tags…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.fill)
        box.addWidget(self.search)
        self.list = QListWidget()
        self.list.itemClicked.connect(self.cycle)
        box.addWidget(self.list, 1)
        self.counts = counts
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        set_role(buttons.button(QDialogButtonBox.Save), "primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.fill()

    def fill(self, *_):
        text = self.search.text().strip().lower()
        self.list.clear()
        order = sorted(self.counts.items(), key=lambda kv: ({"liked": 0, "disliked": 1}.get(
            self.state.get(kv[0].lower(), ""), 2), -kv[1], kv[0].lower()))
        for tag, count in order:
            if text and text not in tag.lower():
                continue
            item = QListWidgetItem()
            item.setData(Qt.UserRole, tag)
            self.paint(item)
            self.list.addItem(item)

    def paint(self, item):
        tag = item.data(Qt.UserRole)
        st = self.state.get(tag.lower(), "")
        mark = {"liked": "♥  ", "disliked": "✕  "}.get(st, "     ")
        item.setText(f"{mark}{tag}   ({self.counts[tag]})")
        item.setForeground(QColor(theme.color("success_text")) if st == "liked" else
                           QColor(theme.color("danger_text")) if st == "disliked" else
                           self.palette().text().color())

    def cycle(self, item):
        tag = item.data(Qt.UserRole).lower()
        st = self.STATES[(self.STATES.index(self.state.get(tag, "")) + 1) % 3]
        if st:
            self.state[tag] = st
        else:
            self.state.pop(tag, None)
        self.paint(item)

    def result_lists(self):
        names = {t.lower(): t for t in self.counts}
        liked = sorted(names.get(t, t) for t, st in self.state.items() if st == "liked")
        disliked = sorted(names.get(t, t) for t, st in self.state.items() if st == "disliked")
        return liked, disliked


class NameRulesDialog(QDialog):
    """Regex find → replace rules for game names, with a live preview on the library."""

    def __init__(self, parent, rules, entries, derive):
        super().__init__(parent)
        self.setWindowTitle("Name cleanup rules")
        self.resize(640, 560)
        self.entries = entries
        self.derive = derive              # (entry, rules) -> name
        box = QVBoxLayout(self)
        info = set_role(QLabel("Applied after the built-in cleaning (which already removes [tags], RJ codes, "
                               "versions, 64bit…) to every name you did not type yourself. Find is a regular "
                               "expression; Replace may use \\1 for groups. Empty Replace = delete."), "hint")
        info.setWordWrap(True)
        box.addWidget(info)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["On", "Find (regex)", "Replace with"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self.preview)
        box.addWidget(self.table, 1)
        row = QHBoxLayout()
        add = set_role(QPushButton("Add rule"), "secondary")
        add.clicked.connect(lambda: self.add_row({"find": "", "replace": "", "on": True}, edit=True))
        remove = set_role(QPushButton("Remove rule"), "secondary")
        remove.clicked.connect(self.remove_row)
        examples = set_role(QPushButton("Examples ▾"), "secondary")
        menu = QMenu(examples)
        for label, rule in (
                ("Remove “(Steam)” / “(DL)” left in names", {"find": r"\s*\((?:Steam|DL|DLsite)\)", "replace": ""}),
                ("Remove a trailing “Full”", {"find": r"\s+Full$", "replace": ""}),
                ("Remove “Final Version” / “Complete Edition”", {"find": r"(?i)\s*(final version|complete edition)$",
                                                                 "replace": ""}),
                ("Underscores and dots between words → spaces", {"find": r"(?<=\w)[_.](?=\w)", "replace": " "}),
        ):
            menu.addAction(label, lambda rule=rule: self.add_row({**rule, "on": True}))
        examples.setMenu(menu)
        row.addWidget(add)
        row.addWidget(remove)
        row.addWidget(examples)
        row.addStretch(1)
        box.addLayout(row)
        self.status = set_role(QLabel(), "hint")
        box.addWidget(self.status)
        self.changes = QListWidget()
        box.addWidget(self.changes, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Save && rename")
        set_role(buttons.button(QDialogButtonBox.Save), "primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.loading = True
        for rule in rules:
            self.add_row(rule)
        self.loading = False
        self.preview()

    def add_row(self, rule, edit=False):
        self.loading = True
        r = self.table.rowCount()
        self.table.insertRow(r)
        on = QTableWidgetItem()
        on.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        on.setCheckState(Qt.Checked if rule.get("on", True) else Qt.Unchecked)
        self.table.setItem(r, 0, on)
        self.table.setItem(r, 1, QTableWidgetItem(rule.get("find", "")))
        self.table.setItem(r, 2, QTableWidgetItem(rule.get("replace", "")))
        self.loading = False
        self.preview()
        if edit:
            self.table.editItem(self.table.item(r, 1))

    def remove_row(self):
        rows = sorted({i.row() for i in self.table.selectedItems()}, reverse=True)
        for r in rows or [self.table.rowCount() - 1]:
            if r >= 0:
                self.table.removeRow(r)
        self.preview()

    def rules(self):
        out = []
        for r in range(self.table.rowCount()):
            find = (self.table.item(r, 1).text() if self.table.item(r, 1) else "").strip()
            if find:
                out.append({"on": self.table.item(r, 0).checkState() == Qt.Checked, "find": find,
                            "replace": self.table.item(r, 2).text() if self.table.item(r, 2) else ""})
        return out

    def preview(self, *_):
        if self.loading:
            return
        errors = []
        for n, rule in enumerate(self.rules(), 1):
            try:
                re.compile(rule["find"])
            except re.error as e:
                errors.append(f"rule {n}: {e}")
        rules = self.rules()
        self.changes.clear()
        changed = 0
        for e in sorted(self.entries, key=lambda e: e["name"].lower()):
            before = self.derive(e, [])
            after = self.derive(e, rules)
            if after != before:
                changed += 1
                self.changes.addItem(f"{before}   →   {after}")
        text = f"{changed} of {len(self.entries)} names change with these rules"
        if errors:
            text = "⚠ " + "; ".join(errors) + " · " + text
        self.status.setText(text)


class BarChart(QWidget):
    """Simple bar chart: values (seconds) with labels; hover shows the exact time."""

    def __init__(self):
        super().__init__()
        self.values, self.labels, self.tips = [], [], []
        self.setMinimumHeight(180)
        self.setMouseTracking(True)

    def set_data(self, values, labels, tips):
        self.values, self.labels, self.tips = values, labels, tips
        self.update()

    def bar_rect(self, i):
        n = max(len(self.values), 1)
        w = (self.width() - 8) / n
        top = max(self.values or [0]) or 1
        h = (self.height() - 26) * (self.values[i] / top)
        return QRectF(4 + i * w + w * 0.15, self.height() - 20 - h, w * 0.7, h)

    def mouseMoveEvent(self, event):
        n = max(len(self.values), 1)
        i = int((event.position().x() - 4) / ((self.width() - 8) / n))
        self.setToolTip(self.tips[i] if 0 <= i < len(self.tips) else "")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        accent = QColor(theme.color("accent"))
        muted = QColor(theme.color("text_muted"))
        p.setPen(QColor(theme.color("border_subtle")))
        p.drawLine(4, self.height() - 20, self.width() - 4, self.height() - 20)
        n = len(self.values)
        every = max(1, n // 12)
        for i in range(n):
            r = self.bar_rect(i)
            if self.values[i] > 0:
                p.setPen(Qt.NoPen)
                p.setBrush(accent)
                p.drawRoundedRect(r, 3, 3)
            if i % every == 0:
                p.setPen(muted)
                p.drawText(QRectF(r.center().x() - 30, self.height() - 18, 60, 16), Qt.AlignCenter, self.labels[i])
        if not any(self.values):
            p.setPen(muted)
            p.drawText(self.rect(), Qt.AlignCenter, "No play time in this period")
        p.end()


class PlayReportDialog(QDialog):
    """Weekly / monthly / yearly play time from the per-day history (entry["play_days"])."""

    def __init__(self, parent, entries):
        super().__init__(parent)
        self.setWindowTitle("Play report")
        self.resize(560, 520)
        self.entries = entries
        self.mode = "week"
        self.anchor = datetime.now()
        box = QVBoxLayout(self)
        row = QHBoxLayout()
        self.mode_buttons = []
        for key, text in (("week", "Week"), ("month", "Month"), ("year", "Year")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setChecked(key == self.mode)
            b.clicked.connect(lambda _c, key=key: self.set_mode(key))
            self.mode_buttons.append(b)
            row.addWidget(b)
        theme.segment_row(self.mode_buttons)
        group = QButtonGroup(self)
        for b in self.mode_buttons:
            group.addButton(b)
        row.addStretch(1)
        prev_b = set_role(QPushButton("◀"), "secondary")
        prev_b.clicked.connect(lambda: self.move(-1))
        next_b = set_role(QPushButton("▶"), "secondary")
        next_b.clicked.connect(lambda: self.move(1))
        self.period = set_role(QLabel(), "section")
        row.addWidget(prev_b)
        row.addWidget(self.period)
        row.addWidget(next_b)
        box.addLayout(row)
        self.total = set_role(QLabel(), "muted")
        box.addWidget(self.total)
        self.chart = BarChart()
        box.addWidget(self.chart, 1)
        box.addWidget(set_role(QLabel("Most played in this period"), "section"))
        self.top = QListWidget()
        box.addWidget(self.top, 1)
        first = min((d for e in entries for d in (e.get("play_days") or {})), default=None)
        note = set_role(QLabel(f"Daily history is recorded since {first}." if first else
                               "Daily history starts with your next play session."), "hint")
        box.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.refresh()

    def set_mode(self, mode):
        self.mode = mode
        self.anchor = datetime.now()
        self.refresh()

    def move(self, step):
        a = self.anchor
        if self.mode == "week":
            self.anchor = a + timedelta(days=7 * step)
        elif self.mode == "month":
            m = a.month - 1 + step
            self.anchor = a.replace(year=a.year + m // 12, month=m % 12 + 1, day=1)
        else:
            self.anchor = a.replace(year=a.year + step, day=1)
        self.refresh()

    def buckets(self):
        """[(label, tip, set_of_day_strings)] for the current period."""
        a = self.anchor.date()
        if self.mode == "week":
            start = a - timedelta(days=a.weekday())
            days = [start + timedelta(days=i) for i in range(7)]
            self.period.setText(f"{days[0]:%d %b} – {days[-1]:%d %b %Y}")
            return [(f"{d:%a}", f"{d:%a %d %b}", {d.isoformat()}) for d in days]
        if self.mode == "month":
            start = a.replace(day=1)
            nxt = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
            days = [start + timedelta(days=i) for i in range((nxt - start).days)]
            self.period.setText(f"{start:%B %Y}")
            return [(str(d.day), f"{d:%a %d %b}", {d.isoformat()}) for d in days]
        self.period.setText(str(a.year))
        out = []
        for m in range(1, 13):
            first = a.replace(month=m, day=1)
            nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
            out.append((f"{first:%b}", f"{first:%B %Y}",
                        {(first + timedelta(days=i)).isoformat() for i in range((nxt - first).days)}))
        return out

    def refresh(self):
        buckets = self.buckets()
        all_days = set().union(*(b[2] for b in buckets))
        values = []
        for label, tip, days in buckets:
            values.append(sum(sec for e in self.entries for d, sec in (e.get("play_days") or {}).items()
                              if d in days))
        tips = [f"{tip}: {duration_text(v)}" for (_l, tip, _d), v in zip(buckets, values)]
        self.chart.set_data(values, [b[0] for b in buckets], tips)
        per_game = []
        for e in self.entries:
            sec = sum(v for d, v in (e.get("play_days") or {}).items() if d in all_days)
            if sec:
                per_game.append((sec, e["name"]))
        per_game.sort(reverse=True)
        self.top.clear()
        for sec, name in per_game[:20]:
            self.top.addItem(f"{duration_text(sec)}   ·   {name}")
        self.total.setText(f"Total: {duration_text(sum(values))} · {len(per_game)} game{'s' * (len(per_game) != 1)}")


def grow_to_fit(dialog):
    """Make a dialog tall enough for its wrapped labels at its current width (Qt's own size hint is too small
    for word-wrapped text in some fonts, which squeezes the text)."""
    layout = dialog.layout()
    need = layout.totalHeightForWidth(dialog.width()) if layout.hasHeightForWidth() else layout.sizeHint().height()
    need = max(need, layout.totalMinimumSize().height())
    if need > dialog.height():
        dialog.resize(dialog.width(), need)
    dialog.setMinimumHeight(need)


class AISetupDialog(QDialog):
    """Friendly one-click setup of the Ask AI helper (opencode)."""

    def __init__(self, parent, ready_text="Ready! Asking the AI now…", update=None):
        """update: (installed tag, newest tag) to offer an update of the launcher's own copy instead."""
        super().__init__(parent)
        self.setWindowTitle("Update Ask AI helper" if update else "Turn on Ask AI")
        self.setMinimumWidth(480)
        self.ready_text = ready_text
        self.path = None
        self.cancel_flag = False
        self.is_open = True
        box = QVBoxLayout(self)
        title = QLabel("<h3>A new version of the Ask AI helper is out</h3>" if update
                       else "<h3>Ask AI needs a small free helper</h3>")
        box.addWidget(title)
        text = QLabel(
            "Ask AI uses <b>opencode</b>, a free, open-source program that looks up your game's error "
            "on the web and explains what to try.<br><br>"
            f"<span style='color:{theme.color('success_text')}'>✔</span> Free, no account or sign-up<br>"
            f"<span style='color:{theme.color('success_text')}'>✔</span> Installed only for this launcher: no password, "
            "nothing else on your computer changes<br>"
            f"<span style='color:{theme.color('success_text')}'>✔</span> Official download, checked before use (about 120 MB)<br>"
            f"<span style='color:{theme.color('success_text')}'>✔</span> Remove it any time: Tools tab → Remove Ask AI helper")
        if update:
            text = QLabel(f"opencode <b>{update[1]}</b> is available (this launcher has "
                          f"{update[0] or 'an older version'}). New versions fix searches and models that "
                          "stopped working.<br><br>Official download, checked before use (about 120 MB). "
                          "If you say not now, you are asked again only when a newer version comes out.")
        text.setWordWrap(True)
        text.setTextFormat(Qt.RichText)
        box.addWidget(text)
        self.bar = QProgressBar()
        self.bar.hide()
        self.state = QLabel()
        self.state.setWordWrap(True)
        box.addWidget(self.bar)
        box.addWidget(self.state)
        row = QHBoxLayout()
        row.addStretch(1)
        self.later = QPushButton("Not now")
        self.later.clicked.connect(self.reject)
        self.go = QPushButton("Update" if update else "Set it up for me")
        self.go.setDefault(True)
        set_role(self.go, "download")
        self.go.clicked.connect(self.start)
        for b in (self.later, self.go):
            b.setMinimumSize(150, 34)
        row.addWidget(self.later)
        row.addWidget(self.go)
        box.addLayout(row)

    def showEvent(self, event):
        super().showEvent(event)
        grow_to_fit(self)

    def run(self):
        self.exec()
        return self.path

    def start(self):
        self.go.setEnabled(False)
        self.go.setText("Setting up…")
        self.later.setText("Cancel")
        self.bar.show()
        self.bar.setRange(0, 0)
        self.state.setStyleSheet("")

        def progress(text, done, total):
            bridge().post(lambda: self.show_progress(text, done, total))
        bridge().run(lambda: ocsetup.install(progress, lambda: self.cancel_flag), self.finished)

    def show_progress(self, text, done, total):
        if not alive(self):
            return
        self.state.setText(text)
        if total:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(done * 1000 / total))

    def finished(self, result):
        if not alive(self):
            return
        if isinstance(result, Exception):
            self.bar.hide()
            set_role(self.state, "status", kind="bad")
            self.state.setText(f"Setup did not finish: {result}\nCheck your internet connection and try again.")
            self.go.setEnabled(True)
            self.go.setText("Try again")
            self.later.setText("Not now")
            return
        self.path = result
        set_role(self.state, "status", kind="ok")
        self.state.setText(self.ready_text)
        QTimer.singleShot(700, self.accept)

    def done(self, result):
        self.cancel_flag = True
        self.is_open = False
        super().done(result)


class ProtonSetupDialog(QDialog):
    """Download GE-Proton or UMU-Proton from GitHub into Steam's compatibilitytools.d (no admin rights).
    Nothing starts until the button is pressed."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Download Proton")
        self.setMinimumWidth(540)
        self.installed = None
        self.cancel_flag = False
        self.is_open = True
        box = QVBoxLayout(self)
        box.addWidget(QLabel("<h3>Get a Proton build for your games</h3>"))
        intro = QLabel("Proton is what runs Windows games on Linux. Pick one; each is about 500 MB.")
        intro.setWordWrap(True)
        box.addWidget(intro)
        self.choice = QButtonGroup(self)
        self.radios = {}
        for kind, (label, text, _api, _pattern) in protondl.KINDS.items():
            radio = QRadioButton(f"{label}" + ("  (recommended)" if kind == "ge" else ""))
            radio.setChecked(kind == "ge")
            self.choice.addButton(radio)
            self.radios[kind] = radio
            box.addWidget(radio)
            hint = set_role(QLabel(text), "hint")
            hint.setWordWrap(True)
            hint.setContentsMargins(24, 0, 0, 4)
            box.addWidget(hint)
        where = QLabel(f"Downloaded from the project's official GitHub page and checked before use. "
                       f"Installed in {short_path(protondl.target_dir())}: no password, nothing else on "
                       "your computer changes. Delete the folder to remove it.")
        where.setWordWrap(True)
        box.addWidget(where)
        self.bar = QProgressBar()
        self.bar.hide()
        self.state = QLabel()
        self.state.setWordWrap(True)
        box.addWidget(self.bar)
        box.addWidget(self.state)
        row = QHBoxLayout()
        row.addStretch(1)
        self.later = QPushButton("Not now")
        self.later.clicked.connect(self.reject)
        self.go = set_role(QPushButton("Download and install"), "download")
        self.go.setDefault(True)
        self.go.clicked.connect(self.start)
        for b in (self.later, self.go):
            b.setMinimumSize(150, 34)
        row.addWidget(self.later)
        row.addWidget(self.go)
        box.addLayout(row)

    def showEvent(self, event):
        super().showEvent(event)
        grow_to_fit(self)

    def kind(self):
        return next(k for k, r in self.radios.items() if r.isChecked())

    def start(self):
        self.go.setEnabled(False)
        self.go.setText("Working…")
        self.later.setText("Cancel")
        for r in self.radios.values():
            r.setEnabled(False)
        self.bar.show()
        self.bar.setRange(0, 0)
        self.state.setStyleSheet("")
        kind = self.kind()

        def progress(text, done, total):
            bridge().post(lambda: self.show_progress(text, done, total))
        bridge().run(lambda: protondl.install(kind, progress, lambda: self.cancel_flag), self.finished)

    def show_progress(self, text, done, total):
        if not alive(self):
            return
        self.state.setText(text)
        if total:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(done * 1000 / total))
        else:
            self.bar.setRange(0, 0)

    def finished(self, result):
        if not alive(self):
            return
        if isinstance(result, Exception):
            self.bar.hide()
            set_role(self.state, "status", kind="bad")
            self.state.setText(f"Download did not finish: {result}")
            self.go.setEnabled(True)
            self.go.setText("Try again")
            self.later.setText("Not now")
            for r in self.radios.values():
                r.setEnabled(True)
            self.cancel_flag = False
            return
        name, new = result
        self.installed = name
        set_role(self.state, "status", kind="ok")
        self.state.setText(f"Installed {name}." if new else f"{name} is already installed.")
        self.bar.hide()
        QTimer.singleShot(900, self.accept)

    def done(self, result):
        self.cancel_flag = True
        self.is_open = False
        super().done(result)


class DiagnoseDialog(QDialog):
    """Likely causes from the last launch's logs + error lines to search the web for."""

    RELAUNCH = 2
    SEARCH = (("Google", "https://www.google.com/search?q={}"),
              ("Bing", "https://www.bing.com/search?q={}"),
              ("Yandex", "https://yandex.com/search/?text={}"))

    def __init__(self, parent, exe, prefix, name, engine, game_log, context="", ui=None):
        super().__init__(parent)
        self.context = context
        self.ui = ui if ui is not None else {}
        self.game_log = Path(game_log)
        self.proc = None
        self.setWindowTitle(f"Diagnose — {name}")
        self.resize(720, 560)
        self.is_open = True
        self.name, self.engine = name, engine
        self.result = None

        box = QVBoxLayout(self)
        self.summary = QTextBrowser()
        self.summary.setOpenExternalLinks(False)
        self.summary.setHtml("<i>Reading logs…</i>")
        self.answer = QTextBrowser()
        self.answer.setOpenExternalLinks(True)
        self.answer.setPlaceholderText("Ask AI searches the web for these errors with opencode "
                                       "and writes its suggestion here.")
        self.views = QTabWidget()
        self.views.addTab(self.summary, "From the logs")
        self.views.addTab(self.answer, "AI answer")
        box.addWidget(self.views, 5)
        row = QHBoxLayout()
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)               # moving bar = still working
        self.busy.setMaximumHeight(10)
        self.busy.setTextVisible(False)
        self.busy_label = QLabel()
        set_role(self.busy_label, "status", kind="accent")
        row.addWidget(self.busy_label)
        row.addWidget(self.busy, 1)
        self.busy_row = QWidget()
        self.busy_row.setLayout(row)
        self.busy_row.hide()
        box.addWidget(self.busy_row)
        self.tick = QTimer(self)
        self.tick.timeout.connect(self.ai_tick)

        box.addWidget(QLabel("Error lines from the logs (pick one, edit the search, then search):"))
        self.errors = QListWidget()
        self.errors.currentItemChanged.connect(self.pick)
        self.errors.itemDoubleClicked.connect(lambda _: self.search(self.SEARCH[0][1]))
        box.addWidget(self.errors, 2)
        self.errors.setMinimumHeight(70)

        row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search terms")
        self.query.returnPressed.connect(lambda: self.search(self.SEARCH[0][1]))
        row.addWidget(self.query, 1)
        search = QPushButton("Search ↗")
        search.setToolTip("Opens a private browser window. Paths and addresses are already removed.")
        search.clicked.connect(lambda: self.search(self.SEARCH[0][1]))
        menu = QMenu(search)
        for label, template in self.SEARCH:
            menu.addAction(label, lambda t=template: self.search(t))
        menu.addAction("ProtonDB (game name)", lambda: open_private(
            "https://www.protondb.com/search?q=" + quote(self.name)))
        menu.addAction("Game name + linux proton (Google)", lambda: open_private(
            "https://www.google.com/search?q=" + quote(f'"{self.name}" proton linux')))
        more = QToolButton()
        more.setText("▾")
        more.setMenu(menu)
        more.setPopupMode(QToolButton.InstantPopup)
        row.addWidget(search)
        row.addWidget(more)
        box.addLayout(row)

        row = QHBoxLayout()
        row.addWidget(QLabel("Also gather (shown here and sent with Ask AI):"))
        self.exe, self.prefix = Path(exe), Path(prefix)
        self.facts = {}
        self.fact_boxes = {}
        for key, text, tip in (
                ("env", "Launch environment", "VR/Wine/Proton variables the launch used, OpenVR runtime, "
                                              "non-ASCII path. Paths are shortened."),
                ("system", "System info", "GPU + driver, Vulkan, 32-bit Vulkan packages, CPU, RAM, kernel, session."),
                ("prefix", "Prefix info", "Prefix 32/64-bit, winetricks verbs, DLLs next to the exe, exe bitness.")):
            box_ = QCheckBox(text)
            box_.setToolTip(tip)
            box_.setChecked(bool(self.ui.get("diag_facts", {}).get(key)))
            box_.toggled.connect(lambda on, k=key: self.toggle_facts(k, on))
            self.fact_boxes[key] = box_
            row.addWidget(box_)
            if box_.isChecked():
                self.toggle_facts(key, True)
        row.addStretch(1)
        box.addLayout(row)

        row = QHBoxLayout()
        self.logs_button = QPushButton("Open log ▾")
        self.logs_menu = QMenu(self.logs_button)
        self.logs_button.setMenu(self.logs_menu)
        row.addWidget(self.logs_button)
        copy = QPushButton("Copy report")
        copy.setToolTip("Copies the findings and error lines, e.g. to paste into a forum post or an AI chat.")
        copy.clicked.connect(self.copy_report)
        row.addWidget(copy)
        self.ask = QPushButton("Ask AI")
        set_role(self.ask, "primary")
        self.ask.setToolTip("Runs opencode (web search only; shell and file access are blocked) with the "
                            "cleaned report, the game's name, engine and runtime. Takes about 20–90 s.")
        self.ask.clicked.connect(lambda: self.ask_ai())
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setToolTip("opencode model (provider/model). Free OpenCode Zen models need no account.")
        self.model.addItem(self.ui.get("ai_model", AI_DEFAULT_MODEL))
        self.model.setMinimumWidth(280)     # "opencode/deepseek-v4.1-flash-free" fits
        self.opencode = ocsetup.find()
        self.update_to = None
        if self.opencode:
            bridge().run(self.free_models, self.fill_models)
            bridge().run(ocsetup.update_available, lambda tag: setattr(self, "update_to", tag)
                         if alive(self) and isinstance(tag, str) else None)
        row.addWidget(self.ask)
        row.addWidget(self.model)
        self.relaunch = QPushButton("Relaunch with Proton log")
        self.relaunch.setToolTip("Launches once with PROTON_LOG=1 (detailed, can be large); "
                                 "your saved options are not changed.")
        self.relaunch.clicked.connect(lambda: self.done(self.RELAUNCH))
        row.addWidget(self.relaunch)
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        box.addLayout(row)

        bridge().run(lambda: diag.analyze(exe, prefix, engine, game_log), self.show_result)

    def show_result(self, result):
        if not alive(self):
            return
        if isinstance(result, Exception):
            self.summary.setHtml(f"<b>Diagnosis failed:</b> {html_escape(str(result))}")
            return
        self.result = result
        colors = {"known": theme.color("danger_text"), "possible": theme.color("warning_text")}
        parts = []
        if result["findings"]:
            parts.append(f"<h3>Likely causes <span style='font-size:small;font-weight:normal;color:#888'>"
                         f"(<span style='color:{theme.color('danger_text')}'>known</span> = this line reliably means it, "
                         f"<span style='color:{theme.color('warning_text')}'>possible</span> = a common cause)</span></h3>")
            for f in result["findings"]:
                parts.append(
                    f"<p><span style='color:{colors.get(f['certainty'], '#888')}'><b>"
                    f"[{f['certainty']}]</b></span> <b>{html_escape(f['title'])}</b><br>"
                    f"→ {html_escape(f['advice'])}<br>"
                    f"<span style='color:#888'>{html_escape(f['source'])}: "
                    f"{html_escape(f['line'][:160])}</span></p>")
        else:
            parts.append(f"<h3 style='color:{theme.color('accent')}'>No known problem matched</h3>"
                         "<p>Search the error lines below.</p>")
        for ev in result.get("events", []):
            pre = (html_escape("\n".join(ev["before"][-12:]))
                   + f"\n<span style='color:{theme.color('danger_text')}'><b>▶ {html_escape(ev['line'])}</b></span>\n"
                   + html_escape("\n".join(ev["after"][:5])))
            parts.append(f"<h3 style='color:{theme.color('danger_text')}'>First fatal event "
                         f"<span style='color:#888;font-weight:normal'>({html_escape(ev['source'])}, "
                         f"line {ev['line_no']})</span></h3><pre style='font-size:small'>{pre}</pre>")
        for lp in result.get("loops", []):
            total = f"{lp['total']:,} times" if lp.get("total") else f"{lp['share']:.0%} of the end"
            parts.append(f"<p><b style='color:{theme.color('warning_text')}'>The {html_escape(lp['source'])} ends in a loop</b> "
                         f"({total}): "
                         f"<code>{html_escape(lp['line'][:120])}</code><br>"
                         "The game was stuck repeating this; the cause is usually just before it starts.</p>")
        if result["notes"]:
            parts.append("<p>" + "<br>".join("• " + html_escape(n) for n in result["notes"]) + "</p>")
        for name, facts in self.checked_facts():
            parts.append(f"<h3>{name}</h3><p style='font-size:small'>"
                         + "<br>".join(html_escape(f) for f in facts) + "</p>")
        if result["logs"]:
            parts.append("<p style='color:#888'>Read: " + ", ".join(
                f"{html_escape(label)} ({size / 1e6:.1f} MB)" for label, _, size in result["logs"]) + "</p>")
        self.summary.setHtml("".join(parts))

        if getattr(self, "filled", False):
            return
        self.filled = True
        has_proton = any(label == "Proton log" for label, _, _ in result["logs"])
        self.relaunch.setDefault(not has_proton)
        for label, path, _ in result["logs"]:
            self.logs_menu.addAction(f"{label}: {path.name}", lambda p=path: open_path(p))
        self.logs_menu.addSeparator()
        self.logs_menu.addAction("Logs folder", lambda: open_path(LOG_DIR))
        for ev in result.get("events", []):
            item = QListWidgetItem(f"▶ first fatal: {ev['line']}")
            item.setForeground(QColor(theme.color('danger_text')))
            item.setToolTip(f"{ev['source']}, line {ev['line_no']}")
            item.setData(Qt.UserRole, ev["line"])
            self.errors.addItem(item)
        for e in result["errors"]:
            item = QListWidgetItem(f"{e['count']}× {e['clean']}")
            item.setToolTip(f"{e['source']}\n{e['line']}")
            item.setData(Qt.UserRole, e["clean"])
            self.errors.addItem(item)
        if self.errors.count():
            self.errors.setCurrentRow(0)

    def pick(self, item, _previous=None):
        if item:
            self.query.setText(diag.search_query(item.data(Qt.UserRole), self.engine))

    def search(self, template):
        text = self.query.text().strip()
        if text:
            open_private(template.format(quote(text)))

    def toggle_facts(self, key, on):
        self.ui.setdefault("diag_facts", {})[key] = on
        if on and key not in self.facts:
            work = {"env": lambda: diag.env_facts(self.exe, self.game_log),
                    "system": diag.system_facts,
                    "prefix": lambda: diag.prefix_facts(self.exe, self.prefix)}[key]
            bridge().run(work, lambda facts, k=key: self.got_facts(k, facts))
        elif self.result:
            self.show_result(self.result)

    def got_facts(self, key, facts):
        if not alive(self):
            return
        self.facts[key] = facts if not isinstance(facts, Exception) else [f"failed: {facts}"]
        if self.result:
            self.show_result(self.result)

    def checked_facts(self):
        names = {"env": "Launch environment", "system": "System", "prefix": "Prefix"}
        return [(names[k], self.facts[k]) for k, b in self.fact_boxes.items()
                if b.isChecked() and k in self.facts]

    def free_models(self):
        # Same sealed setup as Ask AI; --standalone: not the background service (it may be the user's own).
        standalone = [f for f in ocsetup.run_flags(self.opencode) if f == "--standalone"]
        out = subprocess.run([self.opencode, "models", *standalone], capture_output=True, text=True, timeout=60,
                             cwd=str(prepare_ai_dir()), env=ai_env()).stdout
        return [m for m in ANSI_RX.sub("", out).split() if "/" in m and ("free" in m or m.endswith("big-pickle"))]

    def fill_models(self, models):
        if not alive(self) or isinstance(models, Exception):
            return
        current = self.model.currentText()
        for m in models:
            if m != current:
                self.model.addItem(m)

    def report_text(self):
        r = self.result
        lines = [f"Game: {self.name}  ({self.engine})"]
        for f in r["findings"]:
            lines.append(f"[{f['certainty']}] {f['title']} -> {f['advice']}  ({f['line']})")
        lines += r["notes"]
        lines.append("Error lines:")
        lines += [f"  {e['count']}x [{e['source']}] {e['clean']}" for e in r["errors"][:15]]
        for ev in r.get("events", []):
            lines.append(f"First fatal event in {ev['source']} (line {ev['line_no']}), with the lines before it:")
            lines += ["  " + x for x in ev["before"][-20:]]
            lines.append("  >>> " + ev["line"])
            lines += ["  " + x for x in ev["after"][:8]]
        for lp in r.get("loops", []):
            lines.append(f"{lp['source']} ends in a loop: '{lp['line']}' repeated "
                         f"{lp['total'] or 'many'} times")
        for name, facts in self.checked_facts():
            lines.append(f"{name}:")
            lines += ["  " + f for f in facts]
        return "\n".join(lines)

    def next_free_model(self):
        """Another model from the list not tried in this ask (for "Free usage limit reached")."""
        for i in range(self.model.count()):
            m = self.model.itemText(i)
            if m not in self.tried_models:
                return m
        return None

    def ask_ai(self, retry=False):
        if self.proc:
            self.stop_ai()
            return
        if not self.result:
            return
        if not retry:
            self.tried_models = set()
            self.limit_notes = []
        if not self.opencode:
            path = AISetupDialog(self).run()
            if not path:
                return
            self.opencode = path
            bridge().run(self.free_models, self.fill_models)
        elif not retry and self.update_to and self.ui.get("opencode_skipped") != self.update_to:
            tag, self.update_to = self.update_to, None
            path = AISetupDialog(self, update=(ocsetup.own_version(), tag)).run()
            if path:
                self.opencode = path
            else:
                self.ui["opencode_skipped"] = tag          # asked again only for a newer version
        if not self.ui.get("ai_disclaimer_seen"):
            box_ = QMessageBox(QMessageBox.Warning, "Before you use Ask AI", "", QMessageBox.Ok, self)
            box_.setTextFormat(Qt.RichText)
            box_.setText(
                f"<p style='color:{theme.color('danger_text')}'><b>Ask AI can be wrong.</b> It searches the web and writes a "
                "suggestion that may be outdated or confidently mistaken, especially for games nobody "
                "has reported on.</p>"
                f"<p style='color:{theme.color('danger_text')}'>Use it only as a tool to get ideas: check its sources, try one "
                "change at a time, and back up saves before changing a prefix.</p>"
                "<p style='color:#888'>This message is shown only once.</p>")
            box_.exec()
            self.ui["ai_disclaimer_seen"] = True
        self.stopped = False
        model = self.model.currentText().strip() or AI_DEFAULT_MODEL
        self.tried_models.add(model)
        self.ui["ai_model"] = model
        folder = prepare_ai_dir()
        prompt = AI_PROMPT.format(context=self.context, report=self.report_text())
        self.views.setCurrentWidget(self.answer)
        self.ask.setText("■ Stop AI")
        set_role(self.ask, "danger")
        self.ask.setToolTip("Stop the AI search")
        self.model.setEnabled(False)
        self.started = time.time()
        self.searches = 0
        self.last_step = ""
        self.busy_row.show()
        self.ai_tick()
        self.tick.start(1000)
        self.views.setTabText(1, "AI answer ⏳")
        self.progress = [*self.limit_notes, f"*Asking {model}… (usually 20 s – 3 min)*", ""]
        self.answer.setMarkdown("\n".join(self.progress))
        try:
            self.proc = subprocess.Popen(
                [self.opencode, "run", *ocsetup.run_flags(self.opencode), "--title", f"diagnose {self.name}",
                 "-m", model, prompt],
                cwd=str(folder), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                text=True, errors="replace", start_new_session=True, env=ai_env())
        except OSError as error:
            self.ai_finished(error)
            return
        proc = self.proc

        def work():
            lines = []
            for raw in proc.stdout:
                line = ANSI_RX.sub("", raw.rstrip("\n"))
                lines.append(line)
                if line.lstrip().startswith(("◈", "✗", "!", "Error")):
                    bridge().post(lambda t=line.strip(): self.ai_step(t))
            proc.wait()
            return lines
        bridge().run(work, self.ai_finished)

    def ai_step(self, text):
        if alive(self):
            step = text.lstrip("◈✗! ")
            if "Web Search" in step:
                self.searches += 1
            self.last_step = step
            self.progress.append("- " + step)
            self.answer.setMarkdown("\n".join(self.progress))
            self.ai_tick()

    def ai_tick(self):
        if not alive(self):
            return
        secs = int(time.time() - getattr(self, "started", time.time()))
        last = re.sub(r"^.*?Web Search( via \w+)?\s*", "", self.last_step)[:70]
        self.busy_label.setText(f"Working… {secs // 60}:{secs % 60:02d} · {self.searches} searches"
                                + (f" · {last}" if last else " · thinking"))

    def stop_ai(self):
        if self.proc and self.proc.poll() is None:
            self.stopped = True
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except OSError:
                self.proc.terminate()

    def ai_finished(self, lines):
        self.proc = None
        if not alive(self):
            return
        self.tick.stop()
        self.busy_row.hide()
        self.views.setTabText(1, "AI answer")
        self.model.setEnabled(True)
        self.ask.setText("Ask AI")
        self.ask.setToolTip("Ask again (e.g. after ticking more facts or picking another model)")
        set_role(self.ask, "primary")
        if getattr(self, "stopped", False):
            self.answer.setMarkdown("**Stopped.**\n\n" + "\n".join(self.progress[len(self.limit_notes) + 2:]))
            return
        if isinstance(lines, Exception):
            self.answer.setMarkdown(f"**opencode failed:** {lines}")
            return
        # The answer is what follows the last "> agent · model" header, minus tool lines.
        start = max((i for i, l in enumerate(lines) if l.startswith("> ")), default=-1) + 1
        body = [l for l in lines[start:] if not l.lstrip().startswith(("◈", "✗", "!", "Error:"))]
        answer = "\n".join(body).strip()
        errors = [l for l in lines if "Error:" in l]
        limited = any("usage limit" in e for e in errors)
        if not answer and limited:
            nxt = self.next_free_model()
            if nxt:                          # this free model is used up for now: try the next one
                self.limit_notes.append(f"*{self.model.currentText()}: free usage limit reached, "
                                        f"trying {nxt}…*")
                self.model.setCurrentText(nxt)
                self.ask_ai(retry=True)
                return
        if not answer:
            answer = "**No answer.** " + (" ".join(errors) or "opencode printed nothing.")
            if limited:
                answer += ("\n\nEvery free model in the list refused the request (free usage limit). "
                           "Try again later, or type another model in the box next to Ask AI.")
        steps = [p for p in self.progress[len(self.limit_notes) + 2:]]
        text = answer + ("\n\n---\n*Searches:*\n" + "\n".join(steps) if steps else "")
        if self.limit_notes:
            text = "\n\n".join(self.limit_notes + [f"*Answer from {self.model.currentText()}:*", text])
        self.answer.setMarkdown(text)
        try:
            self.game_log.with_suffix(".ai.md").write_text(
                f"# {self.name} — {datetime.now():%Y-%m-%d %H:%M} — {self.model.currentText()}\n\n{text}\n")
        except OSError:
            pass

    def copy_report(self):
        if self.result:
            QApplication.clipboard().setText(self.report_text())

    def done(self, result):
        self.is_open = False
        self.tick.stop()
        self.stop_ai()
        super().done(result)


# ----------------------------------------------------------
# Save game finder
# ----------------------------------------------------------

class SaveFinder(QDialog):
    """Search save-sharing sites for the game's saves; open a hit in the browser; open the save folder."""

    def __init__(self, parent, entry, folders, engine="Google"):
        super().__init__(parent)
        self.setWindowTitle(f"Find save game — {entry['name']}")
        self.resize(680, 440)
        self.entry = entry
        self.is_open = True
        self.generation = 0
        box = QVBoxLayout(self)

        row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Automatic: RJ code, Japanese title, name — or type your own search")
        self.query.setClearButtonEnabled(True)
        self.query.returnPressed.connect(self.search)
        go = set_role(QPushButton("Search"), "primary")
        go.clicked.connect(self.search)
        row.addWidget(self.query, 1)
        row.addWidget(go)
        box.addLayout(row)

        self.status = set_role(QLabel(), "muted")
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self.open_item)
        box.addWidget(self.list, 1)

        note = set_role(QLabel("Back up your own save folder before copying a downloaded save into it. "
                               "Downloads come from third-party sites: scan archives, never run .exe files "
                               "from them." + ("" if covers.NSFW else "\nAdult sites are off, so "
                               "doujin-savedata.blog.jp (DLsite / FANZA games) is not searched "
                               "(Settings → Library).")), "hint")
        note.setWordWrap(True)
        box.addWidget(note)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        open_button = buttons.addButton("Open", QDialogButtonBox.ActionRole)
        open_button.setToolTip("Open the selected page in the browser (double-click works too)")
        open_button.clicked.connect(lambda: self.open_item(self.list.currentItem()))
        self.engine = QComboBox()
        self.engine.addItems(saves.ENGINE_NAMES)
        self.engine.setCurrentIndex(max(self.engine.findText(engine), 0))
        self.engine.setToolTip("Search engine for Search in browser (default: Settings → Library)")
        web = buttons.addButton("Search in browser ▾", QDialogButtonBox.ActionRole)
        self.web_menu = QMenu(web)
        self.web_menu.aboutToShow.connect(self.fill_web_menu)      # built from the current search text
        web.setMenu(self.web_menu)
        folder = buttons.addButton("Save folder ▾", QDialogButtonBox.ActionRole)
        folder_menu = QMenu(folder)
        for f in folders:
            folder_menu.addAction(short_path(f), lambda f=f: open_path(f))
        game_dir = Path(entry["path"]).parent
        if game_dir not in folders:
            folder_menu.addAction(f"Game folder: {short_path(game_dir)}", lambda: open_path(game_dir))
        folder.setMenu(folder_menu)
        buttons.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(QLabel("Search with"))
        row.addWidget(self.engine)
        row.addWidget(buttons, 1)
        box.addLayout(row)
        self.search()

    def fill_web_menu(self):
        menu = self.web_menu
        menu.clear()
        typed = self.query.text().strip()
        auto = saves.queries(self.entry)
        main = typed or (auto[0][1] if auto else self.entry["name"])
        latin = typed or next((t for k, t in auto if k == "name"), None)
        japanese = None if typed else next((t for k, t in auto if k == "japanese"), None)
        engine = self.engine.currentText()
        menu.addSection(engine)
        for label, url in saves.browser_searches(main, latin, japanese, engine):
            if not label:
                menu.addSection("Save sites")
            else:
                menu.addAction(label, lambda u=url: open_private(u))

    def search(self):
        self.generation += 1
        gen = self.generation
        typed = self.query.text().strip() or None
        self.list.clear()
        self.status.setText("Searching…")

        def progress(text):
            bridge().post(lambda: alive(self) and gen == self.generation and self.status.setText(text))

        def work():
            try:
                return saves.search(self.entry, typed, progress)
            except Exception as error:
                return error

        bridge().run(work, lambda result: self.show_results(gen, result))

    def show_results(self, gen, result):
        if not alive(self) or gen != self.generation:
            return
        if isinstance(result, Exception):
            self.status.setText(f"Search failed: {result}")
            return
        for h in result["hits"]:
            item = QListWidgetItem(f"{h['site']} · {h['date'] or '?'}   —   {h['title']}")
            item.setData(Qt.UserRole, h["url"])
            item.setToolTip(h["url"])
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        searched = ", ".join(result["queries"][:4]) or "(nothing to search for)"
        text = (f"{self.list.count()} found for: {searched}. Double-click to open." if self.list.count()
                else f"Nothing found for: {searched}. Try another name above, or Search in browser ▾.")
        if result["errors"]:
            text += "\nNot reachable: " + "; ".join(e.split(":")[0] for e in result["errors"])
        self.status.setText(text)

    def open_item(self, item):
        if item is not None and item.data(Qt.UserRole):
            open_private(item.data(Qt.UserRole))

    def done(self, result):
        self.is_open = False
        self.generation += 1
        super().done(result)


# ----------------------------------------------------------
# Folders & tools, first-run setup
# ----------------------------------------------------------

class PathRow(QWidget):
    """A path field with Browse…; kind = "dir" or "file"."""

    def __init__(self, value="", kind="dir", placeholder="", caption="Choose", filter_=""):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(value)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setClearButtonEnabled(True)
        browse = set_role(QPushButton("Browse…"), "secondary")
        browse.clicked.connect(self.browse)
        row.addWidget(self.edit, 1)
        row.addWidget(browse)
        self.kind, self.caption, self.filter = kind, caption, filter_

    def browse(self):
        start = self.edit.text().strip() or str(HOME)
        if self.kind == "dir":
            path = QFileDialog.getExistingDirectory(self, self.caption, start)
        else:
            path, _ = QFileDialog.getOpenFileName(self, self.caption, start, self.filter)
        if path:
            self.edit.setText(path)

    def text(self):
        return self.edit.text().strip()


class ToolDialog(QDialog):
    """Add or edit one tool button (MTool, Textractor, LunaTranslator, Translator++…)."""

    def __init__(self, parent, tool=None):
        super().__init__(parent)
        tool = tool or {}
        self.setWindowTitle("Edit tool button" if tool else "Add tool button")
        self.resize(560, 0)
        box = QVBoxLayout(self)
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        self.path = PathRow(tool.get("path", ""), kind="file", placeholder="Program or .exe",
                            caption="Tool program", filter_="Programs (*.exe *.sh *.py *.AppImage);;All files (*)")
        self.path.edit.textChanged.connect(self.update_state)
        self.name = QLineEdit(tool.get("name", ""))
        self.name.setPlaceholderText("Button name (empty = the program's name)")
        self.args = QLineEdit(tool.get("args", ""))
        self.args.setPlaceholderText("optional · {game} = game .exe, {dir} = its folder")
        self.where = QComboBox()
        self.where.addItem("The selected game's prefix (to hook the game)", "game")
        self.where.addItem("The shared prefix (a standalone tool)", "shared")
        self.where.setCurrentIndex(max(0, self.where.findData(tool.get("prefix", "game"))))
        for r, (label, w) in enumerate((("Program", self.path), ("Button name", self.name),
                                        ("Arguments", self.args), ("Run .exe in", self.where))):
            grid.addWidget(QLabel(label), r, 0)
            grid.addWidget(w, r, 1)
        box.addLayout(grid)
        hint = set_role(QLabel("A Windows .exe runs with the selected game's Proton, in the prefix chosen above. "
                               "Linux programs (.sh, .py, AppImage) run directly; the prefix choice doesn't "
                               "apply to them."), "hint")
        hint.setWordWrap(True)
        box.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = buttons.button(QDialogButtonBox.Ok)
        set_role(self.ok, "primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.update_state()

    def update_state(self, *_):
        path = self.path.text()
        self.ok.setEnabled(bool(path))
        self.where.setEnabled(not path or path.lower().endswith(".exe"))
        self.name.setPlaceholderText(Path(path).stem if path else "Button name (empty = the program's name)")

    def values(self):
        return core.clean_tool({"name": self.name.text(), "path": self.path.text(),
                                "args": self.args.text(), "prefix": self.where.currentData()})


class GamesDirsBox(QWidget):
    """The list of games folders with Add / Remove."""

    def __init__(self, dirs):
        super().__init__()
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setMaximumHeight(110)
        for d in dirs:
            self.list.addItem(d)
        side = QVBoxLayout()
        add = set_role(QPushButton("Add…"), "secondary")
        add.clicked.connect(self.add)
        remove = set_role(QPushButton("Remove"), "secondary")
        remove.clicked.connect(lambda: self.list.takeItem(self.list.currentRow()))
        side.addWidget(add)
        side.addWidget(remove)
        side.addStretch(1)
        box.addWidget(self.list, 1)
        box.addLayout(side)

    def add(self):
        path = QFileDialog.getExistingDirectory(self, "Folder with games", str(HOME))
        if path and path not in self.values():
            self.list.addItem(path)

    def values(self):
        return [self.list.item(i).text() for i in range(self.list.count())]


class FoldersDialog(QDialog):
    """Settings → Folders & tools: everything the launcher would otherwise have to guess."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Folders & tools")
        self.resize(640, 0)
        d = P.data
        grid = QGridLayout(self)
        grid.setColumnStretch(1, 1)
        self.games = GamesDirsBox(d["games_dirs"])
        self.shared = PathRow(d["shared_prefix"], caption="Shared prefix folder (the one that holds pfx/)")
        self.prefixes = PathRow(d["prefix_dir"], caption="Folder for per-game prefixes")
        self.unity = PathRow(d["unity_tools_dir"], caption="Unity Translator packages folder")
        self.openvr = PathRow(d["openvr_runtime"], placeholder="optional · an OpenVR runtime folder "
                              "(xrizer, OpenComposite)", caption="OpenVR runtime folder")
        self.openxr = PathRow(d["openxr_runtime_json"], "file", "optional · an OpenXR runtime .json "
                              "(e.g. a WiVRn build)", "OpenXR runtime", "OpenXR runtime (*.json)")
        rows = [("Games folders", self.games, "Scanned for games; the first folder below them is the "
                 "library group (e.g. dated folders)."),
                ("Shared prefix", self.shared, "The Wine prefix games share when set to Shared."),
                ("Prefixes folder", self.prefixes, "Per-game prefixes and your named prefixes."),
                ("Unity packages", self.unity, "BepInEx / XUnity for Tools → Unity Translator "
                 "(downloaded here when missing)."),
                ("OpenVR runtime", self.openvr, "Adds the VR mode \"OpenVR game via …\" (VR_OVERRIDE)."),
                ("OpenXR runtime", self.openxr, "Adds the VR modes \"OpenXR game via …\" (XR_RUNTIME_JSON).")]
        r = 0
        for label, widget, hint in rows:
            lab = QLabel(label)
            lab.setAlignment(Qt.AlignRight | Qt.AlignTop)
            grid.addWidget(lab, r, 0)
            grid.addWidget(widget, r, 1)
            h = set_role(QLabel(hint), "hint")
            h.setWordWrap(True)
            grid.addWidget(h, r + 1, 1)
            r += 2
        note = set_role(QLabel("Changing a prefix folder does not move existing prefixes: games keep the "
                               "prefix they were set to."), "muted")
        note.setWordWrap(True)
        grid.addWidget(note, r, 0, 1, 2)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        grid.addWidget(buttons, r + 1, 0, 1, 2)

    def values(self):
        return {"games_dirs": self.games.values(),
                "shared_prefix": self.shared.text() or DEFAULTS_SETTINGS["shared_prefix"],
                "prefix_dir": self.prefixes.text() or DEFAULTS_SETTINGS["prefix_dir"],
                "unity_tools_dir": self.unity.text() or DEFAULTS_SETTINGS["unity_tools_dir"],
                "openvr_runtime": self.openvr.text(), "openxr_runtime_json": self.openxr.text()}


class SetupWizard(QDialog):
    """First start: games folders, Proton, prefixes, adult sites + private window, Ask AI. One page each."""

    GE_URL = "https://github.com/GloriousEggroll/proton-ge-custom/releases"

    def __init__(self, parent, protons):
        super().__init__(parent)
        self.setWindowTitle("Welcome — setup")
        self.resize(600, 420)
        box = QVBoxLayout(self)
        self.pages = QStackedWidget()
        box.addWidget(self.pages, 1)

        def page(title, text):
            w = QWidget()
            v = QVBoxLayout(w)
            v.addWidget(set_role(QLabel(title), "title"))
            if text:
                lab = QLabel(text)
                lab.setWordWrap(True)
                v.addWidget(lab)
            self.pages.addWidget(w)
            return v

        # 1. look: a preset theme, previewed live on the launcher behind this window
        self.launcher = parent
        self.original_theme = dict(getattr(parent, "theme_cfg", {}) or {})
        v = page("Pick a look", "Choose how the launcher looks. You can change every colour later: "
                 "Settings → Theme.")
        self.look_group = QButtonGroup(self)
        self.looks = {}
        if P.data.get("setup_done"):      # "Run setup again": keeping the current look is the safe default
            keep = QRadioButton("Keep my current look")
            keep.setChecked(True)
            self.look_group.addButton(keep)
            self.looks[keep] = None
            v.addWidget(keep)
        for p in theme.THEME_PRESETS:
            colors = p["colors"]
            pix = QPixmap(64, 26)
            pix.fill(QColor(colors.get("window", "#8a8f94")))
            painter = QPainter(pix)
            painter.fillRect(4, 4, 38, 18, QColor(colors.get("panel", "#c8cbce")))
            painter.fillRect(46, 4, 14, 18, QColor(colors.get("accent", "#1b6dac")))
            painter.end()
            radio = QRadioButton(f"{p['name']}  —  {p['note']}")
            radio.setIcon(QIcon(pix))
            radio.setIconSize(pix.size())
            self.look_group.addButton(radio)
            self.looks[radio] = p["id"]
            radio.toggled.connect(lambda on, pid=p["id"]: on and self.preview_look(pid))
            v.addWidget(radio)
            if not P.data.get("setup_done") and p["id"] == "cherry":
                radio.setChecked(True)
        v.addStretch(1)

        # 2. games folders
        v = page("Where are your games?", "Pick the folders that hold your Windows games. The library can "
                 "scan them now; you can always add single games later (Browse…, or drop an .exe).")
        suggested = [str(p) for p in (HOME / "Games",) if p.is_dir()]
        self.games = GamesDirsBox(P.data["games_dirs"] or suggested)
        v.addWidget(self.games)
        self.scan = QCheckBox("Scan these folders for games when I finish")
        self.scan.setChecked(True)
        v.addWidget(self.scan)
        v.addStretch(1)

        # 3. Proton
        v = page("Proton", None)
        self.proton_label = QLabel()
        self.proton_label.setWordWrap(True)
        v.addWidget(self.proton_label)
        self.proton_button = set_role(QPushButton("Download Proton…"), "download")
        self.proton_button.clicked.connect(self.download_proton)
        v.addWidget(self.proton_button, 0, Qt.AlignLeft)
        self.show_protons(protons)
        v.addStretch(1)

        # 4. prefixes
        v = page("Wine prefixes", "A prefix is the Windows folder (C: drive, registry, saves) a game runs in.")
        self.shared_mode = QRadioButton("One shared prefix for all new games (fast, saves in one place)")
        self.auto_mode = QRadioButton("A separate prefix for each new game (safer: games can't break each other)")
        self.shared_mode.setChecked(True)
        v.addWidget(self.shared_mode)
        v.addWidget(self.auto_mode)
        v.addSpacing(8)
        v.addWidget(QLabel("Prefixes are kept in:"))
        self.prefix_dir = PathRow(P.data["prefix_dir"], caption="Folder for prefixes")
        v.addWidget(self.prefix_dir)
        v.addStretch(1)

        # 5. adult sites + browser
        v = page("Covers, names and web searches", "The library finds covers, names and tags for your games "
                 "on the web, using safe-for-work sites. Adult sites know many Japanese doujin and 18+ games, "
                 "but show adult covers and tags.")
        self.nsfw = QCheckBox("Also use adult (18+) sites")
        v.addWidget(self.nsfw)
        self.private = QCheckBox("Open web pages in a private (incognito) window")
        self.private.setChecked(True)
        v.addWidget(self.private)
        v.addStretch(1)

        # 6. Ask AI (optional)
        v = page("Ask AI (optional)", "When a game won't start, the Diagnose window can ask an AI helper to "
                 "look up the error on the web and explain what to try. It uses opencode, a free, open-source "
                 "program: no account, installed only for this launcher.")
        self.opencode = ocsetup.find()
        self.ai = QCheckBox("Set up Ask AI when I finish (downloads about 120 MB)")
        if self.opencode:
            self.ai.setChecked(False)
            self.ai.hide()
            ok = set_role(QLabel(f"✓ Ask AI is ready: opencode found at {short_path(self.opencode)}."),
                          "status", kind="ok")
            ok.setWordWrap(True)
            v.addWidget(ok)
        else:
            v.addWidget(self.ai)
            v.addWidget(set_role(QLabel("You can also turn it on later: Diagnose → Ask AI."), "muted"))
        v.addStretch(1)
        v.addWidget(set_role(QLabel("All of this can be changed later on the Settings tab."), "muted"))

        row = QHBoxLayout()
        self.step = set_role(QLabel(), "muted")
        self.back = set_role(QPushButton("Back"), "secondary")
        self.next = set_role(QPushButton("Next"), "primary")
        self.back.clicked.connect(lambda: self.go(-1))
        self.next.clicked.connect(lambda: self.go(1))
        row.addWidget(self.step, 1)
        row.addWidget(self.back)
        row.addWidget(self.next)
        box.addLayout(row)
        self.go(0)
        checked = self.look_group.checkedButton()
        if checked is not None and self.looks.get(checked):
            self.preview_look(self.looks[checked])

    def show_protons(self, protons):
        if protons:
            names = ", ".join(list(protons)[:8]) + ("…" if len(protons) > 8 else "")
            self.proton_label.setText(
                f"Found {len(protons)} Proton version{'s' * (len(protons) > 1)}: {names}.\n\n"
                "New games use the newest GE-Proton (or the newest Proton) by default; each game can "
                "pick another one on the Game tab.")
            self.proton_button.setText("Download another Proton…")
            set_role(self.proton_button, "secondary")
        else:
            # STEAM_DIR is the Steam that is installed (native or Flatpak), so the folder is the one we read
            set_role(self.proton_button, "download")
            self.proton_button.setText("Download Proton…")
            self.proton_label.setText(
                "No Proton found. Games can still run with System Wine if it is installed, but most games "
                "work better with GE-Proton or UMU-Proton: download one here (about 500 MB), or unpack a "
                f"build yourself into {short_path(STEAM_DIR / 'compatibilitytools.d')}/ and restart the "
                "launcher.")

    def download_proton(self):
        dialog = ProtonSetupDialog(self)
        done = dialog.exec() == QDialog.Accepted
        name = dialog.installed
        dialog.deleteLater()
        if done and name:
            found = find_protons()
            if hasattr(self.launcher, "refresh_protons"):
                self.launcher.refresh_protons()
            self.show_protons(found)
            self.proton_label.setText(f"✓ Installed {name}.\n\n" + self.proton_label.text())

    def preview_look(self, preset_id):
        """Show the chosen preset on the launcher behind the wizard (undone if the wizard is closed)."""
        if hasattr(self.launcher, "apply_theme"):
            self.launcher.apply_theme({**self.original_theme, **theme.preset_theme(preset_id)})

    def look_id(self):
        """The chosen preset id, or None to keep the current look."""
        return self.looks.get(self.look_group.checkedButton())

    def go(self, delta):
        i = self.pages.currentIndex() + delta
        if i >= self.pages.count():
            self.accept()
            return
        self.pages.setCurrentIndex(max(i, 0))
        last = self.pages.currentIndex() == self.pages.count() - 1
        self.next.setText("Finish" if last else "Next")
        self.back.setEnabled(self.pages.currentIndex() > 0)
        self.step.setText(f"Step {self.pages.currentIndex() + 1} of {self.pages.count()}")

    def reject(self):
        # Closing the wizard keeps the safe defaults (no adult sites, private window) and asks again next time;
        # a previewed look goes back too
        if hasattr(self.launcher, "apply_theme") and self.original_theme:
            self.launcher.apply_theme(self.original_theme)
        super().reject()

    def values(self):
        prefix_dir = self.prefix_dir.text() or DEFAULTS_SETTINGS["prefix_dir"]
        return {"games_dirs": self.games.values(), "prefix_dir": prefix_dir,
                "shared_prefix": str(Path(prefix_dir) / "shared"),
                "new_game_prefix": "auto" if self.auto_mode.isChecked() else "shared",
                "nsfw": self.nsfw.isChecked(), "private": self.private.isChecked(),
                "scan": self.scan.isChecked(), "ai": self.ai.isChecked(), "look": self.look_id()}
