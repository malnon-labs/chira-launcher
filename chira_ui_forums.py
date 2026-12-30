"""The guides and fixes window (Steam guides, PCGamingWiki, a game's thread on a forum) and the forum logins."""
import html

from PySide6.QtCore import QStandardPaths, QUrl
from PySide6.QtWidgets import QSplitter

import chira_forums as forums
import chira_guides as guides
from chira_i18n import tr
from chira_common import *  # noqa: F401,F403
from chira_dialogs import *  # noqa: F401,F403
from chira_dialogs import SaveInstallDialog, SearchDialog, fit_to_screen
from chira_icons import set_icon


def forum_error(error):
    """What to tell the user when a forum didn't answer as hoped."""
    if isinstance(error, forums.LoginNeeded):
        return tr("{name} wants a login for this. Add it with Forum logins…; if there is one, its cookies have probably "
                  "expired: export them again.").format(name=error)
    if isinstance(error, guides.NoAnswer):
        return str(error) + "\n\n" + tr("Open in browser") + " ↗"
    return tr("The site could not be read: {error}").format(error=error)


class ForumLoginsDialog(QDialog):
    """Settings → Library & web → Forum logins."""

    def __init__(self, parent):
        super().__init__(parent)
        self.is_open = True
        self.setWindowTitle(tr("Forum logins"))
        box = QVBoxLayout(self)
        info = QLabel(tr("Some forums show searches and files only to members. Log in to the forum in your browser, export its "
                         "cookies with an add-on such as “Get cookies.txt LOCALLY”, and add that file here."))
        info.setWordWrap(True)
        box.addWidget(info)
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        self.rows, self.tests = {}, {}         # tests: {forum: number}, so an old answer never counts
        for n, forum in enumerate(forums.FORUMS):
            state = set_role(QLabel(), "muted")
            test = set_role(QPushButton(tr("Test")), "secondary")
            test.clicked.connect(lambda _=False, forum=forum: self.test(forum))
            remove = set_role(QPushButton(tr("Remove")), "secondary")
            remove.clicked.connect(lambda _=False, forum=forum: self.remove(forum))
            for column, widget in enumerate((QLabel(forum.name), state, test, remove)):
                grid.addWidget(widget, n, column)
            self.rows[forum] = (state, test, remove)
        box.addLayout(grid)
        self.status = set_role(QLabel(), "muted")
        self.status.setTextFormat(Qt.PlainText)          # holds titles from websites
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        note = set_role(QLabel(tr("A cookies file works like your password: anyone who has it can use your account. Chira keeps its "
                                  "own copy in its settings folder and sends it only to that forum. Delete the exported file "
                                  "afterwards. Use this within the forum's rules: Chira only asks it something when you press "
                                  "a button, plus the cover search for new games on F95zone.")), "hint")
        note.setWordWrap(True)
        box.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        add = set_role(buttons.addButton(tr("Add cookies file…"), QDialogButtonBox.ActionRole), "primary")
        add.clicked.connect(self.add)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.resize(620, self.sizeHint().height())
        fit_to_screen(self)
        self.show_state()

    def show_state(self):
        for forum, (state, test, remove) in self.rows.items():
            have = forums.has_login(forum)
            state.setText(tr("Login added") if have else tr("No login"))
            test.setEnabled(have)
            remove.setEnabled(have)

    def add(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Exported cookies"), str(HOME / "Downloads"),
                                              tr("Cookies") + " (*.txt *.json);;" + tr("All files") + " (*)")
        if path:
            self.add_file(path)

    def add_file(self, path):
        try:
            if os.path.getsize(path) > 5_000_000:
                raise OSError(tr("the file is too big"))
            found = forums.add_logins(Path(path).read_text(encoding="utf-8", errors="replace"))
        except OSError as error:
            self.status.setText(tr("The file could not be read: {error}").format(error=error))
            return
        self.show_state()
        if not found:
            self.status.setText(tr("No login for {names} in that file. Export the cookies while you are logged in.").format(
                names=" / ".join(f.name for f in forums.FORUMS)))
        for forum in found:
            self.test(forum)

    def test(self, forum):
        state = self.rows[forum][0]
        state.setText(tr("Checking…"))
        mine = self.tests[forum] = self.tests.get(forum, 0) + 1

        def work():
            try:
                return forums.logged_in(forum)
            except Exception as error:
                return error

        def done(result):
            if not alive(self) or mine != self.tests[forum]:
                return
            if isinstance(result, Exception) and not isinstance(result, forums.LoginNeeded):
                state.setText(tr("Could not be checked: {error}").format(error=result))
            else:
                state.setText(tr("Logged in") if result is True else tr("Not logged in: export the cookies again"))
        bridge().run(work, done)

    def remove(self, forum):
        forums.remove_login(forum)
        self.tests[forum] = self.tests.get(forum, 0) + 1
        self.show_state()
        self.status.setText(tr("Login for {name} removed").format(name=forum.name))

    def done(self, result):
        self.is_open = False
        super().done(result)


