"""Qt desktop UI (PyQt6, optional) over the shared inventory model.

Read-only: it opens a ROM directory, lists its manifest ROMs, shows one ROM's
details and compares two. PyQt6 is not needed by anything else in the
package; it is imported only here, and only `python -m vbios_inspect gui`
imports this module. See AGENTS.md for why the dependency exists.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QFontDatabase
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QLabel, QMainWindow, QPlainTextEdit,
    QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QToolBar,
)

from vbios_inspect.cli import LIST_COLUMNS, format_compare, list_rows
from vbios_inspect.inventory import compare, describe, load_inventory
from vbios_inspect.tui import REF_NOTE, detail_lines


def _text_view() -> QPlainTextEdit:
    view = QPlainTextEdit()
    view.setReadOnly(True)
    view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
    view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
    return view


class MainWindow(QMainWindow):
    def __init__(self, roms_dir: Path,
                 loader: Callable[[Path], list[dict[str, Any]]] = load_inventory) -> None:
        super().__init__()
        self.loader = loader
        self.roms_dir = roms_dir
        self.records: list[dict[str, Any]] = []

        self.table = QTableWidget(0, len(LIST_COLUMNS))
        self.table.setHorizontalHeaderLabels([title for _, title in LIST_COLUMNS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self.show_selected)

        self.details = _text_view()
        self.comparison = _text_view()
        self.tabs = QTabWidget()
        self.tabs.addTab(self.details, "Details")
        self.tabs.addTab(self.comparison, "Compare")

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.table)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 2)
        self.setCentralWidget(splitter)

        toolbar = QToolBar("Main")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        self.open_action = QAction("Open folder…", self)
        self.open_action.triggered.connect(self.choose_folder)
        self.reload_action = QAction("Reload", self)
        self.reload_action.triggered.connect(self.reload)
        self.compare_action = QAction("Compare selected", self)
        self.compare_action.triggered.connect(self.compare_selected)
        for action in (self.open_action, self.reload_action, self.compare_action):
            toolbar.addAction(action)

        self.note = QLabel(REF_NOTE)
        self.statusBar().addPermanentWidget(self.note)
        self.resize(1100, 700)
        self.reload()

    # Data -----------------------------------------------------------------
    def reload(self) -> None:
        self.setWindowTitle(f"MI50 VBIOS inspect: {self.roms_dir} (read-only)")
        try:
            self.records = self.loader(self.roms_dir)
        except (OSError, ValueError, KeyError) as exc:
            self.records = []
            self.statusBar().showMessage(f"Cannot read {self.roms_dir / 'manifest.json'}: {exc}")
        rows = list_rows(self.records)
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, (key, _) in enumerate(LIST_COLUMNS):
                self.table.setItem(r, c, QTableWidgetItem(row[key]))
        self.table.resizeColumnsToContents()
        self.details.setPlainText("")
        self.comparison.setPlainText("Select two ROMs (Ctrl+click) and press Compare selected.")
        if rows:
            self.table.selectRow(0)

    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "ROM folder with manifest.json", str(self.roms_dir))
        if folder:
            self.roms_dir = Path(folder)
            self.reload()

    def selected_rows(self) -> list[int]:
        return sorted({index.row() for index in self.table.selectionModel().selectedRows()})

    # Views ----------------------------------------------------------------
    def show_selected(self) -> None:
        rows = self.selected_rows()
        if not rows:
            return
        record = self.records[rows[0]]
        info = describe(Path(record["path"]).read_bytes()) if record["present"] else None
        self.details.setPlainText("\n".join(detail_lines(record, info)))

    def compare_selected(self) -> None:
        rows = self.selected_rows()
        if len(rows) != 2:
            self.statusBar().showMessage("Select exactly two ROMs to compare.", 5000)
            return
        missing = [self.records[r]["file"] for r in rows if not self.records[r]["present"]]
        if missing:
            self.statusBar().showMessage(f"Not present in this checkout: {', '.join(missing)}", 5000)
            return
        a, b = (self.records[r] for r in rows)
        result = compare(Path(a["path"]).read_bytes(), Path(b["path"]).read_bytes())
        self.comparison.setPlainText(f"{a['file']}  vs  {b['file']}\n\n{format_compare(result)}")
        self.tabs.setCurrentWidget(self.comparison)


def run(roms_dir: Path) -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = MainWindow(roms_dir)
    window.show()
    return app.exec()
