"""Settings → Help: Check for updates and Report a bug. Nothing here runs unless the user asks."""
from chira_i18n import tr  # noqa: E402
from chira_common import *  # noqa: F401,F403
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit
from chira_icons import set_icon
import chira_update as update

NOTES_FILE = CACHE_DIR / "releases.json"          # the last check's notes, for offline
WHATS_NEW_FILE = DATA_DIR / "whats-new.json"      # an installed update's notes, shown once after the restart


def release_notes(releases):
    """Every release's notes as Markdown, the installed version marked."""
    installed = tr("installed")
    return "\n\n".join(f"## {r['version']} — {r.get('date', '')}"
                        + (f" · {installed}" if r["version"] == APP_VERSION else "")
                        + f"\n\n{r.get('notes', '')}" for r in releases)


class WhatsNewDialog(QDialog):
    """Shown once at the first start after an update from Check for updates: that version's notes."""

    def __init__(self, parent, release):
        super().__init__(parent)
        self.setWindowTitle(tr("What’s new in {version}").format(version=release.get("version", "")))
        self.resize(560, 480)
        box = QVBoxLayout(self)
        box.addWidget(set_role(QLabel(tr("Chira was updated to {version}.").format(
            version=release.get("version", ""))), "title"))
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.notes.setMarkdown(release.get("notes") or tr("This version has no notes."))
        box.addWidget(self.notes, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)


def _buttons(dialog, box, *go):
    row = QHBoxLayout()
    row.addStretch(1)
    close = QPushButton(tr("Close"))
    close.clicked.connect(dialog.reject)
    for button in (close, *go):
        button.setMinimumSize(150, 34)
        row.addWidget(button)
    box.addLayout(row)


