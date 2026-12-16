"""Dialogs and small widgets of the launcher."""
from chira_i18n import QT_TR_NOOP, tr  # noqa: E402
from chira_common import *  # noqa: F401,F403
from PySide6.QtCore import QRect, QStandardPaths
from PySide6.QtWidgets import QAbstractButton, QSizePolicy
from PySide6.QtGui import QKeySequence, QShortcut
import html
from PySide6.QtGui import QFontMetrics
from chira_icons import icon, menu_icon, set_icon
import chira_localai as localai
import chira_i18n as i18n
import threading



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


class SearchDialog(QDialog):
    """A dialog with search fields: Enter there searches, and presses none of the dialog's buttons."""

    def keyPressEvent(self, event):
        focus = self.focusWidget()
        typing = isinstance(focus, QLineEdit) or isinstance(focus, QComboBox) and focus.isEditable()
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and typing:
            return
        super().keyPressEvent(event)


class CoverPicker(SearchDialog):

    def __init__(self, parent, entry):
        super().__init__(parent)
        self.setWindowTitle(tr("Cover & name — {name}").format(name=entry['name']))
        self.resize(640, 440)
        self.entry = entry
        self.generation = 0
        self.result_bytes = None
        self.result_title = None
        self.result_page = None          # the page the chosen cover came from (covers.page_of)
        self.about_choice = None         # right-click → Use this page for the description
        self.is_open = True
        self.picked = False          # True once the user chose a cover (click, keys, paste, file, drop)
        try:
            self.has_cover = bool(parent.library.cover(entry["path"]))
        except AttributeError:
            self.has_cover = False
        self.setAcceptDrops(True)

        box = QVBoxLayout(self)
        row = QHBoxLayout()
        self.query = QLineEdit((lib.cover_queries(entry) or [entry.get("name", "")])[0])
        self.query.returnPressed.connect(self.search)
        go = set_icon(QPushButton(tr("Search")), "search")
        go.clicked.connect(self.search)
        names = set_icon(QPushButton(tr("Names")), "list")
        names.setToolTip(tr("Search with another name of this game: the title in its files, the exe name, "
                            "a folder name…"))
        self.names_menu = QMenu(names)
        self.names_menu.aboutToShow.connect(self.fill_names_menu)
        names.setMenu(self.names_menu)
        row.addWidget(self.query, 1)
        row.addWidget(names)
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
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self.result_menu)
        box.addWidget(self.grid, 1)

        self.generic = (entry["name"].lower() in lib.GENERIC_NAMES or len(entry["name"]) < 4)
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel(tr("Name:")))
        self.name_edit = QLineEdit(entry["name"])
        self.name_edit.setToolTip(tr("The game's name in the library. Change it here, or leave it."))
        name_row.addWidget(self.name_edit, 1)
        self.title_button = QPushButton(tr("Use result's title"))
        self.title_button.setToolTip(tr("Copy the selected result's title into the name"))
        self.title_button.setEnabled(False)
        self.title_button.clicked.connect(self.use_result_title)
        name_row.addWidget(self.title_button)
        english = covers.LANGUAGE == "en"
        self.english_button = set_icon(QPushButton(tr("To English") if english else tr("Translate")), "languages")
        self.english_button.setToolTip(tr("Machine-translate the name (Japanese → {value})"
                                       ).format(value=i18n.LANGUAGES[covers.LANGUAGE][1]))
        self.english_button.setVisible(covers.LANGUAGE != "ja")
        self.english_button.clicked.connect(self.translate_name)
        name_row.addWidget(self.english_button)
        box.addLayout(name_row)
        self.grid.currentItemChanged.connect(self.on_pick)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        web = buttons.addButton(tr("Search web ↗"), QDialogButtonBox.ActionRole)
        web.setToolTip(tr("Opens an image search (filters off) in a private browser window. Copy an "
                          "image there, then press Paste image, or drag it onto this window."))
        web_menu = QMenu(web)
        for name, template in covers.WEB_SEARCHES:
            web_menu.addAction(name, lambda t=template: open_private(
                covers.web_search_url(t, self.query.text().strip())))
        web.setMenu(web_menu)
        paste = buttons.addButton(tr("Paste image"), QDialogButtonBox.ActionRole)
        paste.setToolTip(tr("Use an image or image link from the clipboard"))
        paste.clicked.connect(self.paste_image)
        file_button = buttons.addButton(tr("Image file…"), QDialogButtonBox.ActionRole)
        file_button.clicked.connect(self.pick_file)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

        self.search(first=True)

    def fill_names_menu(self):
        menu = self.names_menu
        menu.clear()
        current = self.query.text().strip().lower()
        last = None
        for where, name in lib.name_sources(self.entry):
            group = where.split(",")[0]
            if group != last:
                menu.addSection(group)
                last = group
            label = name.replace("&", "&&") + (tr("   (as it is)") if where.endswith("as it is") else "")
            act = menu.addAction(label, lambda n=name: self.search_name(n))
            act.setCheckable(True)
            act.setChecked(name.lower() == current)
        if menu.isEmpty():
            menu.addAction(tr("No other names found")).setEnabled(False)

    def search_name(self, name):
        self.query.setText(name)
        self.search()

    def search(self, first=False):
        self.generation += 1
        generation = self.generation
        self.grid.clear()
        self.status.setText(tr("Searching…"))
        queries = [self.query.text().strip()] if not first else lib.cover_queries(self.entry)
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
            self.status.setText(tr("{text}   ({count} found so far)").format(text=text, count=self.grid.count()))

    def use_bytes(self, data, title=None):
        if cover_icon(data) is None:
            QMessageBox.warning(self, tr("Not an image"), tr("That is not an image Qt can read."))
            return
        self.result_bytes, self.result_title = data, title
        super().accept()

    def use_url(self, url):
        self.status.setText(tr("Downloading…"))
        def finished(data):
            if not alive(self):
                return
            if isinstance(data, Exception):
                self.status.setText(tr("Download failed: {data}").format(data=data))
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
            self.status.setText(tr("Clipboard has no image or image link. "
                                   "In the browser: right-click the image → Copy Image."))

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
            self.status.setText(tr("{data} results. Double-click one, or change the search text."
                                ).format(data=data)
                                if data else tr("Nothing found. Try another name, or Search web ↗."))
            return
        icon = cover_icon(data, self.grid.iconSize())
        if icon is None:
            return
        item = QListWidgetItem(icon, f"{candidate['source']}: {candidate['title']}")
        item.setToolTip(f"{candidate['title']}\n{candidate['source']} {candidate.get('id', '')}")
        item.setData(Qt.UserRole, (data, candidate["title"], candidate))
        self.grid.addItem(item)
        if self.grid.count() == 1:
            self.grid.setCurrentRow(0)

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Cover image"), str(HOME / "Downloads"),
                                              (tr("Images") + " (*.png *.jpg *.jpeg *.webp *.bmp)"))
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
            self.status.setText(tr("The name has no Japanese text to translate."))
            return
        self.status.setText(tr("Translating…"))
        self.english_button.setEnabled(False)

        def finished(result):
            if not alive(self):
                return
            self.english_button.setEnabled(True)
            if isinstance(result, Exception):
                self.status.setText(tr("Translation failed: {result}").format(result=result))
            elif not result:
                self.status.setText(tr("Nothing to translate: the name is already in that language"))
            else:
                self.name_edit.setText(lib.title_name(result))
                self.status.setText(tr("Machine translation, check it before saving."))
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
        self.result_bytes, self.result_title, candidate = item.data(Qt.UserRole)
        self.result_page = covers.page_of(candidate)
        super().accept()

    def result_menu(self, position):
        item = self.grid.itemAt(position)
        if item is None:
            return
        candidate = item.data(Qt.UserRole)[2]
        link = covers.page_link(candidate)
        menu = QMenu(self)
        opened = menu.addAction(menu_icon("globe"), tr("Open its page ↗"), lambda: open_private(link))
        opened.setEnabled(bool(link))
        if not link:
            opened.setText(tr("Open its page ↗ (an image search result has no page)"))
        if candidate.get("source") in covers.ABOUT_READERS and covers.page_of(candidate):
            menu.addAction(menu_icon("scroll-text"), tr("Use this page for the description"),
                           lambda: self.choose_about(candidate))
        menu.exec(self.grid.viewport().mapToGlobal(position))

    def choose_about(self, candidate):
        self.about_choice = covers.page_of(candidate)
        self.status.setText(tr("The description and screenshots will come from {source}: {title} (after OK)."
                            ).format(source=candidate['source'], title=candidate['title']))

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
        self.setWindowTitle(tr("Tags") if len(entries) == 1 else tr("Tags — {count} games").format(count=len(entries)))
        self.resize(380, 480)
        box = QVBoxLayout(self)
        self.list = QListWidget()
        box.addWidget(self.list, 1)
        self.new = QLineEdit()
        self.new.setPlaceholderText(tr("New tags, comma separated (e.g. favorite, finished)"))
        box.addWidget(self.new)
        self.info = WrapLabel(grey=True)
        box.addWidget(self.info)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        tick = buttons.addButton(tr("Tick all site tags"), QDialogButtonBox.ActionRole)
        tick.clicked.connect(self.tick_site_tags)
        self.refetch = buttons.addButton(tr("Fetch from sites"), QDialogButtonBox.ActionRole)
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
        self.header(tr("Your tags"))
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
            self.header(tr("From sites — tick to add"))
            for tag, sources in sorted(suggestions.values(), key=lambda v: (-len(v[1]), v[0].lower())):
                item = QListWidgetItem(f"{tag}    ({', '.join(sources)})")
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Unchecked)
                item.setData(Qt.UserRole, tag)
                self.list.addItem(item)
        fetched = [e for e in self.entries if "site_tags" in e]
        if not fetched:
            self.info.setText(tr("Site tags not fetched yet."))
        elif not suggestions:
            self.info.setText(tr("No site tags found for this game (it must match by id or exact title)."))
        else:
            self.info.setText(tr("Site tags come from pages where this exact game was found."))

    def fetch(self):
        if len(self.entries) != 1:
            self.info.setText(tr("Fetching works on one game at a time (the library fetches the rest "
                                 "in the background)."))
            return
        entry = self.entries[0]
        path, queries = entry["path"], lib.cover_queries(entry)
        self.refetch.setEnabled(False)
        self.info.setText(tr("Fetching tags from ") + ("DLsite, F95zone, Ryuugames, Otomi, " if covers.NSFW else "")
                          + tr("Steam, GOG, Epic, itch.io, VNDB…"))

        def store(tags):
            # The tags are kept even if the dialog was closed meanwhile.
            if isinstance(tags, Exception):
                tags = {}
            if not tags and entry.get("site_tags"):           # offline, or the sites failed
                if alive(self):
                    self.info.setText(tr("No tags came back from the sites; the old ones are kept."))
                    self.refetch.setEnabled(True)
                return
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
        self.setWindowTitle(tr("Add games — {short_path}").format(short_path=short_path(root)))
        self.resize(640, 420)
        box = QVBoxLayout(self)
        info = QLabel(tr("Found {count} game folders. The likely exe is ticked; other exes in the same folder "
                         "are listed under it.").format(count=len(results)))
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
                    text += tr("   (in library)")
                elif folder_known and index == 0:
                    text += tr("   (this game is in the library with another exe)")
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
        buttons.button(QDialogButtonBox.Ok).setText(tr("Add ticked"))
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
        self.setWindowTitle(tr("New-game defaults"))
        self.current = current
        box = QVBoxLayout(self)
        box.addWidget(set_role(QLabel(tr("Defaults for new games")), "title"))
        info = QLabel(tr("Used the first time you open a game. Games you already set up keep their own "
                         "settings; change those on their Game tab."))
        info.setWordWrap(True)
        info.setFixedWidth(440)
        set_role(info, "hint")
        box.addWidget(info)

        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        self.runtime = QComboBox()
        ge = latest_ge(protons)
        self.runtime.addItem(tr("Latest GE-Proton (now {ge})").format(ge=ge) if ge else tr("Latest GE-Proton (none installed)"),
                             GE_LATEST)
        self.runtime.insertSeparator(1)
        for name in protons:
            self.runtime.addItem(name, name)
        self.runtime.addItem("System Wine", "wine")
        self.prefix = QComboBox()
        self.prefix.addItem(shared_label(), "shared")
        self.prefix.addItem(tr("Per-game (created automatically)"), "auto")
        self.options = QLineEdit()
        self.options.setPlaceholderText(tr("empty = none"))
        grid.addWidget(QLabel(tr("Runtime")), 0, 0)
        grid.addWidget(self.runtime, 0, 1)
        grid.addWidget(QLabel(tr("Prefix")), 1, 0)
        grid.addWidget(self.prefix, 1, 1)
        grid.addWidget(QLabel(tr("Launch options")), 2, 0)
        grid.addWidget(self.options, 2, 1)
        box.addLayout(grid)
        self.checks = {
            "jp_locale": QCheckBox(tr("Japanese locale (ja_JP.UTF-8)")),
            "proton_log": QCheckBox(tr("Proton log")),
            "gamescope": QCheckBox(tr("Gamescope (1920×1080)")),
            "nvapi_off": QCheckBox(tr("Disable NVAPI")),
        }
        for cb in self.checks.values():
            box.addWidget(cb)
        vr = QLabel(tr("VR is always off for a new game."))
        set_role(vr, "muted")
        box.addWidget(vr)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        set_role(buttons.button(QDialogButtonBox.Save), "primary")
        copy = set_role(buttons.addButton(tr("Copy from this game"), QDialogButtonBox.ActionRole), "secondary")
        copy.setEnabled(current is not None)
        copy.clicked.connect(lambda: self.load(self.current, keep_ge=True))
        reset = set_role(buttons.addButton(tr("Reset"), QDialogButtonBox.ResetRole), "secondary")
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


