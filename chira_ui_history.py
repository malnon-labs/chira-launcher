"""The History tab: every game ever played, removed ones included, and the play report."""
from chira_i18n import date_format, tr  # noqa: E402
from chira_common import *  # noqa: F401,F403
from chira_dialogs import ask
from chira_icons import set_icon
from PySide6.QtCore import QAbstractTableModel, QItemSelectionModel, QModelIndex, QSortFilterProxyModel
from PySide6.QtWidgets import QStackedWidget, QTableView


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
            p.drawText(self.rect(), Qt.AlignCenter, tr("No play time in this period"))
        p.end()


class PlayReportView(QWidget):
    """Weekly / monthly / yearly play time from the per-day history (entry["play_days"])."""

    def __init__(self):
        super().__init__()
        self.entries = []
        self.mode = "week"
        self.anchor = datetime.now()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.mode_buttons = []
        for key, text in (("week", tr("Week")), ("month", tr("Month")), ("year", tr("Year"))):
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
        box.addWidget(set_role(QLabel(tr("Most played in this period")), "section"))
        self.top = QListWidget()
        box.addWidget(self.top, 1)
        self.note = set_role(QLabel(), "hint")
        box.addWidget(self.note)

    def set_entries(self, entries):
        self.entries = entries
        first = min((d for e in entries for d in (e.get("play_days") or {})), default=None)
        self.note.setText(tr("Daily history is recorded since {first}.").format(first=first) if first else
                          tr("Daily history starts with your next play session."))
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
            self.period.setText(f"{date_format(days[0], 'dd MMM')} – {date_format(days[-1], 'dd MMM yyyy')}")
            return [(date_format(d, "ddd"), date_format(d, "ddd dd MMM"), {d.isoformat()}) for d in days]
        if self.mode == "month":
            start = a.replace(day=1)
            nxt = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
            days = [start + timedelta(days=i) for i in range((nxt - start).days)]
            self.period.setText(date_format(start, "MMMM yyyy"))
            return [(str(d.day), date_format(d, "ddd dd MMM"), {d.isoformat()}) for d in days]
        self.period.setText(str(a.year))
        out = []
        for m in range(1, 13):
            first = a.replace(month=m, day=1)
            nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
            out.append((date_format(first, "MMM"), date_format(first, "MMMM yyyy"),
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
        self.total.setText(tr("Total: {duration_text} · {count} game{s}"
                           ).format(duration_text=duration_text(sum(values)), count=len(per_game), s='s' * (len(per_game) != 1)))


def in_history(entry):
    """Played at least once, or removed (then whatever it had is kept)."""
    return bool(entry.get("removed") or entry.get("play_count") or entry.get("play_seconds")
                or entry.get("last_played"))


class HistoryModel(QAbstractTableModel):
    COLUMNS = (tr("Game"), tr("Last played"), tr("Play time"), tr("Sessions"), tr("Rating"), tr("In library"))
    ICON = 32

    def __init__(self, parent):
        super().__init__(parent)
        self.entries = []
        self.icons = {}

    def set_entries(self, entries):
        self.beginResetModel()
        self.entries = entries
        self.icons = {}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.entries)

    def columnCount(self, parent=QModelIndex()):
        return len(self.COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.COLUMNS[section]
        return None

    def cover_icon(self, path):
        """The cover at list size, decoded when its row is first painted."""
        if path not in self.icons:
            image = load_image(lib.cover_path(path), QSize(self.ICON * 2, self.ICON * 2))
            self.icons[path] = QIcon(QPixmap.fromImage(image)) if not image.isNull() else None
        return self.icons[path]

    def data(self, index, role=Qt.DisplayRole):
        entry, column = self.entries[index.row()], index.column()
        if role == Qt.DecorationRole and column == 0:
            return self.cover_icon(entry["path"])
        if role == Qt.ToolTipRole:
            notes = (entry.get("notes") or "").strip()
            return entry["path"] + (f"\n\n{notes}" if notes else "")
        if role not in (Qt.DisplayRole, Qt.UserRole):
            return None
        sorting = role == Qt.UserRole
        if column == 0:
            return entry["name"].lower() if sorting else entry["name"]
        if column == 1:
            last = entry.get("last_played") or 0
            return last if sorting else date_text(last)
        if column == 2:
            seconds = entry.get("play_seconds") or 0
            return seconds if sorting else duration_text(seconds)
        if column == 3:
            return int(entry.get("play_count") or 0)
        if column == 4:
            rating = int(entry.get("rating") or 0)
            return rating if sorting else "★" * rating
        removed = entry.get("removed") or 0
        if sorting:
            return removed
        if not removed:
            return "✓"
        return tr("Removed {date_text}").format(date_text=date_text(removed)) if removed > 0 else tr("Removed")


class HistoryPage(QWidget):
    """Games | Play report. on_open(path) opens a library game's page; on_cleared() runs after the user
    removed something from the history."""

    def __init__(self, library, on_open, on_cleared):
        super().__init__()
        self.library, self.on_open, self.on_cleared = library, on_open, on_cleared
        box = QVBoxLayout(self)
        row = QHBoxLayout()
        self.view_buttons = []
        for i, text in enumerate((tr("Games"), tr("Play report"))):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setChecked(i == 0)
            button.clicked.connect(lambda _c, i=i: self.show_view(i))
            self.view_buttons.append(button)
            row.addWidget(button)
        theme.segment_row(self.view_buttons)
        group = QButtonGroup(self)
        for button in self.view_buttons:
            group.addButton(button)
        row.addStretch(1)
        self.total = set_role(QLabel(), "muted")
        row.addWidget(self.total)
        box.addLayout(row)

        games = QWidget()
        inner = QVBoxLayout(games)
        inner.setContentsMargins(0, 0, 0, 0)
        self.model = HistoryModel(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.UserRole)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setIconSize(QSize(HistoryModel.ICON, HistoryModel.ICON))
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(HistoryModel.ICON + 6)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(1, Qt.DescendingOrder)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for i in range(1, self.model.columnCount()):      # as wide as a translated header needs
            header.resizeSection(i, max(header.defaultSectionSize(), header.sectionSizeHint(i)))
        removed = tr("Removed {date_text}").format(date_text="2000-00-00")      # the longest cell, on one line
        header.resizeSection(5, max(header.sectionSize(5), self.table.fontMetrics().horizontalAdvance(removed) + 24))
        self.table.doubleClicked.connect(self.open_row)
        inner.addWidget(self.table, 1)
        actions = QHBoxLayout()
        actions.addStretch(1)
        self.remove_button = set_icon(set_role(QPushButton(tr("Remove from history…")), "secondary"), "trash")
        self.remove_button.clicked.connect(self.remove_selected)
        self.clear_button = set_icon(set_role(QPushButton(tr("Clear history…")), "secondary"), "trash")
        self.clear_button.clicked.connect(self.clear_all)
        actions.addWidget(self.remove_button)
        actions.addWidget(self.clear_button)
        inner.addLayout(actions)
        self.table.selectionModel().selectionChanged.connect(self.update_buttons)

        self.report = PlayReportView()
        self.stack = QStackedWidget()
        self.stack.addWidget(games)
        self.stack.addWidget(self.report)
        box.addWidget(self.stack, 1)

    def show_view(self, index):
        self.view_buttons[index].setChecked(True)
        self.stack.setCurrentIndex(index)

    def showEvent(self, event):
        super().showEvent(event)
        self.report.anchor = datetime.now()      # the tab lives as long as the launcher: start at today
        self.refresh()

    def refresh(self):
        entries = self.library.history_entries()
        shown = [e for e in entries if in_history(e)]
        # a refresh while the user is here (a game started or closed) must not lose selection or scroll
        chosen = set(self.selected_paths())
        scroll = self.table.verticalScrollBar().value()
        self.model.set_entries(shown)
        self.report.set_entries(entries)
        selection = self.table.selectionModel()
        for row in range(self.proxy.rowCount()):
            index = self.proxy.index(row, 0)
            if self.model.entries[self.proxy.mapToSource(index).row()]["path"] in chosen:
                selection.select(index, QItemSelectionModel.Select | QItemSelectionModel.Rows)
        self.table.verticalScrollBar().setValue(scroll)
        seconds = sum(e.get("play_seconds") or 0 for e in shown)
        self.total.setText(tr("{count} game{s} · {duration_text} played").format(
            count=len(shown), s="s" * (len(shown) != 1), duration_text=duration_text(seconds)))
        self.clear_button.setEnabled(bool(shown))
        self.update_buttons()

    def selected_paths(self):
        rows = self.table.selectionModel().selectedRows()
        return [self.model.entries[self.proxy.mapToSource(i).row()]["path"] for i in rows]

    def update_buttons(self, *_):
        self.remove_button.setEnabled(bool(self.selected_paths()))

    def open_row(self, index):
        entry = self.model.entries[self.proxy.mapToSource(index).row()]
        if not entry.get("removed"):
            self.on_open(entry["path"])

    def _clear(self, paths, title, what, yes):
        if not ask(self, title, tr("{what}\n\nGames that are no longer in the library are forgotten: rating, "
                                   "notes and play time. Games in your library stay, with their rating and "
                                   "notes; their play time and dates are reset. This can't be undone."
                                ).format(what=what), yes, tr("Keep"), danger=True):
            return
        ok = self.library.clear_history(paths)
        self.refresh()
        self.on_cleared(ok)

    def remove_selected(self):
        paths = self.selected_paths()
        if paths:
            n = len(paths)
            self._clear(paths, tr("Remove from history"), tr("Remove {n} game{s} from the history?"
                                                      ).format(n=n, s='s' * (n > 1)),
                        tr("Remove"))

    def clear_all(self):
        self._clear(None, tr("Clear history"), tr("Clear the whole play history?"),
                    tr("Delete history"))