class ForumDialog(SearchDialog):
    """What a site has about a game, by topic, on the left; the chosen post, guide or section and its files on the right."""

    def __init__(self, parent, entry, appdata=None, kind="saves", ui=None, save_ui=None, forum=False):
        """forum: start on a forum, whatever site was used last."""
        super().__init__(parent)
        self.entry, self.appdata, self.kind = entry, appdata, kind
        self.ui, self.save_ui = ui if ui is not None else {}, save_ui or (lambda: None)
        self.is_open = True
        self.generation = 0              # a newer search or thread makes older answers stale
        self.reading = 0
        self.guess = None
        self.setWindowTitle(tr("Guides and fixes — {name}").format(name=entry["name"]))
        self.resize(900, 600)
        box = QVBoxLayout(self)

        self.forum_box = QComboBox()
        for site in (*(forums.FORUMS if covers.NSFW else ()), *guides.SITES):      # both forums are adult sites
            self.forum_box.addItem(site.name, site)
        last = self.forum_box.findText(self.ui.get("forum", ""))
        self.forum_box.setCurrentIndex(max(last, 0))
        if forum and self.forum not in forums.FORUMS:
            self.forum_box.setCurrentIndex(0)
        self.query = QLineEdit(entry.get("site_name") or entry["name"])
        self.query.setToolTip(tr("The game's name as the site writes it (mostly English)"))
        self.looked_for = self.query.text().strip()
        self.query.returnPressed.connect(self.find_threads)
        find = set_icon(set_role(QPushButton(tr("Find game")), "secondary"), "search")
        find.clicked.connect(self.find_threads)
        self.find_row = QWidget()                # only while the right game is still to be found
        row = QHBoxLayout(self.find_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.query, 1)
        row.addWidget(find)
        self.find_row.hide()
        self.thread_box = QComboBox()
        self.thread_box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.wrong_game = set_role(QPushButton(tr("Wrong game?")), "quiet")
        self.wrong_game.setToolTip(tr("Search for the game by another name"))
        self.wrong_game.clicked.connect(self.toggle_find)

        row = QHBoxLayout()
        self.kind_box = QComboBox()
        for key, label, _query, _pattern in forums.KINDS:
            self.kind_box.addItem(tr(label), key)
        self.kind_box.setCurrentIndex(max(self.kind_box.findData(kind), 0))
        self.words = QLineEdit()
        self.words.setPlaceholderText(tr("Or your own words"))
        self.words.setClearButtonEnabled(True)
        self.words.returnPressed.connect(self.search_thread)
        self.newest = QCheckBox(tr("Newest first"))
        look = set_icon(set_role(QPushButton(tr("Search")), "primary"), "search")
        look.clicked.connect(self.search_thread)
        row.addWidget(self.forum_box)
        row.addWidget(self.kind_box)
        row.addWidget(self.words, 1)
        row.addWidget(self.newest)
        row.addWidget(look)
        box.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(self.thread_box, 1)
        row.addWidget(self.wrong_game)
        box.addLayout(row)
        box.addWidget(self.find_row)

        self.status = set_role(QLabel(), "muted")
        self.status.setTextFormat(Qt.PlainText)          # holds titles from websites
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        split = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        right = QWidget()
        side = QVBoxLayout(right)
        side.setContentsMargins(0, 0, 0, 0)
        self.post_view = QuietBrowser()
        self.post_view.setOpenLinks(False)
        self.post_view.anchorClicked.connect(lambda url: self.open_page(url.toString()))
        self.files = QComboBox()
        self.files.currentIndexChanged.connect(self.show_action)
        self.get_button = set_role(QPushButton(tr("Get this save")), "primary")
        self.get_button.clicked.connect(self.get_file)
        self.files_row = QWidget()               # shown when there are files
        files_row = QHBoxLayout(self.files_row)
        files_row.setContentsMargins(0, 0, 0, 0)
        files_row.addWidget(self.files, 1)
        files_row.addWidget(self.get_button)
        side.addWidget(self.post_view, 1)
        side.addWidget(self.files_row)
        split.addWidget(self.list)
        split.addWidget(right)
        split.setSizes([380, 500])
        split.setChildrenCollapsible(False)
        box.addWidget(split, 1)

        row = QHBoxLayout()
        self.normal = QCheckBox(tr("Open links in my normal browser window"))
        self.normal.setToolTip(tr("A private window does not know your forum login, so links and files may be missing there"))
        self.normal.setChecked(bool(self.ui.get("forum_normal_browser", False)))
        self.normal.toggled.connect(self.keep_normal)
        self.normal.setVisible(PRIVATE_BROWSER[0])
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self.open_button = buttons.addButton(tr("Open in browser"), QDialogButtonBox.ActionRole)
        self.open_button.clicked.connect(self.open_current)
        self.logins_button = buttons.addButton(tr("Forum logins…"), QDialogButtonBox.ActionRole)
        self.logins_button.clicked.connect(self.logins)
        buttons.rejected.connect(self.reject)
        row.addWidget(self.normal)
        row.addWidget(buttons, 1)
        box.addLayout(row)

        self.show_files([])
        self.forum_box.currentIndexChanged.connect(self.forum_changed)
        self.thread_box.currentIndexChanged.connect(self.thread_changed)
        self.thread_box.activated.connect(lambda *_: self.guess and self.thread_changed())       # the same one, picked again
        self.kind_box.currentIndexChanged.connect(self.kind_changed)
        self.newest.toggled.connect(lambda *_: self.find_posts())
        self.list.currentItemChanged.connect(lambda item, *_: self.read(item))
        fit_to_screen(self)
        self.start()

    # -- helpers --

    @property
    def forum(self):
        return self.forum_box.currentData()

    @property
    def reader(self):
        """The module that reads the chosen site."""
        return guides if self.forum in guides.SITES else forums

    def run(self, work, done, text):
        """work() in a thread, done(result) here unless a newer request was made; errors become the status line."""
        self.generation += 1
        mine = self.generation
        self.status.setText(text)

        def safely():
            try:
                return forums.while_open(lambda: self.is_open and mine == self.generation, work)
            except Exception as error:
                if not isinstance(error, (forums.LoginNeeded, forums.Stopped)):
                    note_error(error)
                return error

        def finished(result):
            if not alive(self) or mine != self.generation:
                return
            if isinstance(result, Exception):
                self.status.setText(forum_error(result))
            else:
                done(result)
        bridge().run(safely, finished)

    def open_page(self, url):
        if not url.startswith(("http://", "https://")):
            return
        if self.normal.isChecked():
            QDesktopServices.openUrl(QUrl(url))
        else:
            open_private(url)

    def keep_normal(self, on):
        self.ui["forum_normal_browser"] = on
        self.save_ui()

    # -- the thread --

    def start(self):
        """The thread used last for this game, else the one its cover came from, else a search."""
        kept = (self.entry.get("forum_threads") or {}).get(self.forum.name)
        page = (self.entry.get("cover_page") or {}).get("link") or ""
        self.logins_button.setVisible(self.reader is forums)
        self.newest.setVisible(self.forum != guides.WIKI)
        if self.reader is guides:
            kept = kept or guides.known(self.forum, self.entry)
        elif not kept and not self.entry.get("cover_guess") and forums.forum_of(page) == self.forum and forums.thread_id(page):
            kept = {"id": forums.thread_id(page), "url": page, "title": self.entry.get("site_name") or self.entry["name"]}
        if kept and kept.get("id"):
            self.show_threads([{"labels": [], "exact": True, **kept}])
        else:
            self.find_threads()

    def toggle_find(self):
        self.find_row.setVisible(self.find_row.isHidden())
        if not self.find_row.isHidden():
            self.query.setFocus()
            self.query.selectAll()

    def forum_changed(self, *_):
        self.generation += 1                    # an answer on its way is the other forum's
        self.ui["forum"] = self.forum.name
        self.save_ui()
        self.show_threads([], quiet=True)
        self.start()

    def find_threads(self):
        words = self.looked_for = self.query.text().strip()
        if not words:
            return
        forum = self.forum
        pages = [] if self.entry.get("cover_guess") else [self.entry.get("cover_page"), self.entry.get("about")]
        names = [n for n in (self.entry.get("site_name"), self.entry.get("name"), self.entry.get("name_romaji"),
                             *((page or {}).get("title") for page in pages)) if n]          # what other sites call it
        reader = self.reader
        self.run(lambda: reader.find_threads(forum, words, names), self.show_threads,
                 tr("Looking for the game on {name}…").format(name=forum.name))

    def show_threads(self, threads, quiet=False):
        self.thread_box.blockSignals(True)
        self.thread_box.clear()
        for thread in threads:
            labels = f"   ({', '.join(thread['labels'])})" if thread["labels"] else ""
            self.thread_box.addItem(thread["title"] + labels, thread)
        self.thread_box.blockSignals(False)
        self.guess = None                       # the thread opened though its name is not quite the game's
        self.list.clear()
        self.show_post(None)
        if quiet:
            self.find_row.hide()
            return
        self.find_row.setVisible(not threads or not (threads[0]["exact"] or threads[0].get("close")))
        if not threads:
            self.status.setText(tr("The game was not found. Try its English name, or a shorter one."))
        elif threads[0]["exact"]:
            self.find_posts()
        elif threads[0].get("close"):
            self.guess = threads[0]["id"]
            self.find_posts()
        else:
            self.guess = threads[0]["id"]
            self.status.setText(tr("Nothing has exactly this name: choose the right one above, then press Search."))

    def thread_changed(self, *_):
        if self.thread_box.currentData():
            self.guess = None                   # the user's own choice
            self.find_posts()

    def search_thread(self):
        """Search was pressed: the thread shown above is the user's choice. None yet, or another name typed: the game is looked for."""
        typed = not self.find_row.isHidden() and self.query.text().strip() != self.looked_for
        if typed or not self.thread_box.currentData():
            self.find_threads()
            return
        self.guess = None
        self.find_posts()

    def keep_thread(self, forum, thread):
        kept = {k: thread[k] for k in ("id", "url", "title")}
        if (self.entry.get("forum_threads") or {}).get(forum.name) != kept:
            self.entry.setdefault("forum_threads", {})[forum.name] = kept
            library = getattr(self.parent(), "library", None)
            if library is not None:
                library.save()

    # -- its posts --

    def kind_changed(self, *_):
        self.words.clear()
        self.find_posts()

    def find_posts(self):
        thread = self.thread_box.currentData()
        if not thread:
            return
        forum, kind, words, newest = self.forum, self.kind_box.currentData(), self.words.text(), self.newest.isChecked()

        def done(posts):
            if thread["id"] != self.guess:
                self.keep_thread(forum, thread)
            self.show_posts(posts)
            if not posts and reader is forums and not words.strip():
                self.add_post({"id": None, "url": thread["url"], "title": thread["title"], "snippet": "", "date": "",
                               "number": "1", "opening": True})
            if thread["id"] == self.guess:
                self.status.setText(tr("Closest name: {title}").format(title=thread["title"]) + "\n" + self.status.text())
        self.list.clear()
        self.show_post(None)
        reader = self.reader
        self.run(lambda: reader.find_posts(forum, thread["id"], kind, words, newest), done, tr("Searching…"))

    def show_posts(self, posts):
        self.list.clear()
        for post in posts:
            self.add_post(post)
        self.status.setText(tr("{count} found. Click one to read it here.").format(count=len(posts)) if posts else
                            tr("Nothing about this here. Try another topic or your own words."))

    def add_post(self, post):
        head = post.get("title") or f"{post['date']}   #{post['number']}"
        item = QListWidgetItem(f"{head}\n{post['snippet'][:220]}".strip())
        item.setData(Qt.UserRole, post)
        self.list.addItem(item)

    def read(self, item):
        post = item.data(Qt.UserRole) if item is not None else None
        self.show_post(None)
        if post is None:
            return
        self.reading += 1
        mine, forum, reader = self.reading, self.forum, self.reader
        self.post_view.setPlainText(tr("Loading…"))

        def work():
            try:
                return forums.while_open(lambda: self.is_open and mine == self.reading, lambda: reader.read_post(forum, post))
            except Exception as error:
                return error

        def done(result):
            if not alive(self) or mine != self.reading:
                return
            if isinstance(result, Exception):
                self.post_view.setPlainText(forum_error(result))
            else:
                self.show_post(result, post)
        bridge().run(work, done)

    def show_post(self, content, post=None):
        self.reading += content is None              # an answer still on its way belongs to another post
        if content is None:
            self.post_view.clear()
            self.show_files([])
            return
        head = " · ".join(filter(None, (post.get("title"), content["author"], post["date"], post["number"] and "#" + post["number"])))
        self.post_view.setHtml(f"<p><b>{html.escape(head)}</b></p>{content['html']}")
        self.show_files(content["files"])

    def show_files(self, files):
        self.files.clear()
        for name, url in files:
            self.files.addItem(name, url)
            self.files.setItemData(self.files.count() - 1, plain_tip(url), Qt.ToolTipRole)
        if not files:
            self.files.addItem(tr("No files here"))
        self.files.setEnabled(bool(files))
        self.files_row.setVisible(bool(files))
        self.show_action()

    def is_save(self):
        """Is the chosen file one to install as a save? Only from the Saves topic, and an archive or an outside link."""
        name, url = self.files.currentText().lower(), self.files.currentData() or ""
        item = self.list.currentItem()
        if item is not None and item.data(Qt.UserRole).get("opening"):          # the game's own downloads
            return False
        attached = forums.forum_of(url) is not None and not forums.outside_link(url)
        return self.kind_box.currentData() == "saves" and (not attached or name.endswith((".zip", ".7z", ".rar")))

    def show_action(self, *_):
        url = self.files.currentData()
        self.get_button.setEnabled(bool(url))
        if url and not self.is_save():
            outside = forums.forum_of(url) is None or forums.outside_link(url)
            self.get_button.setText(tr("Open link") if outside else tr("Download"))
            self.get_button.setToolTip(tr("Opens in your browser") if outside else tr("Saves the file in your Downloads folder"))
        else:
            self.get_button.setText(tr("Get this save"))
            self.get_button.setToolTip(tr("Download the chosen file and put it where the game keeps its saves. A link to another "
                                          "site opens in your browser: download it there, Chira picks it up from your "
                                          "Downloads folder"))

    def download(self, url):
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or HOME / "Downloads")
        self.get_button.setEnabled(False)
        self.status.setText(tr("Downloading…"))

        def done(result):
            if not alive(self):
                return
            self.show_action()
            self.status.setText(forum_error(result) if isinstance(result, Exception)
                                else tr("Saved: {path}").format(path=short_path(result)))
        bridge().run(lambda: forums.download(url, folder), done)

    def get_file(self):
        url = self.files.currentData()
        if url and not self.is_save():
            if forums.forum_of(url) is None or forums.outside_link(url):
                self.open_page(url)
            else:
                self.download(url)
        elif url:
            dialog = SaveInstallDialog(self, self.entry, ("url", url), self.appdata, auto=True, ui=self.ui,
                                       save_ui=self.save_ui, open_page=self.open_page)
            dialog.exec()
            dialog.deleteLater()

    def open_current(self):
        item, thread = self.list.currentItem(), self.thread_box.currentData()
        if item is not None:
            self.open_page(item.data(Qt.UserRole)["url"])
        elif thread:
            self.open_page(thread["url"])

    def logins(self):
        dialog = ForumLoginsDialog(self)
        dialog.exec()
        dialog.deleteLater()
        if not self.thread_box.currentData():
            self.start()

    def done(self, result):
        self.is_open = False
        super().done(result)