def kicker_label(text):
    """A small uppercase, muted heading (panel titles); size and weight come from the stylesheet (a role's
    stylesheet would drop font capitalisation set in code, so the text itself is upper-cased)."""
    return set_role(QLabel(text.replace("&&", "&").upper()), "kicker")


class ActionRow(QPushButton):
    """A flat, full-width clickable row: an optional icon (set_icon), title, a muted one-line description under
    it, and › on the right (▾ when it opens a menu). Drawn by hand, so the button styles never box it in."""
    ICON = 20

    def __init__(self, title, description="", role="secondary", compact=False):
        super().__init__(title)
        self.compact = compact          # one line (a grid tile): the description is only the hover help
        self.description = "" if compact else description
        self.kind = role
        self.setToolTip(description)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setFocusPolicy(Qt.TabFocus)

    def sizeHint(self):
        fm = self.fontMetrics()
        lines = 1 if self.compact else 2
        return QSize(fm.horizontalAdvance(self.text()) + 60 + self.icon_room(), fm.height() * lines + 16)

    def icon_room(self):
        return 0 if self.icon().isNull() else self.ICON + 12

    def minimumSizeHint(self):
        return QSize(100 if self.compact else 120, self.sizeHint().height())

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette()
        r = self.rect()
        hovered = self.underMouse() and self.isEnabled()
        if self.isDown():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.color("pressed_tint")))
            p.drawRoundedRect(QRectF(r), 8, 8)
        elif hovered:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.color("hover_tint")))
            p.drawRoundedRect(QRectF(r), 8, 8)
        if self.hasFocus():
            p.setPen(QColor(theme.color("accent")))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(r).adjusted(1, 1, -1, -1), 8, 8)
        text = QColor(pal.windowText().color())
        if self.kind == "danger":
            text = QColor(theme.color("danger_text"))
        if not self.isEnabled():
            text.setAlphaF(0.45)
        muted = QColor(text)
        muted.setAlphaF(text.alphaF() * 0.62)
        fm = self.fontMetrics()
        title_font = QFont(self.font())
        title_font.setWeight(QFont.Medium)
        arrow = "▾" if self.menu() is not None else "›"
        right = 28
        p.setFont(title_font)
        p.setPen(text)
        line = fm.height()
        top = (r.height() - (line * 2 if self.description else line)) // 2
        left = 10 + self.icon_room()
        if left > 10:
            mode = QIcon.Normal if self.isEnabled() else QIcon.Disabled
            self.icon().paint(p, QRect(12, (r.height() - self.ICON) // 2, self.ICON, self.ICON),
                              Qt.AlignCenter, mode)
        title = self.text().replace("&&", "&").replace(" ▾", "")
        p.drawText(QRect(left, top, r.width() - right - left, line), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(title_font).elidedText(title, Qt.ElideRight, r.width() - right - left))
        if self.description:
            small = QFont(self.font())
            small.setPointSizeF(max(7.5, self.font().pointSizeF() - 1))
            p.setFont(small)
            p.setPen(muted)
            p.drawText(QRect(left, top + line, r.width() - right - left, line), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(small).elidedText(self.description, Qt.ElideRight, r.width() - right - left))
        p.setFont(title_font)
        p.setPen(muted)
        p.drawText(QRect(r.width() - right, 0, right - 8, r.height()), Qt.AlignRight | Qt.AlignVCenter, arrow)


class Switch(QAbstractButton):
    """An on/off switch (a checkable button: toggled / setChecked like a QCheckBox). Accent track when on."""

    def __init__(self, on=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(40, 22)
        self.setFocusPolicy(Qt.TabFocus)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self.isChecked()
        text = QColor(self.palette().windowText().color())
        if on:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.color("accent")))
        else:
            border = QColor(text)
            border.setAlphaF(0.45)
            p.setPen(border)
            p.setBrush(Qt.NoBrush)
        if not self.isEnabled():
            p.setOpacity(0.45)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 6
        x = r.right() - d - 3 if on else r.left() + 3
        knob = QColor("#ffffff") if on else QColor(text)
        if not on:
            knob.setAlphaF(0.7)
        p.setPen(Qt.NoPen)
        p.setBrush(knob)
        p.drawEllipse(QRectF(x, r.top() + 3, d, d))
        if self.hasFocus():
            p.setPen(QColor(theme.color("accent")))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 11, 11)


class SettingRow(QFrame):
    """A settings row in the ActionRow look: icon · title over a muted description · the control on the right
    (a Switch, a dropdown, a text field). Clicking a switch row anywhere flips the switch."""

    def __init__(self, icon_name, title, description="", control=None, control_width=None):
        super().__init__()
        self.control = control
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 6, 10, 6)
        row.setSpacing(12)
        self.setMinimumHeight(self.fontMetrics().height() * 2 + 16)      # as tall as an ActionRow
        self.icon_name = icon_name
        self.pic = QLabel()
        self.pic.setFixedWidth(ActionRow.ICON)
        row.addWidget(self.pic)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        self.title = QLabel(title)
        f = self.title.font()
        f.setWeight(QFont.Medium)
        self.title.setFont(f)
        texts.addWidget(self.title)
        self.description = QLabel(description)
        self.description.setWordWrap(True)
        self.description.setVisible(bool(description))
        texts.addWidget(self.description)
        row.addLayout(texts, 1)
        self.restyle()
        if control is not None:
            if control_width and isinstance(control, QComboBox):
                control.setMinimumWidth(control_width)      # and wider when a translated choice needs it
                control.setSizeAdjustPolicy(QComboBox.AdjustToContents)
            elif control_width:
                control.setFixedWidth(control_width)
            row.addWidget(control, 0, Qt.AlignVCenter)
            if isinstance(control, Switch):
                self.setCursor(Qt.PointingHandCursor)

    def restyle(self):
        """Description in the text colour at 62 % and one point smaller, like ActionRow's; the icon in the
        text colour (drawn again when the theme changes)."""
        self.pic.setPixmap(icon(self.icon_name, self.title).pixmap(QSize(ActionRow.ICON, ActionRow.ICON)))
        text = self.palette().windowText().color()
        pt = max(7.5, self.font().pointSizeF() - 1)
        self.description.setStyleSheet(f"QLabel {{ color: rgba({text.red()},{text.green()},{text.blue()},0.62); "
                                       f"font-size: {pt}pt; background: transparent; }}")

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.FontChange, QEvent.StyleChange):
            self.restyle()
        super().changeEvent(event)

    def showEvent(self, event):
        self.restyle()                  # the theme may have changed while the row was hidden
        super().showEvent(event)

    def mouseReleaseEvent(self, event):
        if isinstance(self.control, Switch) and event.button() == Qt.LeftButton and self.control.isEnabled():
            self.control.toggle()
        super().mouseReleaseEvent(event)

    def setToolTip(self, text):
        super().setToolTip(text)
        if self.control is not None:
            self.control.setToolTip(text)


class SidePages(QWidget):
    """Pages with a list of their names (and icons) on the left, as wide as the longest name: a click shows
    that page alone. add(title, icon, widgets) puts the widgets in one panel headed by the title."""

    def __init__(self, scrolled):
        super().__init__()
        self.scrolled = scrolled
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.index = QListWidget()
        self.index.setObjectName("sectionIndex")
        self.index.setFrameShape(QFrame.NoFrame)
        self.index.setIconSize(QSize(18, 18))
        self.index.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.index.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        self.index.currentRowChanged.connect(self.stack.setCurrentIndex)
        row.addWidget(self.index)
        row.addWidget(self.stack, 1)
        self.icons = []

    def add(self, title, icon_name, widgets):
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 8, 8, 8)
        box = QFrame()
        set_role(box, "panel")
        inner = QVBoxLayout(box)
        inner.setContentsMargins(6, 10, 6, 8)
        inner.setSpacing(0)
        heading = kicker_label(title)
        heading.setContentsMargins(6, 0, 0, 4)
        inner.addWidget(heading)
        for w in widgets:
            inner.addWidget(w)
        lay.addWidget(box)
        lay.addStretch(1)
        self.stack.addWidget(self.scrolled(body))
        item = QListWidgetItem(menu_icon(icon_name), title.replace("&&", "&"))
        item.setSizeHint(QSize(0, self.index.fontMetrics().height() + 18))
        self.index.addItem(item)
        self.icons.append(icon_name)
        names = [self.index.item(i).text() for i in range(self.index.count())]
        # longest name + icon + item padding (stylesheet: 10 px a side) + list padding + air
        self.index.setFixedWidth(max(self.index.fontMetrics().horizontalAdvance(n) for n in names) + 68)
        if self.index.currentRow() < 0:
            self.index.setCurrentRow(0)
        return body

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.StyleChange):     # icons follow the theme's text colour
            for i, name in enumerate(self.icons):
                self.index.item(i).setIcon(menu_icon(name))
        super().changeEvent(event)


