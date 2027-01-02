"""Optional PySide6 desktop UI over the shared read-only inventory model."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QAction, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QLabel, QMainWindow,
    QPlainTextEdit, QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
    QTabWidget, QToolBar, QVBoxLayout, QWidget,
)

from vbios_inspect.cli import LIST_COLUMNS, format_compare, list_rows
from vbios_inspect.integrations import ToolResult, ToolStatus, discover_tools, run_tool
from vbios_inspect.inventory import compare, describe, load_inventory
from vbios_inspect.tui import REF_NOTE, detail_lines


def _text_view() -> QPlainTextEdit:
    view = QPlainTextEdit()
    view.setReadOnly(True)
    view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
    view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
    return view


class _WorkerSignals(QObject):
    completed = Signal(str, object)


class _ToolWorker(QRunnable):
    def __init__(self, tool_id: str, rom_path: Path,
                 runner: Callable[[str, Path], ToolResult]) -> None:
        super().__init__()
        self.tool_id = tool_id
        self.rom_path = rom_path
        self.runner = runner
        self.signals = _WorkerSignals()

    def run(self) -> None:
        try:
            result = self.runner(self.tool_id, self.rom_path)
        except Exception as exc:  # worker exceptions must reach the UI
            result = ToolResult(self.tool_id, False, (), None, "", str(exc))
        self.signals.completed.emit(self.tool_id, result)


class MainWindow(QMainWindow):
    def __init__(
        self,
        roms_dir: Path,
        loader: Callable[[Path], list[dict[str, Any]]] = load_inventory,
        tool_detector: Callable[[], tuple[ToolStatus, ...]] = lambda: discover_tools(probe_versions=False),
        tool_runner: Callable[[str, Path], ToolResult] = run_tool,
    ) -> None:
        super().__init__()
        self.loader = loader
        self.roms_dir = roms_dir
        self.tool_runner = tool_runner
        self.tools = {tool.tool_id: tool for tool in tool_detector()}
        self.records: list[dict[str, Any]] = []
        self._running_tools: set[str] = set()
        self._workers: dict[str, _ToolWorker] = {}
        self._tool_pool = QThreadPool(self)

        self.table = QTableWidget(0, len(LIST_COLUMNS))
        self.table.setHorizontalHeaderLabels([title for _, title in LIST_COLUMNS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self.show_selected)
        self.table.itemSelectionChanged.connect(self.update_tool_actions)

        self.details = _text_view()
        self.comparison = _text_view()
        self.tool_output = _text_view()
        self.tabs = QTabWidget()
        self.tabs.addTab(self.details, "Details")
        self.tabs.addTab(self.comparison, "Compare")
        self.tabs.addTab(self._build_tools_page(), "External tools")

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.table)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 2)
        self.setCentralWidget(splitter)

        toolbar = QToolBar("ROM inventory")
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
        self.resize(1200, 760)
        self.reload()

    def _build_tools_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel(
            "Optional external analyzers. Commands are invoked with argument arrays, "
            "never through a shell. Only read-only inspection operations are exposed."
        ))
        self.tool_status_labels: dict[str, QLabel] = {}
        self.tool_buttons: dict[str, QPushButton] = {}
        for tool_id in ("upp", "atomdis"):
            tool = self.tools.get(tool_id)
            title = tool.label if tool else tool_id
            row = QHBoxLayout()
            row.addWidget(QLabel(title))
            status = QLabel(self._tool_status_text(tool))
            status.setWordWrap(True)
            self.tool_status_labels[tool_id] = status
            row.addWidget(status, 1)
            button_label = (
                "Analyze PowerPlay" if tool_id == "upp" else "Inspect AtomBIOS"
            )
            button = QPushButton(button_label)
            button.setEnabled(bool(tool and tool.available))
            button.clicked.connect(
                lambda checked=False, selected=tool_id: self.run_external_tool(selected)
            )
            self.tool_buttons[tool_id] = button
            row.addWidget(button)
            layout.addLayout(row)
        self.tool_output.setPlaceholderText(
            "Select a present ROM, then run an installed analyzer. "
            "UPP uses temporary PowerPlay extraction; AtomDis lists ROM and table information."
        )
        layout.addWidget(self.tool_output, 1)
        self._tool_page_layout = layout
        return page

    @staticmethod
    def _tool_status_text(tool: ToolStatus | None) -> str:
        if tool is None:
            return "Not detected."
        state = "Available" if tool.available else "Not installed"
        version = f" · {tool.version}" if tool.version else ""
        return f"{state}{version}. {tool.note}"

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
        self.tool_output.clear()
        if rows:
            self.table.selectRow(0)
        self.update_tool_actions()

    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "ROM folder with manifest.json", str(self.roms_dir)
        )
        if folder:
            self.roms_dir = Path(folder)
            self.reload()

    def selected_rows(self) -> list[int]:
        return sorted({index.row() for index in self.table.selectionModel().selectedRows()})

    def selected_rom_path(self) -> Path | None:
        rows = self.selected_rows()
        if not rows:
            return None
        record = self.records[rows[0]]
        if not record["present"]:
            return None
        return Path(record["path"])

    def show_selected(self) -> None:
        rows = self.selected_rows()
        if not rows:
            self.details.clear()
            self.update_tool_actions()
            return
        record = self.records[rows[0]]
        info = describe(Path(record["path"]).read_bytes()) if record["present"] else None
        self.details.setPlainText("\n".join(detail_lines(record, info)))
        self.update_tool_actions()

    def update_tool_actions(self) -> None:
        has_rom = self.selected_rom_path() is not None
        for tool_id, button in self.tool_buttons.items():
            tool = self.tools.get(tool_id)
            button.setEnabled(bool(has_rom and tool and tool.available and tool_id not in self._running_tools))

    def run_external_tool(self, tool_id: str) -> None:
        rom_path = self.selected_rom_path()
        tool = self.tools.get(tool_id)
        if rom_path is None or tool is None or not tool.available:
            self.statusBar().showMessage("Select a present ROM and an installed tool.", 5000)
            return
        self._running_tools.add(tool_id)
        self.update_tool_actions()
        self.tool_output.setPlainText(f"Running {tool.label} on {rom_path}…")
        worker = _ToolWorker(tool_id, rom_path, self.tool_runner)
        worker.signals.completed.connect(self._tool_finished)
        self._workers[tool_id] = worker
        self._tool_pool.start(worker)
        self.tabs.setCurrentWidget(self.tool_output.parentWidget())

    def _tool_finished(self, tool_id: str, result: ToolResult) -> None:
        self._running_tools.discard(tool_id)
        self._workers.pop(tool_id, None)
        self.update_tool_actions()
        status = "completed" if result.success else "failed"
        self.tool_status_labels[tool_id].setText(
            f"{self._tool_status_text(self.tools.get(tool_id))} Last run: {status}."
        )
        content = result.output
        if result.error:
            content = (content + "\n\n" if content else "") + f"Error: {result.error}"
        if result.returncode is not None:
            content += f"\n\nExit status: {result.returncode}"
        self.tool_output.setPlainText(content or "The tool returned no output.")
        self.statusBar().showMessage(f"{tool_id} {status}.", 5000)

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