class UpdateDialog(QDialog):
    """Ask GitHub for the newest version; download it into the running AppImage's place. .restart_path is set
    when the user wants to restart into it."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(tr("Check for updates"))
        self.setMinimumSize(560, 520)
        self.resize(640, 600)
        self.restart_path = None
        self.cancel_flag = False
        self.is_open = True
        self.action = None
        box = QVBoxLayout(self)
        box.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(14)
        logo = QLabel()
        logo.setPixmap(QApplication.windowIcon().pixmap(56, 56))
        head.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addStretch(1)
        names.addWidget(set_role(QLabel(APP_NAME), "title"))
        how = (tr("installed") if WINDOWS else tr("AppImage")) if update.running_app() else tr("running from source")
        names.addWidget(set_role(QLabel(tr("Version {version} · {how}").format(version=APP_VERSION, how=how)),
                                 "muted"))
        names.addStretch(1)
        head.addLayout(names, 1)
        box.addLayout(head)

        self.state = QLabel(tr("Asking GitHub for the newest version…"))
        self.state.setWordWrap(True)
        set_role(self.state, "message")
        box.addWidget(self.state)
        box.addWidget(set_role(QLabel(tr("What’s new")), "section"))
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        box.addWidget(self.notes, 1)
        self.bar = QProgressBar()
        self.bar.hide()
        box.addWidget(self.bar)
        self.go = set_role(QPushButton(), "download")
        self.go.clicked.connect(lambda: self.action())
        self.go.hide()
        _buttons(self, box, self.go)
        bridge().run(update.releases, self.checked)

    def offer(self, text, icon, action):
        self.action = action
        self.go.setText(text)
        set_icon(self.go, icon)
        self.go.setEnabled(True)
        self.go.show()

    def say(self, text, kind=""):
        set_role(self.state, "message", kind=kind)
        self.state.setText(text)

    def checked(self, releases):
        if not alive(self):
            return
        if isinstance(releases, Exception) or not releases:
            why = releases if isinstance(releases, Exception) else tr("no release is published yet")
            text = tr("Could not check: {release}").format(release=why)
            kept, saved = update.kept_notes(NOTES_FILE)
            if kept:
                self.notes.setMarkdown(release_notes(kept))
                text += "\n" + tr("The notes below are from the last check ({date}).").format(date=saved)
            self.say(text, "error")
            return
        update.keep_notes(releases, NOTES_FILE)
        self.notes.setMarkdown(release_notes(releases))
        release = releases[0]
        if not update.newer(release["version"]):
            self.say(tr("Chira {app_version} is the newest version.").format(app_version=APP_VERSION))
            return
        text = tr("Version {version} is out (you have {app_version})."
               ).format(version=release['version'], app_version=APP_VERSION)
        app = update.running_app()
        if app and release["url"] and release["sha256_url"]:
            self.offer(tr("Download and install"), "download", lambda: self.download(release, app))
        else:
            text += (tr("\nIts files aren't all there yet: see the release page.") if app else
                     tr("\nYou run Chira from source: update with “git pull”."))
            self.offer(tr("Open release page"), "external-link", lambda: open_private(release["page"]))
        self.say(text, "warning")

    def download(self, release, app):
        self.go.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.say(tr("Downloading…"))
        self.cancel_flag = False

        def progress(done, total):
            bridge().post(lambda: self.show_progress(done, total))

        def finished(result):
            if not alive(self):
                return
            self.bar.hide()
            if WINDOWS and not isinstance(result, Exception):
                self.say(tr("Version {version} is downloaded and checked. Chira closes, installs it and starts again."
                            ).format(version=release["version"]))
                self.offer(tr("Install and restart"), "refresh-cw", lambda: self.restart(result))
                return
            if isinstance(result, Exception):
                self.say(tr("The update did not finish: {result}").format(result=result), "error")
                self.offer(tr("Try again"), "download", lambda: self.download(release, app))
                return
            self.say(tr("Version {version} is installed. The old one is kept as {name}.old."
                        ).format(version=release['version'], name=app.name))
            self.offer(tr("Restart now"), "refresh-cw", lambda: self.restart(app))
        def work():          # the notes are kept here: the window may be closed before the download ends
            if WINDOWS:
                setup = update.fetch_setup(release, CACHE_DIR / "update", progress, lambda: self.cancel_flag)
                update.remember_new(release, WHATS_NEW_FILE)
                return setup
            update.install(release, app, progress, lambda: self.cancel_flag)
            update.remember_new(release, WHATS_NEW_FILE)
        bridge().run(work, finished)

    def show_progress(self, done, total):
        if alive(self) and total:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(done * 1000 / total))
            self.state.setText(tr("Downloading… {value:.0f} / {value2:.0f} MB"
                               ).format(value=done / 1e6, value2=total / 1e6))

    def restart(self, app):
        self.restart_path = app
        self.accept()

    def done(self, result):
        self.cancel_flag = True
        self.is_open = False
        super().done(result)


class BugReportDialog(QDialog):
    """The text of a new GitHub issue, for the user to read and change; it opens in their browser."""

    def __init__(self, parent, diagnosis=""):
        super().__init__(parent)
        self.setWindowTitle(tr("Report a bug"))
        self.setMinimumSize(560, 420)
        box = QVBoxLayout(self)
        if update.REPORT_URL:
            intro = QLabel(tr("Check the text first. “Send anonymously” sends it to Chira’s developer, no account "
                              "needed. “Open on GitHub” opens a public issue in your browser (needs a GitHub account)."))
        else:
            intro = QLabel(tr("Chira sends nothing. “Open on GitHub” opens a new issue with this text in your "
                              "browser; check it, then submit it there (needs a GitHub account)."))
        intro.setWordWrap(True)
        box.addWidget(intro)
        self.text = QPlainTextEdit(update.report_text(diagnosis))
        box.addWidget(self.text, 1)
        self.anonymous = None
        self.is_open = True
        if update.REPORT_URL:
            self.contact = QLineEdit()
            self.contact.setMaxLength(200)
            self.contact.setPlaceholderText(tr("Optional: email or Discord name, if you want an answer"))
            box.addWidget(self.contact)
            self.state = QLabel()
            self.state.setWordWrap(True)
            self.state.hide()
            box.addWidget(self.state)
            self.go = set_icon(QPushButton(tr("Open on GitHub")), "external-link")
            self.anonymous = set_role(QPushButton(tr("Send anonymously")), "primary")
            self.anonymous.clicked.connect(self.send_anonymously)
            _buttons(self, box, self.go, self.anonymous)
        else:
            self.go = set_icon(set_role(QPushButton(tr("Open on GitHub")), "primary"), "external-link")
            _buttons(self, box, self.go)
        self.go.clicked.connect(self.send)

    def done(self, result):
        self.is_open = False
        super().done(result)

    def say(self, text, kind=""):
        set_role(self.state, "message", kind=kind)
        self.state.setText(text)
        self.state.show()

    def send_anonymously(self):
        body, contact = self.text.toPlainText(), self.contact.text().strip()
        self.anonymous.setEnabled(False)
        self.say(tr("Sending…"))

        def finished(result):
            if not alive(self):
                return
            if isinstance(result, Exception):
                self.anonymous.setEnabled(True)
                self.say(tr("Not sent: {error}").format(error=result), "error")
            else:
                self.say(tr("Report sent. Thank you!"))
        bridge().run(lambda: update.send_report(body, contact), finished)

    def send(self):
        # not a private window: GitHub needs the user signed in
        body = self.text.toPlainText()
        if update.too_long(body):
            QApplication.clipboard().setText(body)        # the link holds only the start
        open_path(update.issue_url(body))
        self.accept()