class SideBySide(QWidget):
    """Child widgets in one row when the width allows (each needs about `min_each` px), else stacked."""

    def __init__(self, widgets, min_each=320, spacing=16, columns=None):
        super().__init__()
        self.widgets, self.min_each, self.columns = list(widgets), min_each, 0
        self.max_columns = columns or len(self.widgets)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(spacing)
        self.grid.setVerticalSpacing(6)
        self.arrange()

    def arrange(self):
        width = self.width()
        n = len(self.widgets)
        columns = max(1, min(self.max_columns, width // self.min_each)) if width > 0 else 1
        if columns > 1 and n % columns:          # 3 of 4 in a row leaves one alone: use 2
            columns = max(c for c in range(1, columns + 1) if n % c == 0)
        if columns == self.columns:
            return
        self.columns = columns
        for w in self.widgets:
            self.grid.removeWidget(w)
        for i, w in enumerate(self.widgets):
            self.grid.addWidget(w, i // columns, i % columns, Qt.AlignTop)
        for c in range(n):
            self.grid.setColumnStretch(c, 1 if c < columns else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()


class StarRating(QWidget):
    """Five clickable stars; click the current value again to clear it."""
    changed = Signal(int)

    def __init__(self):
        super().__init__()
        self.value = 0
        self.hover = 0
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("Your rating (click the same star again to clear; ← → or 0–5 with the keyboard)"))
        self.setFocusPolicy(Qt.StrongFocus)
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

    def nav_state(self):            # chira_nav: ← → change the rating; at 0 / 5 they move on
        return self.value

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key_Left, Qt.Key_Right):
            value = max(0, min(5, self.value + (1 if key == Qt.Key_Right else -1)))
        elif Qt.Key_0 <= key <= Qt.Key_5:
            value = key - Qt.Key_0
        else:
            return super().keyPressEvent(event)
        if value != self.value:
            self.value = value
            self.update()
            self.changed.emit(value)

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
        self.setWindowTitle(tr("Edit play time"))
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
        grid.addWidget(QLabel(tr("Play time")), 0, 0)
        grid.addWidget(self.hours, 0, 1)
        grid.addWidget(self.minutes, 0, 2)
        grid.addWidget(QLabel(tr("Sessions")), 1, 0)
        grid.addWidget(self.sessions, 1, 1)
        box.addLayout(grid)
        hint = set_role(QLabel(tr("The play report's daily history is not changed.")), "hint")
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
        self.setWindowTitle(tr("Tag preferences"))
        self.resize(420, 520)
        self.state = {t.lower(): "liked" for t in liked}
        self.state.update({t.lower(): "disliked" for t in disliked})
        box = QVBoxLayout(self)
        info = set_role(QLabel(tr("Click a tag: ♥ liked → ✕ disliked → neutral. Games with a liked tag get a "
                                  "green tint in the library, games with a disliked tag a red one (and the "
                                  "Filter menu can hide them).")), "hint")
        info.setWordWrap(True)
        box.addWidget(info)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search tags…"))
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


class SitesDialog(QDialog):
    """Which sites Find cover, the automatic cover / name / tag fetch and Find save game ask. All are on by
    default; a site that is off is skipped, so the fetch is also faster. Adult sites are only listed while the
    adult-sites switch is on (they are never asked otherwise); their own on/off choice is kept meanwhile."""

    def __init__(self, parent, cover_off, save_off):
        super().__init__(parent)
        self.setWindowTitle(tr("Sites searched"))
        box, outer = scroll_body(self)
        info = set_role(QLabel(tr("Untick a site to stop asking it. Fewer sites make the automatic fetch faster.")),
                        "hint")
        info.setWordWrap(True)
        box.addWidget(info)
        self.boxes = {"covers": {}, "saves": {}}
        self.hidden_off = {"covers": set(), "saves": set()}     # adult sites not shown: their choice stays
        for key, title, sites, off, adult in (
                ("covers", tr("Covers, names and tags"), covers.SITES, cover_off, covers.NSFW_SOURCES),
                ("saves", tr("Save games"), saves.SITES, save_off, {"doujin-savedata.blog.jp"})):
            box.addWidget(set_role(QLabel(title), "section"))
            grid = QGridLayout()
            shown = [site for site in sites if covers.NSFW or site not in adult]
            self.hidden_off[key] = {site for site in off if site not in shown}
            for n, site in enumerate(shown):
                cb = QCheckBox(site)
                cb.setChecked(site not in off)
                self.boxes[key][site] = cb
                grid.addWidget(cb, n // 2, n % 2)
            box.addLayout(grid)
            row = QHBoxLayout()
            for text, state in ((tr("All"), True), (tr("None"), False)):
                b = set_role(QPushButton(text), "secondary")
                b.clicked.connect(lambda _=False, k=key, st=state: [cb.setChecked(st) for cb in
                                                                    self.boxes[k].values()])
                row.addWidget(b)
            row.addStretch(1)
            box.addLayout(row)
        if not covers.NSFW:
            note = set_role(QLabel(tr("Adult sites are listed here when “Adult (18+) sites” is on.")), "hint")
            note.setWordWrap(True)
            box.addWidget(note)
        box.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        set_role(buttons.button(QDialogButtonBox.Save), "primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        guard_wheel(self)
        fit_to_screen(self)

    def sites_off(self):
        """{"covers": [sites off], "saves": [sites off]}"""
        return {key: sorted({site for site, cb in boxes.items() if not cb.isChecked()} | self.hidden_off[key])
                for key, boxes in self.boxes.items()}


class FolderOrderDialog(QDialog):
    """Drag the folders into the order the library shows them in (By folder)."""

    def __init__(self, parent, groups):
        super().__init__(parent)
        self.setWindowTitle(tr("Folder order"))
        self.resize(380, 520)
        self.reset = False
        box = QVBoxLayout(self)
        info = set_role(QLabel(tr("Drag a folder up or down. The library shows them in this order.")), "hint")
        info.setWordWrap(True)
        box.addWidget(info)
        self.list = QListWidget()
        self.list.setDragDropMode(QListWidget.InternalMove)
        self.list.setDefaultDropAction(Qt.MoveAction)
        for g in groups:
            self.list.addItem(g)
        box.addWidget(self.list, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        set_role(buttons.button(QDialogButtonBox.Save), "primary")
        auto = buttons.addButton(tr("Automatic order"), QDialogButtonBox.ResetRole)
        auto.setToolTip(tr("Forget the custom order: dated folders newest first, then the rest by name"))
        auto.clicked.connect(self.use_automatic)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

    def use_automatic(self):
        self.reset = True
        self.accept()

    def order(self):
        return [] if self.reset else [self.list.item(i).text() for i in range(self.list.count())]


class NameRulesDialog(QDialog):
    """Regex find → replace rules for game names, with a live preview on the library."""

    def __init__(self, parent, rules, entries, derive):
        super().__init__(parent)
        self.setWindowTitle(tr("Name cleanup rules"))
        self.resize(640, 560)
        self.entries = entries
        self.derive = derive              # (entry, rules) -> name
        box = QVBoxLayout(self)
        info = set_role(QLabel(tr("Applied after the built-in cleaning (which already removes [tags], RJ codes, "
                                  "versions, 64bit…) to every name you did not type yourself. Find is a regular "
                                  "expression; Replace may use \\1 for groups. Empty Replace = delete.")), "hint")
        info.setWordWrap(True)
        box.addWidget(info)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("On"), tr("Find (regex)"), tr("Replace with")])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self.preview)
        box.addWidget(self.table, 1)
        row = QHBoxLayout()
        add = set_icon(set_role(QPushButton(tr("Add rule")), "secondary"), "plus")
        add.clicked.connect(lambda: self.add_row({"find": "", "replace": "", "on": True}, edit=True))
        remove = set_icon(set_role(QPushButton(tr("Remove rule")), "secondary"), "minus")
        remove.clicked.connect(self.remove_row)
        examples = set_role(QPushButton(tr("Examples ▾")), "secondary")
        menu = QMenu(examples)
        for label, rule in (
                (tr("Remove “(Steam)” / “(DL)” left in names"), {"find": r"\s*\((?:Steam|DL|DLsite)\)", "replace": ""}),
                (tr("Remove a trailing “Full”"), {"find": r"\s+Full$", "replace": ""}),
                (tr("Remove “Final Version” / “Complete Edition”"), {"find": "(?i)\\s*(final version|complete edition)$",
                                                                 "replace": ""}),
                (tr("Underscores and dots between words → spaces"), {"find": r"(?<=\w)[_.](?=\w)", "replace": " "}),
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
        buttons.button(QDialogButtonBox.Save).setText(tr("Save && rename"))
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
        text = tr("{changed} of {count} names change with these rules"
               ).format(changed=changed, count=len(self.entries))
        if errors:
            text = "⚠ " + "; ".join(errors) + " · " + text
        self.status.setText(text)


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

    def __init__(self, parent, ready_text=tr("Ready! Asking the AI now…"), update=None):
        """update: (installed tag, newest tag) to offer an update of the launcher's own copy instead."""
        super().__init__(parent)
        self.setWindowTitle(tr("Update Ask AI helper") if update else tr("Turn on Ask AI"))
        self.setMinimumWidth(480)
        self.ready_text = ready_text
        self.path = None
        self.cancel_flag = False
        self.is_open = True
        box = QVBoxLayout(self)
        title = QLabel(tr("<h3>A new version of the Ask AI helper is out</h3>") if update
                       else tr("<h3>Ask AI needs a small free helper</h3>"))
        box.addWidget(title)
        text = QLabel(
            tr("Ask AI uses <b>opencode</b>, a free, open-source program that looks up your game's error on "
               "the web and explains what to try.<br><br><span style='color:{color}'>✔</span> Free, no account "
               "or sign-up<br><span style='color:{color}'>✔</span> Installed only for this launcher: no "
               "password, nothing else on your computer changes<br><span style='color:{color}'>✔</span> "
               "Official download, checked before use (about 120 MB)<br><span style='color:{color}'>✔</span> "
               "Remove it any time: Settings → Help → Ask AI: remove helper"
            ).format(color=theme.color('success_text')))
        if update:
            text = QLabel(tr("opencode <b>{value}</b> is available (this launcher has {value2}). New versions "
                             "fix searches and models that stopped working.<br><br>Official download, checked "
                             "before use (about 120 MB). If you say not now, you are asked again only when a "
                             "newer version comes out."
                          ).format(value=update[1], value2=update[0] or tr('an older version')))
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
        self.later = QPushButton(tr("Not now"))
        self.later.clicked.connect(self.reject)
        self.go = set_icon(QPushButton(tr("Update") if update else tr("Set it up for me")), "download")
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
        self.go.setText(tr("Setting up…"))
        self.later.setText(tr("Cancel"))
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
            self.state.setText(tr("Setup did not finish: {result}\nCheck your internet connection and try "
                                  "again.").format(result=result))
            self.go.setEnabled(True)
            self.go.setText(tr("Try again"))
            self.later.setText(tr("Not now"))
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
        self.setWindowTitle(tr("Download Proton"))
        self.setMinimumWidth(540)
        self.installed = None
        self.cancel_flag = False
        self.is_open = True
        box = QVBoxLayout(self)
        box.addWidget(QLabel(tr("<h3>Get a Proton build for your games</h3>")))
        intro = QLabel(tr("Proton is what runs Windows games on Linux. Pick one; each is about 500 MB."))
        intro.setWordWrap(True)
        box.addWidget(intro)
        self.choice = QButtonGroup(self)
        self.radios = {}
        for kind, (label, text, _api, _pattern) in protondl.KINDS.items():
            radio = QRadioButton(f"{label}" + (tr("  (recommended)") if kind == "ge" else ""))
            radio.setChecked(kind == "ge")
            self.choice.addButton(radio)
            self.radios[kind] = radio
            box.addWidget(radio)
            hint = set_role(QLabel(text), "hint")
            hint.setWordWrap(True)
            hint.setContentsMargins(24, 0, 0, 4)
            box.addWidget(hint)
        where = QLabel(tr("Downloaded from the project's official GitHub page and checked before use. "
                          "Installed in {short_path}: no password, nothing else on your computer changes. "
                          "Delete the folder to remove it."
                       ).format(short_path=short_path(protondl.target_dir())))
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
        self.later = QPushButton(tr("Not now"))
        self.later.clicked.connect(self.reject)
        self.go = set_icon(set_role(QPushButton(tr("Download and install")), "download"), "download")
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
        self.go.setText(tr("Working…"))
        self.later.setText(tr("Cancel"))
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
            self.state.setText(tr("Download did not finish: {result}").format(result=result))
            self.go.setEnabled(True)
            self.go.setText(tr("Try again"))
            self.later.setText(tr("Not now"))
            for r in self.radios.values():
                r.setEnabled(True)
            self.cancel_flag = False
            return
        name, new = result
        self.installed = name
        set_role(self.state, "status", kind="ok")
        self.state.setText(tr("Installed {name}.").format(name=name) if new else tr("{name} is already installed.").format(name=name))
        self.bar.hide()
        QTimer.singleShot(900, self.accept)

    def done(self, result):
        self.cancel_flag = True
        self.is_open = False
        super().done(result)


class DiagnoseDialog(SearchDialog):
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
        self.local_job = None            # threading.Event of a running local answer; set = cancel
        self.setWindowTitle(tr("Diagnose — {name}").format(name=name))
        self.resize(720, 560)
        self.is_open = True
        self.name, self.engine = name, engine
        self.result = None

        box = QVBoxLayout(self)
        self.summary = QTextBrowser()
        self.summary.setOpenExternalLinks(False)
        self.summary.setHtml(tr("<i>Reading logs…</i>"))
        self.answer = QTextBrowser()
        # answers hold text from models and websites: a click opens web pages only, never a file or another app
        self.answer.setOpenLinks(False)
        self.answer.anchorClicked.connect(
            lambda url: open_private(url.toString()) if url.scheme() in ("http", "https") else None)
        self.answer.setPlaceholderText(tr("Ask AI searches the web for these errors with opencode "
                                          "and writes its suggestion here."))
        self.views = QTabWidget()
        self.views.addTab(self.summary, tr("From the logs"))
        self.views.addTab(self.answer, tr("AI answer"))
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

        box.addWidget(QLabel(tr("Error lines from the logs (pick one, edit the search, then search):")))
        self.errors = QListWidget()
        self.errors.currentItemChanged.connect(self.pick)
        self.errors.itemDoubleClicked.connect(lambda _: self.search(self.SEARCH[0][1]))
        box.addWidget(self.errors, 2)
        self.errors.setMinimumHeight(70)

        row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText(tr("Search terms"))
        self.query.returnPressed.connect(lambda: self.search(self.SEARCH[0][1]))
        row.addWidget(self.query, 1)
        search = set_icon(QPushButton(tr("Search")), "external-link")
        search.setToolTip(tr("Opens a private browser window. Paths and addresses are already removed."))
        search.clicked.connect(lambda: self.search(self.SEARCH[0][1]))
        menu = QMenu(search)
        for label, template in self.SEARCH:
            menu.addAction(label, lambda t=template: self.search(t))
        menu.addAction(tr("ProtonDB (game name)"), lambda: open_private(
            "https://www.protondb.com/search?q=" + quote(self.name)))
        menu.addAction(tr("Game name + linux proton (Google)"), lambda: open_private(
            "https://www.google.com/search?q=" + quote("\"{name}\" proton linux".format(name=self.name))))
        more = QToolButton()
        more.setText("▾")
        more.setToolTip(tr("Other sites"))
        more.setMenu(menu)
        more.setPopupMode(QToolButton.InstantPopup)
        row.addWidget(search)
        row.addWidget(more)
        box.addLayout(row)

        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Also gather (shown here and sent with Ask AI):")))
        self.exe, self.prefix = Path(exe), Path(prefix)
        self.facts = {}
        self.fact_boxes = {}
        for key, text, tip in (
                ("env", tr("Launch environment"), tr("VR/Wine/Proton variables the launch used, OpenVR runtime, "
                                                 "non-ASCII path. Paths are shortened.")),
                ("system", tr("System info"), tr("GPU + driver, Vulkan, 32-bit Vulkan packages, CPU, RAM, kernel, "
                                             "session.")),
                ("prefix", tr("Prefix info"), tr("Prefix 32/64-bit, winetricks verbs, DLLs next to the exe, exe "
                                             "bitness."))):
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
        self.logs_button = set_icon(QPushButton(tr("Open log")), "file-text")
        self.logs_menu = QMenu(self.logs_button)
        self.logs_button.setMenu(self.logs_menu)
        row.addWidget(self.logs_button)
        copy = set_icon(QPushButton(tr("Copy report")), "copy")
        copy.setToolTip(tr("Copies the findings and error lines, e.g. to paste into a forum post or an AI chat."))
        copy.clicked.connect(self.copy_report)
        row.addWidget(copy)
        self.ask = set_icon(QPushButton(tr("Ask AI")), "sparkles")
        set_role(self.ask, "primary")
        self.ask.setToolTip(tr("Runs opencode (web search only; shell and file access are blocked) with the "
                               "cleaned report, the game's name, engine and runtime. Takes about 20–90 s."))
        self.ask.clicked.connect(lambda: self.ask_ai())
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setToolTip(tr("opencode/… are online models (the free ones need no account). ollama/… are the models on your PC, from Ollama."))
        self.model.addItem(self.ui.get("ai_model", AI_DEFAULT_MODEL))
        local = self.ui.get("ai_local_model")          # kept apart: AI names and search words read ai_model
        if local:
            self.model.addItem(local)
            if self.ui.get("ai_use_local"):
                self.model.setCurrentText(local)
        bridge().run(localai.models, self.fill_models)
        self.model.setMinimumWidth(280)     # "opencode/deepseek-v4.1-flash-free" fits
        self.opencode = ocsetup.find()
        self.update_to = None
        if self.opencode:
            bridge().run(self.free_models, self.fill_models)
            bridge().run(ocsetup.update_available, lambda tag: setattr(self, "update_to", tag)
                         if alive(self) and isinstance(tag, str) else None)
        row.addWidget(self.ask)
        row.addWidget(self.model)
        self.relaunch = set_icon(QPushButton(tr("Relaunch with Proton log")), "rotate-ccw")
        self.relaunch.setToolTip(tr("Launches once with PROTON_LOG=1 (detailed, can be large); "
                                    "your saved options are not changed."))
        self.relaunch.clicked.connect(lambda: self.done(self.RELAUNCH))
        row.addWidget(self.relaunch)
        row.addStretch(1)
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.reject)
        row.addWidget(close)
        box.addLayout(row)

        bridge().run(lambda: diag.analyze(exe, prefix, engine, game_log), self.show_result)

    def show_result(self, result):
        if not alive(self):
            return
        if isinstance(result, Exception):
            failed = tr("Diagnosis failed:")
            self.summary.setHtml(f"<b>{failed}</b> {html_escape(str(result))}")
            return
        self.result = result
        colors = {"known": theme.color("danger_text"), "possible": theme.color("warning_text")}
        parts = []
        likely, means = tr("Likely causes"), tr("this line reliably means it")
        common, nothing = tr("a common cause"), tr("No known problem matched")
        below, first_fatal = tr("Search the error lines below."), tr("First fatal event")
        words = {"known": tr("known"), "possible": tr("possible")}
        if result["findings"]:
            parts.append(
                f"<h3>{likely} <span style='font-size:small;font-weight:normal;color:#888'>"
                f"(<span style='color:{colors['known']}'>{words['known']}</span> = {means}, "
                f"<span style='color:{colors['possible']}'>{words['possible']}</span> = {common})</span></h3>")
            for f in result["findings"]:
                title = tr(f["template"]).format(*f["args"]) if f["args"] else tr(f["template"])
                parts.append(
                    f"<p><span style='color:{colors.get(f['certainty'], '#888')}'><b>"
                    f"[{words.get(f['certainty'], f['certainty'])}]</b></span> <b>{html_escape(title)}</b><br>"
                    f"→ {html_escape(tr(f['advice']))}<br>"
                    f"<span style='color:#888'>{html_escape(f['source'])}: "
                    f"{html_escape(f['line'][:160])}</span></p>")
        else:
            parts.append(f"<h3 style='color:{theme.color('accent')}'>{nothing}</h3><p>{below}</p>")
        for ev in result.get("events", []):
            pre = (html_escape("\n".join(ev["before"][-12:]))
                   + f"\n<span style='color:{theme.color('danger_text')}'><b>▶ {html_escape(ev['line'])}</b></span>\n"
                   + html_escape("\n".join(ev["after"][:5])))
            where = tr("{source}, line {line_no}").format(source=html_escape(ev['source']), line_no=ev['line_no'])
            parts.append(f"<h3 style='color:{theme.color('danger_text')}'>{first_fatal} "
                         f"<span style='color:#888;font-weight:normal'>({where})</span></h3>"
                         f"<pre style='font-size:small'>{pre}</pre>")
        for lp in result.get("loops", []):
            total = tr("{count} times").format(count=f"{lp['total']:,}") if lp.get("total") else tr("{share:.0%} of the end"
                                                                     ).format(share=lp['share'])
            loop = tr("The {source} ends in a loop").format(source=html_escape(lp['source']))
            stuck = tr("The game was stuck repeating this; the cause is usually just before it starts.")
            parts.append(f"<p><b style='color:{theme.color('warning_text')}'>{loop}</b> ({total}): "
                         f"<code>{html_escape(lp['line'][:120])}</code><br>{stuck}</p>")
        if result["notes"]:
            parts.append("<p>" + "<br>".join("• " + html_escape(n) for n in result["notes"]) + "</p>")
        for name, facts in self.checked_facts():
            parts.append(f"<h3>{tr(name)}</h3><p style='font-size:small'>"
                         + "<br>".join(html_escape(f) for f in facts) + "</p>")
        if result["logs"]:
            read = tr("Read:")
            parts.append(f"<p style='color:#888'>{read} " + ", ".join(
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
        self.logs_menu.addAction(tr("Logs folder"), lambda: open_path(LOG_DIR))
        for ev in result.get("events", []):
            item = QListWidgetItem(tr("▶ first fatal: {line}").format(line=ev['line']))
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
        names = {"env": QT_TR_NOOP("Launch environment"), "system": QT_TR_NOOP("System"),
                 "prefix": QT_TR_NOOP("Prefix")}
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
        have = {self.model.itemText(i) for i in range(self.model.count())}
        for m in models:
            if m not in have:
                self.model.addItem(m)

    def report_text(self):
        r = self.result
        lines = ["Game: {name}  ({engine})".format(name=self.name, engine=self.engine)]
        for f in r["findings"]:
            lines.append(f"[{f['certainty']}] {f['title']} -> {f['advice']}  ({f['line']})")
        lines += r["notes"]
        lines.append("Error lines:")
        lines += [f"  {e['count']}x [{e['source']}] {e['clean']}" for e in r["errors"][:15]]
        for ev in r.get("events", []):
            lines.append("First fatal event in {source} (line {line_no}), with the lines before it:".format(source=ev['source'], line_no=ev['line_no']))
            lines += ["  " + x for x in ev["before"][-20:]]
            lines.append("  >>> " + ev["line"])
            lines += ["  " + x for x in ev["after"][:8]]
        for lp in r.get("loops", []):
            lines.append("{source} ends in a loop: '{line}' repeated {value} times".format(source=lp['source'], line=lp['line'], value=lp['total'] or 'many'))
        for name, facts in self.checked_facts():
            lines.append(f"{name}:")
            lines += ["  " + f for f in facts]
        return "\n".join(lines)

    def next_free_model(self):
        """Another model from the list not tried in this ask (for "Free usage limit reached")."""
        for i in range(self.model.count()):
            m = self.model.itemText(i)
            if m not in self.tried_models and not localai.is_local(m):
                return m
        return None

    def ask_ai(self, retry=False):
        if self.proc or self.local_job:
            self.stop_ai()
            return
        if not self.result:
            return
        if localai.is_local(self.model.currentText().strip()):
            self.ask_local(self.model.currentText().strip())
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
        self.show_disclaimer()
        model = self.model.currentText().strip() or AI_DEFAULT_MODEL
        self.tried_models.add(model)
        self.ui["ai_model"] = model
        self.ui["ai_use_local"] = False
        folder = prepare_ai_dir()
        prompt = AI_PROMPT.format(context=self.context, report=self.report_text())
        self.ai_started([*self.limit_notes,
                         tr("*Asking {model}… (usually 20 s – 3 min)*").format(model=model), ""])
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

    def show_disclaimer(self):
        if self.ui.get("ai_disclaimer_seen"):
            return
        box_ = QMessageBox(QMessageBox.Warning, tr("Before you use Ask AI"), "", QMessageBox.Ok, self)
        box_.setTextFormat(Qt.RichText)
        box_.setText(
            tr("<p style='color:{color}'><b>Ask AI can be wrong.</b> It searches the web and writes a "
               "suggestion that may be outdated or confidently mistaken, especially for games nobody has "
               "reported on.</p><p style='color:{color}'>Use it only as a tool to get ideas: check its "
               "sources, try one change at a time, and back up saves before changing a prefix.</p><p "
               "style='color:#888'>This message is shown only once.</p>"
            ).format(color=theme.color('danger_text')))
        box_.exec()
        self.ui["ai_disclaimer_seen"] = True

    def ai_started(self, progress):
        self.stopped = False
        self.views.setCurrentWidget(self.answer)
        self.ask.setText(tr("Stop AI"))
        set_icon(self.ask, "square")
        set_role(self.ask, "danger")
        self.ask.setToolTip(tr("Stop the AI search"))
        self.model.setEnabled(False)
        self.started = time.time()
        self.searches = 0
        self.last_step = ""
        self.busy_row.show()
        self.ai_tick()
        self.tick.start(1000)
        self.views.setTabText(1, tr("AI answer ⏳"))
        self.progress = progress
        self.answer.setMarkdown("\n".join(self.progress))

    def ai_idle(self):
        self.tick.stop()
        self.busy_row.hide()
        self.views.setTabText(1, tr("AI answer"))
        self.model.setEnabled(True)
        self.ask.setText(tr("Ask AI"))
        set_icon(self.ask, "sparkles")
        self.ask.setToolTip(tr("Ask again (e.g. after ticking more facts or picking another model)"))
        set_role(self.ask, "primary")

    def save_answer(self, text):
        try:
            self.game_log.with_suffix(".ai.md").write_text(
                f"# {self.name} — {datetime.now():%Y-%m-%d %H:%M} — {self.model.currentText()}\n\n{text}\n")
        except OSError:
            pass

    def ask_local(self, model):
        """A model in the user's Ollama: Chira searches the web, the model reads the results and answers."""
        self.show_disclaimer()
        self.ui["ai_local_model"], self.ui["ai_use_local"] = model, True
        words = self.query.text().strip() or f"{self.engine} game does not start"      # never the game's name
        report, context = self.report_text(), self.context
        job = self.local_job = threading.Event()
        self.ai_started([tr("*Searching the web for: {words}*").format(words=words)])

        def show(text):
            if alive(self) and self.local_job is job and not job.is_set():
                self.answer.setMarkdown(localai.safe(text))

        def work():
            results = localai.search(f"{words} proton wine linux")
            if job.is_set():
                return results, ""
            bridge().post(lambda: show(tr("*Asking {model}… (the first words take longest)*").format(model=model)))
            last = [0.0]

            def grew(text):
                if time.time() - last[0] > 0.2:
                    last[0] = time.time()
                    bridge().post(lambda: show(text))
            return results, localai.ask(model, localai.prompt(report, context, results), grew, job)

        def finished(outcome):
            if not alive(self) or self.local_job is not job:
                return
            self.local_job = None
            self.ai_idle()
            if job.is_set():
                self.answer.setMarkdown(tr("**Stopped.**"))
            elif isinstance(outcome, Exception):
                self.answer.setMarkdown(tr("**The local model failed:** {error}").format(error=outcome))
            else:
                results, answer = outcome
                text = localai.safe(answer.strip()) or tr("**No answer.** ")
                if results:
                    text += "\n\n---\n*" + tr("Sources:") + "*\n\n" + localai.sources(results)
                else:
                    text += "\n\n---\n*" + tr("The web search found nothing, so this was answered without it.") + "*"
                self.answer.setMarkdown(text)
                self.save_answer(text)
        bridge().run(work, finished)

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
        if self.local_job:
            self.busy_label.setText(f"{secs // 60}:{secs % 60:02d}")
            return
        last = re.sub(r"^.*?Web Search( via \w+)?\s*", "", self.last_step)[:70]
        self.busy_label.setText(tr("Working… {value}:{value2:02d} · {searches} searches"
                                ).format(value=secs // 60, value2=secs % 60, searches=self.searches)
                                + (f" · {last}" if last else " · " + tr("thinking")))

    def stop_ai(self):
        if self.local_job:
            # the window is free at once; the worker stops at Ollama's next word and its answer is dropped
            self.local_job.set()
            self.local_job = None
            self.ai_idle()
            self.answer.setMarkdown(tr("**Stopped.**"))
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
        self.ai_idle()
        if getattr(self, "stopped", False):
            self.answer.setMarkdown(tr("**Stopped.**") + "\n\n" + "\n".join(self.progress[len(self.limit_notes) + 2:]))
            return
        if isinstance(lines, Exception):
            self.answer.setMarkdown(tr("**opencode failed:** {lines}").format(lines=lines))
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
                self.limit_notes.append(tr("*{currentText}: free usage limit reached, trying {nxt}…*"
                                        ).format(currentText=self.model.currentText(), nxt=nxt))
                self.model.setCurrentText(nxt)
                self.ask_ai(retry=True)
                return
        if not answer:
            answer = tr("**No answer.** ") + (" ".join(errors) or tr("opencode printed nothing."))
            if limited:
                answer += (tr("\n\nEvery free model in the list refused the request (free usage limit). "
                              "Try again later, or type another model in the box next to Ask AI."))
        steps = [p for p in self.progress[len(self.limit_notes) + 2:]]
        text = answer + ("\n\n---\n*" + tr("Searches:") + "*\n" + "\n".join(steps) if steps else "")
        if self.limit_notes:
            text = "\n\n".join(self.limit_notes + ["*" + tr("Answer from {model}:").format(model=self.model.currentText()) + "*", text])
        self.answer.setMarkdown(text)
        self.save_answer(text)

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

class SaveFinder(SearchDialog):
    """Search save-sharing sites for the game's saves; open a hit in the browser; open the save folder."""

    def __init__(self, parent, entry, folders, engine="Google", appdata=None, ui=None, save_ui=None):
        super().__init__(parent)
        self.appdata = appdata
        self.ui, self.save_ui = ui, save_ui
        self.engine_name = engine if engine in saves.ENGINE_NAMES else saves.ENGINE_NAMES[0]
        self.setWindowTitle(tr("Find save game — {name}").format(name=entry['name']))
        self.resize(680, 440)
        self.entry = entry
        self.is_open = True
        self.generation = 0
        box = QVBoxLayout(self)

        row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText(tr("Automatic: RJ code, Japanese title, name — or type your own search"))
        self.query.setClearButtonEnabled(True)
        self.query.returnPressed.connect(self.search)
        go = set_icon(set_role(QPushButton(tr("Search")), "primary"), "search")
        go.clicked.connect(self.search)
        row.addWidget(self.query, 1)
        row.addWidget(go)
        box.addLayout(row)

        self.status = set_role(QLabel(), "muted")
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self.get_save())
        box.addWidget(self.list, 1)

        note = set_role(QLabel(tr("Back up your own save folder before copying a downloaded save into it. "
                                  "Downloads come from third-party sites: scan archives, never run .exe files "
                                  "from them.") + ("" if covers.NSFW else tr("\nAdult sites are off, so "
                                  "doujin-savedata.blog.jp (DLsite / FANZA games) is not searched "
                                  "(Settings → Library)."))), "hint")
        note.setWordWrap(True)
        box.addWidget(note)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        more = buttons.addButton("⋯", QDialogButtonBox.ActionRole)
        more.setToolTip(tr("More: search in the browser, a save you already have, the save folder"))
        more_menu = QMenu(more)
        self.web_menu = more_menu.addMenu(tr("Search in browser"))
        self.web_menu.aboutToShow.connect(self.fill_web_menu)      # built from the current search text
        more_menu.addSeparator()
        more_menu.addAction(tr("Install a save file I already have…"), self.install_file)
        more_menu.addAction(tr("Install a folder of save files…"), self.install_folder)
        more_menu.addSeparator()
        folder_menu = more_menu.addMenu(tr("Open save folder"))
        for f in folders:
            folder_menu.addAction(short_path(f), lambda f=f: open_path(f))
        game_dir = Path(entry["path"]).parent
        if game_dir not in folders:
            folder_menu.addAction(tr("Game folder: {short_path}").format(short_path=short_path(game_dir)), lambda: open_path(game_dir))
        more.setMenu(more_menu)
        open_button = buttons.addButton(tr("Open page"), QDialogButtonBox.ActionRole)
        open_button.setToolTip(tr("Only open the selected result in the browser"))
        open_button.clicked.connect(lambda: self.open_item(self.list.currentItem()))
        self.get_button = set_role(buttons.addButton(tr("Get this save"), QDialogButtonBox.ActionRole), "primary")
        self.get_button.setToolTip(tr("Download the selected save and put it where the game keeps its saves "
                                      "(double-click does the same). A site that needs the browser opens "
                                      "there: download the file, Chira picks it up from your Downloads folder. "
                                      "What it replaces is backed up, Undo puts it back."))
        self.get_button.clicked.connect(self.get_save)
        self.get_button.setEnabled(False)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.search()

    def fill_web_menu(self):
        menu = self.web_menu
        menu.clear()
        typed = self.query.text().strip()
        auto = saves.queries(self.entry)
        main = typed or (auto[0][1] if auto else self.entry["name"])
        latin = typed or next((t for k, t in auto if k == "name"), None)
        japanese = None if typed else next((t for k, t in auto if k == "japanese"), None)
        engine = self.engine_name
        pick = menu.addMenu(tr("Search engine: {engine}").format(engine=engine))
        for name in saves.ENGINE_NAMES:
            action = pick.addAction(name, lambda n=name: self.set_engine(n))
            action.setCheckable(True)
            action.setChecked(name == engine)
        menu.addSection(engine)
        for label, url in saves.browser_searches(main, latin, japanese, engine):
            if not label:
                menu.addSection(tr("Save sites"))
            else:
                menu.addAction(label, lambda u=url: open_private(u))

    def set_engine(self, name):
        """Search engine for this window's browser searches (the default stays in Settings → Library)."""
        self.engine_name = name

    def search(self):
        self.generation += 1
        gen = self.generation
        typed = self.query.text().strip() or None
        self.list.clear()
        self.status.setText(tr("Searching…"))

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
            self.status.setText(tr("Search failed: {result}").format(result=result))
            return
        for h in result["hits"]:
            item = QListWidgetItem(f"{h['site']} · {h['date'] or '?'}   —   {h['title']}")
            item.setData(Qt.UserRole, h["url"])
            item.setToolTip(h["url"])
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        self.get_button.setEnabled(bool(self.list.count()))
        searched = ", ".join(result["queries"][:4]) or tr("(nothing to search for)")
        text = (tr("{count} found for: {searched}. Pick one and press Get this save."
                ).format(count=self.list.count(), searched=searched) if self.list.count()
                else tr("Nothing found for: {searched}. Try another name above, or ⋯ → Search in browser."
                     ).format(searched=searched))
        if result["errors"]:
            text += tr("\nNot reachable: ") + "; ".join(e.split(":")[0] for e in result["errors"])
        self.status.setText(text)

    def open_item(self, item):
        if item is not None and item.data(Qt.UserRole):
            open_private(item.data(Qt.UserRole))

    def install_dialog(self, source):
        dialog = SaveInstallDialog(self, self.entry, source, self.appdata, auto=True, ui=self.ui,
                                   save_ui=self.save_ui)
        dialog.exec()
        dialog.deleteLater()

    def get_save(self):
        item = self.list.currentItem()
        if item is None or not item.data(Qt.UserRole):
            self.status.setText(tr("Pick a result in the list first."))
            return
        self.install_dialog(("url", item.data(Qt.UserRole)))

    def install_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Downloaded save"), str(HOME / "Downloads"),
                                              (tr("Archives") + " (*.zip *.7z *.rar);;" + tr("All files") + " (*)"))
        if path:
            self.install_dialog(("file", path))

    def install_folder(self):
        path = QFileDialog.getExistingDirectory(self, tr("Folder with the save files"), str(HOME / "Downloads"))
        if path:
            self.install_dialog(("folder", path))

    def done(self, result):
        self.is_open = False
        self.generation += 1
        super().done(result)


def yes_no_buttons(box, yes, no=tr("Cancel"), danger=False):
    """The two answers of a question box, impossible to mix up: each says what it does ("Remove", "Keep"),
    yes is filled (red when it deletes or risks something) with a ✓, no is plain with a ✕. A risky question
    starts on no; Esc is always no. Returns the yes button."""
    y = set_icon(set_role(box.addButton(yes, QMessageBox.AcceptRole), "danger" if danger else "primary"),
                 "trash" if danger and re.match(r"(?i)remove|delete", yes) else "check")
    n = set_icon(set_role(box.addButton(no, QMessageBox.RejectRole), "secondary"), "x")
    box.setDefaultButton(n if danger else y)
    box.setEscapeButton(n)
    return y


def ask(parent, title, text, yes, no=tr("Cancel"), danger=False):
    """A yes/no question with buttons named by what they do (see yes_no_buttons). True = yes.
    Tests set ask.answer to True / False to answer without a window."""
    if ask.answer is not None:
        return ask.answer
    box = QMessageBox(QMessageBox.Warning if danger else QMessageBox.Question, title, text, parent=parent)
    y = yes_no_buttons(box, yes, no, danger)
    box.exec()
    ok = box.clickedButton() is y
    box.deleteLater()
    return ok


ask.answer = None


class AboutPagePicker(SearchDialog):
    """Pick the page a game's description and screenshots come from: a search result from a site Chira can
    read, or a pasted link. .page is the chosen candidate; .automatic is True for "let Chira find it"."""

    def __init__(self, parent, entry):
        super().__init__(parent)
        self.setWindowTitle(tr("Description page — {name}").format(name=entry['name']))
        self.resize(560, 460)
        self.entry, self.page, self.automatic, self.is_open = entry, None, False, True
        self.generation = 0
        box = QVBoxLayout(self)
        intro = QLabel(tr("Where should the description and screenshots come from? Pick a search result, or "
                          "paste the game's page."))
        intro.setWordWrap(True)
        box.addWidget(intro)
        row = QHBoxLayout()
        self.query = QLineEdit((lib.cover_queries(entry) or [entry.get("name", "")])[0])
        self.query.returnPressed.connect(self.search)
        go = set_icon(QPushButton(tr("Search")), "search")
        go.clicked.connect(self.search)
        row.addWidget(self.query, 1)
        row.addWidget(go)
        box.addLayout(row)
        self.status = set_role(QLabel(), "muted")
        box.addWidget(self.status)
        self.results = QListWidget()
        self.results.itemDoubleClicked.connect(lambda *_: self.use())
        self.results.currentItemChanged.connect(lambda *_: self.link.clear() if self.results.currentItem() else None)
        box.addWidget(self.results, 1)
        box.addWidget(QLabel(tr("Or paste its link:")))
        self.link = QLineEdit()
        self.link.setPlaceholderText(tr("A {PAGE_SITES} page, e.g. https://store.steampowered.com/app/…"
                                     ).format(PAGE_SITES=covers.PAGE_SITES))
        self.link.textEdited.connect(lambda *_: self.results.setCurrentItem(None))
        self.link.returnPressed.connect(self.use)
        box.addWidget(self.link)
        buttons = QHBoxLayout()
        if entry.get("about_page"):
            auto = set_icon(QPushButton(tr("Find it automatically")), "wand-sparkles")
            set_role(auto, "quiet")
            auto.setToolTip(tr("Forget the chosen page ({get}) and let Chira look for the game again"
                            ).format(get=entry['about_page'].get('source', '')))
            auto.clicked.connect(self.choose_automatic)
            buttons.addWidget(auto)
        buttons.addStretch(1)
        self.ok = set_icon(set_role(QPushButton(tr("Use this page")), "primary"), "check")
        self.ok.clicked.connect(self.use)
        cancel = set_icon(set_role(QPushButton(tr("Cancel")), "secondary"), "x")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(self.ok)
        buttons.addWidget(cancel)
        box.addLayout(buttons)
        self.search()

    def search(self):
        self.generation += 1
        generation, query, path = self.generation, self.query.text().strip(), self.entry["path"]
        self.results.clear()
        self.status.setText(tr("Searching…"))

        def work():
            return [c for c in covers.candidates(path, [query], want=14)
                    if c.get("source") in covers.ABOUT_READERS and c.get("id")]

        def done(found):
            if not alive(self) or generation != self.generation:
                return
            if isinstance(found, Exception):
                self.status.setText(tr("The search failed ({found}). Paste the link instead.").format(found=found))
                return
            for c in found:
                item = QListWidgetItem(f"{c['source']} · {c['title']}")
                item.setData(Qt.UserRole, c)
                item.setToolTip(c.get("link") or "")
                self.results.addItem(item)
            self.status.setText(tr("{count} pages. Double-click one, or paste a link below."
                                ).format(count=len(found)) if found else
                                tr("Nothing found. Change the search, or paste a {PAGE_SITES} link."
                                ).format(PAGE_SITES=covers.PAGE_SITES))
        bridge().run(work, done)

    def use(self):
        link = self.link.text().strip()
        if not link:
            item = self.results.currentItem()
            if item is None:
                self.status.setText(tr("Pick a page in the list, or paste a link."))
                return
            self.page = item.data(Qt.UserRole)
            self.accept()
            return
        self.ok.setEnabled(False)
        self.status.setText(tr("Reading the link…"))

        def done(page):
            if not alive(self):
                return
            self.ok.setEnabled(True)
            if isinstance(page, Exception) or not page:
                self.status.setText(tr("Chira can't read that page. It takes {PAGE_SITES} game pages."
                                    ).format(PAGE_SITES=covers.PAGE_SITES))
                return
            self.page = page
            self.accept()
        bridge().run(lambda: covers.page_from_link(link), done)

    def choose_automatic(self):
        self.automatic = True
        self.accept()

    def done(self, result):
        self.is_open = False
        super().done(result)


class ScreenshotViewer(QDialog):
    """A game's screenshots one at a time, as large as the window: ← → (or the buttons) step through them."""

    def __init__(self, parent, shots, index=0):
        super().__init__(parent)
        self.shots, self.index = shots, index
        self.resize(1000, 620)
        box = QVBoxLayout(self)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setMinimumSize(200, 120)
        self.image.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        box.addWidget(self.image, 1)
        row = QHBoxLayout()
        self.prev = set_icon(QPushButton(), "chevron-left")
        self.next = set_icon(QPushButton(), "chevron-right")
        self.where = set_role(QLabel(), "muted")
        self.prev.clicked.connect(lambda: self.step(-1))
        self.next.clicked.connect(lambda: self.step(1))
        close = set_icon(QPushButton(tr("Close")), "x")
        close.clicked.connect(self.accept)
        row.addStretch(1)                   # ‹ 3 of 6 ›  Close: one group in the middle, nothing far apart
        row.addWidget(self.prev)
        row.addWidget(self.where)
        row.addWidget(self.next)
        row.addSpacing(16)
        row.addWidget(close)
        row.addStretch(1)
        box.addLayout(row)
        for key, delta in ((Qt.Key_Left, -1), (Qt.Key_Right, 1)):   # shortcuts: the buttons would take the
            QShortcut(QKeySequence(key), self, lambda d=delta: self.step(d))   # arrows to move focus
        self.pixmap = QPixmap()
        self.step(0)

    def step(self, delta):
        if not self.shots:
            return
        self.index = (self.index + delta) % len(self.shots)
        self.pixmap = QPixmap(self.shots[self.index])
        self.where.setText(tr("{value} of {count}").format(value=self.index + 1, count=len(self.shots)))
        self.setWindowTitle(tr("Screenshot {value} of {count}"
                            ).format(value=self.index + 1, count=len(self.shots)))
        for b in (self.prev, self.next):
            b.setEnabled(len(self.shots) > 1)
        self.fit()

    def fit(self):
        if not self.pixmap.isNull():
            self.image.setPixmap(self.pixmap.scaled(self.image.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class SuggestedCoverDialog(QDialog):
    """A close-but-not-exact title match: the cover, the site's title and the game's name side by side, and
    the user decides. exec() returns USE, NOT_THIS or 0 (Later); .data holds the downloaded image."""
    USE, NOT_THIS = 1, 2

    def __init__(self, parent, entry, found):
        super().__init__(parent)
        self.setWindowTitle(tr("Suggested cover — {name}").format(name=entry['name']))
        self.data = None
        self.is_open = True
        box = QVBoxLayout(self)
        text = QLabel(tr("<b>{escape}</b> has no exact match. A close one on "
                         "{escape2}:<br>“{escape3}”<br><br>Is this the game?"
                      ).format(escape=html.escape(entry['name']), escape2=html.escape(found['source']), escape3=html.escape(found['title'])))
        text.setWordWrap(True)
        box.addWidget(text)
        self.image = QLabel(tr("Loading the image…"))
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setMinimumSize(320, 240)
        box.addWidget(self.image, 1)
        buttons = QDialogButtonBox()
        self.use = set_icon(set_role(buttons.addButton(tr("Use this cover"), QDialogButtonBox.AcceptRole), "primary"),
                            "check")
        self.use.setEnabled(False)
        self.use.clicked.connect(lambda: self.done(self.USE))
        no = set_icon(set_role(buttons.addButton(tr("Not this game"), QDialogButtonBox.DestructiveRole), "secondary"), "x")
        no.setToolTip(tr("Drop it: this image is not suggested again for this game"))
        no.clicked.connect(lambda: self.done(self.NOT_THIS))
        if found.get("link"):
            page = buttons.addButton(tr("Open its page"), QDialogButtonBox.ActionRole)
            page.clicked.connect(lambda: open_private(found["link"]))
        later = buttons.addButton(tr("Later"), QDialogButtonBox.RejectRole)
        later.clicked.connect(self.reject)
        box.addWidget(buttons)

        def work():
            try:
                return covers.download(found["url"])
            except Exception as error:
                return error
        bridge().run(work, self.loaded)

    def loaded(self, result):
        if not alive(self):
            return
        if isinstance(result, Exception) or not result:
            self.image.setText(tr("The image could not be loaded ({value}).").format(value=result or 'empty'))
            return
        pm = QPixmap()
        if not pm.loadFromData(result):
            self.image.setText(tr("The site sent something that is not an image."))
            return
        self.data = result
        self.image.setPixmap(pm.scaled(480, 360, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.use.setEnabled(True)

    def done(self, result):
        self.is_open = False
        super().done(result)


class SaveInstallDialog(QDialog):
    """Get a save (download it, or wait for the one downloaded in the browser), find where it goes, copy it in
    with a backup, and undo.

    auto=True is "Get this save": a site that needs the browser is opened in it and the Downloads folder is
    watched for the new archive; when the files and their folder are both clear, the save is installed after
    one confirmation (which the user can turn off: ui["save_install_ask"] = False). Anything unclear (no
    known folder, saves of another engine, a prefix not made yet) falls back to the folder dropdown."""

    WATCH_LIMIT = 30 * 60           # seconds the Downloads folder is watched

    def __init__(self, parent, entry, source, appdata=None, auto=False, ui=None, save_ui=None,
                 downloads=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Install save — {name}").format(name=entry['name']))
        self.resize(640, 460)
        self.entry, self.appdata = entry, appdata
        self.auto, self.ui, self.save_ui = auto, ui if ui is not None else {}, save_ui
        self.downloads = Path(downloads) if downloads else Path(
            QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or HOME / "Downloads")
        self.exe = Path(entry["path"])
        self.backup = None
        self.files = []
        self.unpack_root = None
        self.workdir = None
        self.source_name = Path(source[1]).name if source[0] != "url" else ""
        self.is_open = True
        box = QVBoxLayout(self)
        self.status = set_role(QLabel(tr("Working…")), "muted")
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(self.status.fontMetrics().lineSpacing() * 3)   # text changes never move rows
        self.status.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.found_text = ""
        box.addWidget(self.status)
        self.target_row = QWidget()
        row = QHBoxLayout(self.target_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel(tr("Put them in")))
        self.target = QComboBox()
        self.target.setEditable(False)
        self.target.currentIndexChanged.connect(self.show_plan)
        row.addWidget(self.target, 1)
        other = set_role(QPushButton(tr("Other folder…")), "secondary")
        other.clicked.connect(self.pick_other)
        row.addWidget(other)
        box.addWidget(self.target_row)
        self.list = QListWidget()
        box.addWidget(self.list, 1)
        hint = set_role(QLabel(tr("Files that already exist there are copied to the launcher's backup folder "
                                  "first (Undo puts them back). Saves from the internet can be for another "
                                  "version of the game: if the game does not like them, press Undo.")), "hint")
        hint.setWordWrap(True)
        box.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self.go = set_role(buttons.addButton(tr("Install"), QDialogButtonBox.AcceptRole), "primary")
        self.go.setEnabled(False)
        self.go.clicked.connect(self.do_install)
        self.undo_button = buttons.addButton(tr("Undo"), QDialogButtonBox.ActionRole)
        self.undo_button.setEnabled(False)
        self.undo_button.clicked.connect(self.do_undo)
        self.folder_button = buttons.addButton(tr("Open folder"), QDialogButtonBox.ActionRole)
        self.folder_button.hide()
        self.folder_button.clicked.connect(lambda: open_path(self.installed_to))
        self.browser_button = buttons.addButton(tr("Open page in browser"), QDialogButtonBox.ActionRole)
        self.browser_button.hide()
        self.pick_button = buttons.addButton(tr("Pick the file myself…"), QDialogButtonBox.ActionRole)
        self.pick_button.setToolTip(tr("Choose the downloaded save yourself (for example when the browser "
                                       "saved it somewhere else than your Downloads folder)"))
        self.pick_button.hide()
        self.pick_button.clicked.connect(self.pick_file)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.installed_to = None
        self.watch_timer = QTimer(self)
        self.watch_timer.setInterval(1000)
        self.watch_timer.timeout.connect(self.check_downloads)
        self.watch_before, self.watch_sizes, self.watch_started = {}, {}, 0.0
        kind, value = source
        self.source_url = value if kind == "url" else None
        self.browser_button.clicked.connect(lambda: open_private(self.source_url))
        if auto:
            self.target_row.hide()          # shown only when the folder needs the user
        self.start(kind, value)

    def start(self, kind, value):
        self.status.setText(tr("Downloading…") if kind == "url" else tr("Unpacking…"))
        bridge().run(lambda: self.prepare(kind, value), self.prepared)

    def prepare(self, kind, value):
        """Worker thread: get the files into a fresh work folder and find the saves in it."""
        try:
            return self.fetch_files(kind, value)
        finally:
            if not self.is_open and self.workdir:        # closed meanwhile: done() has already tidied up
                shutil.rmtree(self.workdir, ignore_errors=True)

    def fetch_files(self, kind, value):
        if self.workdir and self.workdir.is_dir():          # a second try (the browser route): drop the first
            shutil.rmtree(self.workdir, ignore_errors=True)
        (CACHE_DIR / "saves").mkdir(parents=True, exist_ok=True)
        # its own folder every time: two tries in the same second must not share (and delete) one
        work = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=CACHE_DIR / "saves"))
        self.workdir = work

        def progress(text):
            bridge().post(lambda: alive(self) and self.status.setText(text))
        if kind == "folder":
            root = Path(value)
        else:
            archive = Path(value) if kind == "file" else sv.download(value, work, progress)
            progress(tr("Unpacking…"))
            root = sv.unpack(archive, work / "unpacked")
        self.unpack_root = root
        files = sv.find_save_files(root)
        located = []
        if files:
            try:
                located = savepaths.locate(self.entry, self.appdata, progress)
            except Exception as error:      # the folder list is a help: never lose the found files over it
                note_error(error)
        return files, located

    # -- the browser route: watch Downloads for the save the user gets there --

    def wait_for_browser(self, reason):
        open_private(self.source_url)
        self.watch_before = sv.snapshot(self.downloads)
        self.watch_sizes = {}
        self.watch_started = time.monotonic()
        self.watch_timer.start()
        self.browser_button.setText(tr("Open the page again"))
        self.browser_button.show()
        self.pick_button.show()
        self.status.setText(tr("{reason}\nThe page is open in your browser: download the save there. Waiting "
                               "for it in {short_path}… Chira goes on by itself when it arrives."
                            ).format(reason=reason, short_path=short_path(self.downloads)))

    def check_downloads(self):
        if not alive(self):
            return
        if time.monotonic() - self.watch_started > self.WATCH_LIMIT:
            self.watch_timer.stop()
            self.status.setText(tr("Stopped waiting for the download (30 minutes). Use Pick the file myself… once "
                                   "you have it."))
            return
        for path in sv.new_archives(self.downloads, self.watch_before):
            try:
                size = path.stat().st_size
            except OSError:                              # the browser renamed or removed it just now
                continue
            if self.watch_sizes.get(path) == size:      # the same size a second later: the download is done
                self.take_file(path)
                return
            self.watch_sizes[path] = size
            break                                       # only the newest one is followed

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Downloaded save"), str(self.downloads),
                                              (tr("Archives") + " (*.zip *.7z *.rar);;" + tr("All files") + " (*)"))
        if path:
            self.take_file(Path(path))

    def take_file(self, path):
        self.watch_timer.stop()
        self.pick_button.hide()
        self.browser_button.hide()
        self.source_name = Path(path).name
        self.status.setText(tr("Got {source_name}. Unpacking…").format(source_name=self.source_name))
        self.start("file", str(path))

    # -- the files are here: where do they go --

    def prepared(self, result):
        if not alive(self):
            return
        if isinstance(result, sv.NeedsBrowser):
            if self.auto and self.source_url:
                self.wait_for_browser(str(result))
                return
            self.status.setText(tr("{result}\nOpen the page, download the file there, then use Install save → "
                                   "From a downloaded file."
                                ).format(result=result))
            self.browser_button.setVisible(bool(self.source_url))
            return
        if isinstance(result, Exception):
            if self.auto and self.source_url and not self.watch_timer.isActive() and not self.watch_started:
                self.wait_for_browser(tr("Chira couldn't download it by itself ({result}).").format(result=result))
                return
            self.status.setText(tr("Could not get the save: {result}").format(result=result))
            self.pick_button.setVisible(self.auto)
            self.browser_button.setVisible(bool(self.source_url))
            return
        result, located = result
        self.files = result
        if not result:
            self.status.setText(tr("No files found in it."))
            self.pick_button.setVisible(self.auto)
            return
        choices = self.target_list(result, located)
        self.target.blockSignals(True)
        self.target.clear()
        for n, (folder, why) in enumerate(choices):
            if self.prefix_missing(folder):
                mark = tr(" · after the first launch")
            else:
                mark = "" if Path(folder).is_dir() else tr(" · will be made")
            self.target.addItem(f"{self.place(folder)}   ({why}{mark})", str(folder))
            self.target.setItemData(n, str(folder), Qt.ToolTipRole)
        self.target.blockSignals(False)
        engines_found = sorted({label for _, label in result})
        self.found_text = (tr("Found {count} save file(s) ({join}). Suggested folder: {value}. Check where "
                              "they go, then press Install."
                           ).format(count=len(result), join=', '.join(engines_found), value=choices[0][1]))
        unsure = self.unsure(choices, result)
        if unsure:
            self.found_text = tr("Found {count} save file(s), but {unsure}. Pick the folder, then press "
                                 "Install."
                              ).format(count=len(result), unsure=unsure)
        self.status.setText(self.found_text)
        self.show_plan()
        if not self.auto:
            return
        if unsure or not self.go.isEnabled():
            self.target_row.show()          # the user has to look: a prefix not made yet, or no clear folder
            return
        if self.ui.get("save_install_ask", True) and not self.confirm(choices[0]):
            self.target_row.show()
            return
        self.do_install()

    def unsure(self, choices, files):
        """Why the suggested folder can't be trusted without the user (None when it can)."""
        mismatch = sv.engine_mismatch(files, self.entry.get("engine"))
        if mismatch:
            return mismatch
        if choices[0][1] == tr("the game folder"):
            return tr("Chira doesn't know where this game keeps its saves")
        return None

    def confirm(self, choice):
        """The first-time question (until "Don't ask me again"). True = install."""
        folder, why = choice
        n = len(sv.plan(self.files, folder, self.unpack_root))
        box = QMessageBox(self)
        box.setWindowTitle(tr("Install save"))
        box.setIcon(QMessageBox.Question)
        source = " " + tr("from {name}").format(name=self.source_name) if self.source_name else ""
        box.setText(tr("Put {n} save file(s){source} into\n{place}?"
                    ).format(n=n, source=source, place=self.place(folder)))
        box.setInformativeText(tr("Found by: {why}.\nFiles already there are backed up first; Undo puts them "
                                  "back.").format(why=why))
        install = yes_no_buttons(box, tr("Install"), tr("Change folder"))
        never = QCheckBox(tr("Don't ask me again (Settings → Library turns it back on)"))
        box.setCheckBox(never)
        box.exec()
        if box.clickedButton() is not install:
            return False
        if never.isChecked():
            self.ui["save_install_ask"] = False
            if self.save_ui:
                self.save_ui()
        return True

    def place(self, folder):
        """A folder as people know it: "Prefix › AppData/LocalLow/IronGate/Valheim" inside the game's prefix (the
        long prefix path is in the tooltip), else the short path."""
        if self.appdata:
            home = Path(self.appdata).parent
            try:
                return tr("Prefix › ") + str(Path(folder).relative_to(home))
            except ValueError:
                pass
        return short_path(folder)

    def prefix_missing(self, folder):
        """True when folder lies in this game's Wine prefix and the prefix isn't made yet (first launch)."""
        if not self.appdata:
            return False
        appdata = Path(self.appdata)
        users = appdata.parent.parent
        try:
            Path(folder).relative_to(users.parent.parent)          # .../pfx: inside the prefix
        except ValueError:
            return False
        return not users.is_dir()

    def target_list(self, files, located):
        """Folders for the dropdown, best first: the folder these save files' engine uses when it exists, then
        the located save folders (engine files, Ludusavi manifest, crawl), then the old fixed guesses."""
        choices = []

        def add(folder, why):
            folder = Path(folder).resolve() if Path(folder).exists() else Path(folder)
            if folder not in [c[0] for c in choices]:
                choices.append((folder, why))
        by_pattern = sv.suggest_target(files, self.exe, self.appdata)
        known = any(label not in (sv.ANY, "other") for _, label in files)
        if known and by_pattern.is_dir() and by_pattern.resolve() != self.exe.parent.resolve():
            add(by_pattern, tr("where this engine keeps saves"))
        for folder, why, _ in located:
            add(folder, why)
        for folder, why in sv.target_choices(self.exe, self.appdata):
            add(folder, why)
        if not choices:
            add(by_pattern, tr("suggested for these files"))
        return choices

    def pick_other(self):
        path = QFileDialog.getExistingDirectory(self, tr("Put the saves in"), str(self.exe.parent))
        if path:
            self.target.addItem(tr("{path}   (chosen)").format(path=short_path(path)), path)
            self.target.setCurrentIndex(self.target.count() - 1)

    def show_plan(self, *_):
        self.list.clear()
        folder = self.target.currentData()
        if not folder or not self.files:
            return
        for src, dest, exists in sv.plan(self.files, folder, self.unpack_root):
            shown = str(dest.relative_to(folder)) if dest.is_relative_to(folder) else src.name
            self.list.addItem(f"{shown}   —   " + (tr("replaces the existing file (backed up first)") if exists else tr("new file")))
        waiting = self.prefix_missing(folder)
        if waiting:
            self.status.setText(tr("This folder is inside the game's Wine prefix, which is made on the game's "
                                   "first launch. Launch the game once (quit at the title screen), then "
                                   "install the save."))
        elif self.backup is None and self.found_text:
            self.status.setText(self.found_text)
        self.go.setEnabled(self.backup is None and not waiting)

    def do_install(self):
        folder = self.target.currentData()
        items = sv.plan(self.files, folder, self.unpack_root)
        try:
            self.backup = sv.install(items, DATA_DIR / "save-backups", self.entry["name"])
        except sv.NotRestored as error:
            self.backup = error.backup             # the way back is saved: offer it, and no second install
            self.go.setEnabled(False)
            self.undo_button.setEnabled(True)
            self.status.setText(tr("Copy failed: {error}").format(error=error))
            return
        except OSError as error:
            self.status.setText(tr("Copy failed, nothing was changed: {error}").format(error=error))
            return
        self.go.setEnabled(False)
        self.undo_button.setEnabled(self.backup is not None)
        self.installed_to = folder
        self.folder_button.show()
        replaced = sum(1 for *_, exists in items if exists)
        where = (tr(" {replaced} file(s) it replaced were backed up: Undo puts them back."
                 ).format(replaced=replaced) if replaced
                 else tr(" Undo removes them again."))
        self.status.setText(tr("Installed {count} save file(s) into {place}.{where}"
                            ).format(count=len(items), place=self.place(folder), where=where))

    def do_undo(self):
        try:
            count = sv.undo(self.backup)
        except (OSError, ValueError) as error:
            self.status.setText(tr("Undo failed: {error}").format(error=error))
            return
        self.undo_button.setEnabled(False)
        self.folder_button.hide()
        self.backup = None
        self.go.setEnabled(True)
        self.target_row.show()          # after an undo the user may want another folder
        self.status.setText(tr("Undone: {count} file(s) put back as they were.").format(count=count))

    def done(self, result):
        self.is_open = False
        self.watch_timer.stop()
        if self.workdir and self.workdir.is_dir():
            shutil.rmtree(self.workdir, ignore_errors=True)       # downloads are only kept as long as the dialog
        super().done(result)


# ----------------------------------------------------------
# Folders & tools, first-run setup
# ----------------------------------------------------------

class PathRow(QWidget):
    """A path field with Browse…; kind = "dir" or "file"."""

    def __init__(self, value="", kind="dir", placeholder="", caption=tr("Choose"), filter_=""):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(value)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setClearButtonEnabled(True)
        browse = set_icon(set_role(QPushButton(tr("Browse…")), "secondary"), "folder-open")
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
        self.setWindowTitle(tr("Edit tool button") if tool else tr("Add tool button"))
        self.resize(560, 0)
        box = QVBoxLayout(self)
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        self.path = PathRow(tool.get("path", ""), kind="file", placeholder=tr("Program or .exe"),
                            caption=tr("Tool program"), filter_=(tr("Programs") + " (*.exe *.sh *.py *.AppImage);;" + tr("All files") + " (*)"))
        self.path.edit.textChanged.connect(self.update_state)
        self.name = QLineEdit(tool.get("name", ""))
        self.name.setPlaceholderText(tr("Button name (empty = the program's name)"))
        self.args = QLineEdit(tool.get("args", ""))
        self.args.setPlaceholderText(tr("optional · {game} = game .exe, {dir} = its folder"))
        self.where = QComboBox()
        self.where.addItem(tr("The selected game's prefix (to hook the game)"), "game")
        self.where.addItem(tr("The shared prefix (a standalone tool)"), "shared")
        self.where.addItem(tr("A fixed prefix folder (the tool keeps its settings there)"), "custom")
        self.where.setCurrentIndex(max(0, self.where.findData(tool.get("prefix", "game"))))
        self.where.currentIndexChanged.connect(self.update_state)
        self.prefix_dir = PathRow(tool.get("prefix_dir", ""), caption=tr("Prefix folder (the one containing pfx/)"),
                                  placeholder=tr("folder with pfx/ · also used for the game with \"Launch with\""))
        self.patched = QLineEdit(tool.get("patched_file", ""))
        self.patched.setPlaceholderText(tr("optional · file in the game folder once the tool has patched it, "
                                           "e.g. injectPath"))
        self.game_exe = QLineEdit(tool.get("game_exe", ""))
        self.game_exe.setPlaceholderText(tr("optional · file in the game folder to start instead, e.g. "
                                            "MTool_Game.exe"))
        self.dlls = QLineEdit(tool.get("dll_overrides", ""))
        self.dlls.setPlaceholderText(tr("optional · e.g. winmm=n,b;version=n,b"))
        self.delay = QSpinBox()
        self.delay.setRange(0, 60)
        self.delay.setSuffix(" s")
        self.delay.setValue(int(tool.get("delay", 5)))
        self.delay.setToolTip(tr("\"Launch with this tool\" starts the tool first, then the game after this wait"))
        for r, (label, w) in enumerate(((tr("Program"), self.path), (tr("Button name"), self.name),
                                        (tr("Arguments"), self.args), (tr("Run .exe in"), self.where),
                                        (tr("Fixed prefix"), self.prefix_dir), (tr("Game after tool"), self.delay),
                                        (tr("Start this exe"), self.game_exe), (tr("DLL overrides"), self.dlls),
                                        (tr("Patched when"), self.patched))):
            grid.addWidget(QLabel(label), r, 0)
            grid.addWidget(w, r, 1)
        box.addLayout(grid)
        hint = set_role(QLabel(tr("A Windows .exe runs with the selected game's Proton, in the prefix chosen "
                                  "above. Linux programs (.sh, .py, AppImage) run directly; the prefix choice "
                                  "doesn't apply to them.\n\"Launch with <tool>\" (game page ⋮ menu, "
                                  "right-click in the library) starts the tool and then the game in the same "
                                  "prefix, so a tool that hooks running games (MTool, Textractor…) finds it. "
                                  "MTool: its Start Game patches the game folder once; the launcher then "
                                  "starts MTool_Game.exe with the DLL overrides, as MTool's own "
                                  "StartWithTool.bat does. {tooldir} = the tool's folder.")), "hint")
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
        self.prefix_dir.setEnabled(self.where.isEnabled() and self.where.currentData() == "custom")
        if path and not (self.args.text() or self.game_exe.text() or self.dlls.text()):
            d = core.tool_defaults(path)             # MTool: its own game exe, DLL overrides and folder argument
            self.args.setText(d.get("args", ""))
            self.game_exe.setText(d.get("game_exe", ""))
            self.dlls.setText(d.get("dll_overrides", ""))
            self.patched.setText(d.get("patched_file", ""))
        self.name.setPlaceholderText(Path(path).stem if path else tr("Button name (empty = the program's name)"))

    def values(self):
        return core.clean_tool({"name": self.name.text(), "path": self.path.text(),
                                "args": self.args.text(), "prefix": self.where.currentData(),
                                "delay": self.delay.value(), "game_exe": self.game_exe.text(),
                                "dll_overrides": self.dlls.text(), "prefix_dir": self.prefix_dir.text(),
                                "patched_file": self.patched.text()})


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
        add = set_icon(set_role(QPushButton(tr("Add…")), "secondary"), "folder-plus")
        add.clicked.connect(self.add)
        remove = set_icon(set_role(QPushButton(tr("Remove")), "secondary"), "minus")
        remove.clicked.connect(lambda: self.list.takeItem(self.list.currentRow()))
        side.addWidget(add)
        side.addWidget(remove)
        side.addStretch(1)
        box.addWidget(self.list, 1)
        box.addLayout(side)

    def add(self):
        path = QFileDialog.getExistingDirectory(self, tr("Folder with games"), str(HOME))
        if path and path not in self.values():
            self.list.addItem(path)

    def values(self):
        return [self.list.item(i).text() for i in range(self.list.count())]


class FoldersDialog(QDialog):
    """Settings → Folders & tools: everything the launcher would otherwise have to guess."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(tr("Folders & tools"))
        self.resize(640, 0)
        d = P.data
        grid = QGridLayout(self)
        grid.setColumnStretch(1, 1)
        self.games = GamesDirsBox(d["games_dirs"])
        self.shared = PathRow(d["shared_prefix"], caption=tr("Shared prefix folder (the one that holds pfx/)"))
        self.prefixes = PathRow(d["prefix_dir"], caption=tr("Folder for per-game prefixes"))
        self.unity = PathRow(d["unity_tools_dir"], caption=tr("Unity Translator packages folder"))
        self.openvr = PathRow(d["openvr_runtime"], placeholder=tr("optional · an OpenVR runtime folder "
                                 "(xrizer, OpenComposite)"), caption=tr("OpenVR runtime folder"))
        self.openxr = PathRow(d["openxr_runtime_json"], "file", tr("optional · an OpenXR runtime .json "
                                 "(e.g. a WiVRn build)"), tr("OpenXR runtime"), (tr("OpenXR runtime") + " (*.json)"))
        rows = [(tr("Games folders"), self.games, tr("Scanned for games; the first folder below them is the "
                    "library group (e.g. dated folders).")),
                (tr("Shared prefix"), self.shared, tr("The Wine prefix games share when set to Shared.")),
                (tr("Prefixes folder"), self.prefixes, tr("Per-game prefixes and your named prefixes.")),
                (tr("Unity packages"), self.unity, tr("BepInEx / XUnity for Tools → Unity Translator "
                    "(downloaded here when missing).")),
                (tr("OpenVR runtime"), self.openvr, tr("Adds the VR mode \"OpenVR game via …\" (VR_OVERRIDE).")),
                (tr("OpenXR runtime"), self.openxr, tr("Adds the VR modes \"OpenXR game via …\" (XR_RUNTIME_JSON)."))]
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
        note = set_role(QLabel(tr("Changing a prefix folder does not move existing prefixes: games keep the "
                                  "prefix they were set to.")), "muted")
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
    """First start: language, look, games folders, Proton, prefixes, adult sites + private window, Ask AI. One page each."""


    def __init__(self, parent, protons):
        super().__init__(parent)
        self.setWindowTitle(tr("Welcome — setup"))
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

        # 1. language: another one than the window is in needs a restart, so it comes first
        self.restart_for = None
        v = page(tr("Choose your language"), None)
        self.languages = QListWidget()
        for code in i18n.available():
            item = QListWidgetItem(i18n.label(code))
            item.setData(Qt.UserRole, code)
            self.languages.addItem(item)
            if code == i18n.shown or not self.languages.currentItem():
                self.languages.setCurrentItem(item)
        v.addWidget(self.languages, 1)
        self.resumed = bool(getattr(parent, "profiles", {}).get("ui", {}).pop("setup_resume", False))
        self.language_note = QLabel()
        self.language_note.setWordWrap(True)
        set_role(self.language_note, "message")
        v.addWidget(self.language_note)

        # 2. look: a preset theme, previewed live on the launcher behind this window
        self.launcher = parent
        self.original_theme = dict(getattr(parent, "theme_cfg", {}) or {})
        v = page(tr("Pick a look"), tr("Choose how the launcher looks. You can change every colour later: "
                    "Settings → Theme."))
        self.look_group = QButtonGroup(self)
        self.looks = {}
        if P.data.get("setup_done"):      # "Run setup again": keeping the current look is the safe default
            keep = QRadioButton(tr("Keep my current look"))
            keep.setChecked(True)
            self.look_group.addButton(keep)
            self.looks[keep] = None
            keep.toggled.connect(lambda on: on and self.preview_look(None))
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

        # 3. games folders
        v = page(tr("Where are your games?"), tr("Pick the folders that hold your Windows games. The library can "
                    "scan them now; you can always add single games later (Browse…, or drop an .exe)."))
        suggested = [str(p) for p in (HOME / "Games",) if p.is_dir()]
        self.games = GamesDirsBox(P.data["games_dirs"] or suggested)
        v.addWidget(self.games)
        self.scan = QCheckBox(tr("Scan these folders for games when I finish"))
        self.scan.setChecked(True)
        v.addWidget(self.scan)
        v.addStretch(1)

        # 4. Proton
        v = page("Proton", None)
        self.proton_label = QLabel()
        self.proton_label.setWordWrap(True)
        v.addWidget(self.proton_label)
        self.proton_button = set_icon(set_role(QPushButton(tr("Download Proton…")), "download"), "download")
        self.proton_button.clicked.connect(self.download_proton)
        v.addWidget(self.proton_button, 0, Qt.AlignLeft)
        self.show_protons(protons)
        v.addStretch(1)

        # 5. prefixes
        v = page(tr("Wine prefixes"), tr("A prefix is the Windows folder (C: drive, registry, saves) a game runs in."))
        self.shared_mode = QRadioButton(tr("One shared prefix for all new games (fast, saves in one place)"))
        self.auto_mode = QRadioButton(tr("A separate prefix for each new game (safer: games can't break each "
                                         "other)"))
        self.shared_mode.setChecked(True)
        v.addWidget(self.shared_mode)
        v.addWidget(self.auto_mode)
        v.addSpacing(8)
        v.addWidget(QLabel(tr("Prefixes are kept in:")))
        self.prefix_dir = PathRow(P.data["prefix_dir"], caption=tr("Folder for prefixes"))
        v.addWidget(self.prefix_dir)
        v.addStretch(1)

        # 6. adult sites + browser
        v = page(tr("Covers, names and web searches"), tr("The library finds covers, names and tags for your games "
                    "on the web, using safe-for-work sites. Adult sites know many Japanese doujin and 18+ games, "
                    "but show adult covers and tags."))
        self.nsfw = QCheckBox(tr("Also use adult (18+) sites"))
        v.addWidget(self.nsfw)
        self.private = QCheckBox(tr("Open web pages in a private (incognito) window"))
        self.private.setChecked(True)
        v.addWidget(self.private)
        v.addStretch(1)

        # 7. Ask AI (optional)
        v = page(tr("Ask AI (optional)"), tr("When a game won't start, the Diagnose window can ask an AI helper to "
                    "look up the error on the web and explain what to try. It uses opencode, a free, open-source "
                    "program: no account, installed only for this launcher."))
        self.opencode = ocsetup.find()
        self.ai = QCheckBox(tr("Set up Ask AI when I finish (downloads about 120 MB)"))
        if self.opencode:
            self.ai.setChecked(False)
            self.ai.hide()
            ok = set_role(QLabel(tr("✓ Ask AI is ready: opencode found at {short_path}."
                                 ).format(short_path=short_path(self.opencode))),
                          "status", kind="ok")
            ok.setWordWrap(True)
            v.addWidget(ok)
        else:
            v.addWidget(self.ai)
            v.addWidget(set_role(QLabel(tr("You can also turn it on later: Diagnose → Ask AI.")), "muted"))
        v.addStretch(1)
        v.addWidget(set_role(QLabel(tr("All of this can be changed later on the Settings tab.")), "muted"))

        row = QHBoxLayout()
        self.step = set_role(QLabel(), "muted")
        self.back = set_role(QPushButton(tr("Back")), "secondary")
        self.next = set_role(QPushButton(tr("Next")), "primary")
        self.back.clicked.connect(lambda: self.go(-1))
        self.next.clicked.connect(lambda: self.go(1))
        row.addWidget(self.step, 1)
        row.addWidget(self.back)
        row.addWidget(self.next)
        box.addLayout(row)
        self.languages.currentItemChanged.connect(lambda *_: self.go(0))
        self.go(0)
        checked = self.look_group.checkedButton()
        if checked is not None and self.looks.get(checked):
            self.preview_look(self.looks[checked])

    def show_protons(self, protons):
        if protons:
            names = ", ".join(list(protons)[:8]) + ("…" if len(protons) > 8 else "")
            self.proton_label.setText(
                tr("Found {count} Proton version{s}: {names}.\n\nNew games use the newest GE-Proton (or the "
                   "newest Proton) by default; each game can pick another one on the Game tab."
                ).format(count=len(protons), s='s' * (len(protons) > 1), names=names))
            self.proton_button.setText(tr("Download another Proton…"))
            set_role(self.proton_button, "secondary")
        else:
            # STEAM_DIR is the Steam that is installed (native or Flatpak), so the folder is the one we read
            set_role(self.proton_button, "download")
            self.proton_button.setText(tr("Download Proton…"))
            self.proton_label.setText(
                tr("No Proton found. Games can still run with System Wine if it is installed, but most games "
                   "work better with GE-Proton or UMU-Proton: download one here (about 500 MB), or unpack a "
                   "build yourself into {short_path}/ and restart the launcher."
                ).format(short_path=short_path(STEAM_DIR / 'compatibilitytools.d')))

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
            self.proton_label.setText(tr("✓ Installed {name}.\n\n").format(name=name) + self.proton_label.text())

    def preview_look(self, preset_id):
        """Show the chosen preset on the launcher behind the wizard (undone if the wizard is closed)."""
        if hasattr(self.launcher, "apply_theme"):
            self.launcher.apply_theme({**self.original_theme,
                                       **(theme.preset_theme(preset_id) if preset_id else {})})

    def look_id(self):
        """The chosen preset id, or None to keep the current look."""
        return self.looks.get(self.look_group.checkedButton())

    def go(self, delta):
        picked = self.languages.currentItem()
        other = picked is not None and picked.data(Qt.UserRole) != i18n.shown
        if delta > 0 and self.pages.currentIndex() == 0 and other:
            self.restart_for = picked.data(Qt.UserRole)
            self.reject()
            return
        i = self.pages.currentIndex() + delta
        if i >= self.pages.count():
            self.accept()
            return
        self.pages.setCurrentIndex(max(i, 0))
        last = self.pages.currentIndex() == self.pages.count() - 1
        self.next.setText(tr("Finish") if last else tr("Next"))
        if self.pages.currentIndex() == 0:
            if other:
                self.next.setText(tr("Restart and continue"))
                self.language_note.setText(tr("Chira will restart to change the language, and setup will continue "
                                              "after the restart."))
            elif self.resumed:
                self.language_note.setText(tr("Chira restarted in this language. If it’s not the one you wanted, "
                                              "pick again. Otherwise press Next."))
            self.language_note.setVisible(other or self.resumed)
        self.back.setEnabled(self.pages.currentIndex() > 0)
        self.step.setText(tr("Step {value} of {count}"
                          ).format(value=self.pages.currentIndex() + 1, count=self.pages.count()))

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
