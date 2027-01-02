"""Qt UI, headless (QT_QPA_PLATFORM=offscreen), with synthetic ROMs only.

Skipped when PySide6 is not installed: the core, CLI and TUI do not need it.
CI installs requirements-gui.txt and runs these tests in their own step.
"""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from vbios_inspect.cli import main
from vbios_inspect.manifest import SCHEMA
from tests.test_powerplay import rom_with_powerplay
from tests.test_vbios_inspect import entry

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
    from vbios_inspect import gui
except ImportError:  # PySide6 is optional
    gui = None


class GuiMissingTests(unittest.TestCase):
    def test_gui_command_without_pyside6(self) -> None:
        err = io.StringIO()
        with mock.patch.dict("sys.modules", {"vbios_inspect.gui": None}), redirect_stderr(err):
            code = main(["gui", "roms"])
        self.assertEqual(code, 2)
        self.assertIn("requirements-gui.txt", err.getvalue())


@unittest.skipIf(gui is None, "PySide6 is not installed (pip install -r requirements-gui.txt)")
class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name)
        self.a = rom_with_powerplay()
        self.b = rom_with_powerplay("113-D1631711-100", "016.004.000.064.016969", power=250)
        (self.roms / "a.rom").write_bytes(self.a)
        (self.roms / "b.rom").write_bytes(self.b)
        entries = [
            entry("a.rom", self.a),
            entry("b.rom", self.b, "113-D1631711-100", "016.004.000.064.016969", resizable_bar=False, bar0="16 GiB"),
            entry("absent.rom", b"not present"),
        ]
        (self.roms / "manifest.json").write_text(json.dumps({"schema": SCHEMA, "roms": entries}))
        from vbios_inspect.integrations import ToolStatus
        self.tool_statuses = (
            ToolStatus("upp", "UPP - PowerPlay", True, ("upp",), "0.2.4",
                       ("extract", "dump"), "inspection only"),
            ToolStatus("atomdis", "AtomDis - AtomBIOS", False, None, None,
                       (), "not installed"),
        )
        self.window = gui.MainWindow(self.roms, tool_detector=lambda: self.tool_statuses)

    def tearDown(self) -> None:
        self.window.close()
        self.window.deleteLater()
        self.tmp.cleanup()

    def cell(self, row: int, title: str) -> str:
        headers = [self.window.table.horizontalHeaderItem(c).text() for c in range(self.window.table.columnCount())]
        return self.window.table.item(row, headers.index(title)).text()

    def select(self, *rows: int) -> None:
        self.window.table.clearSelection()
        model = self.window.table.selectionModel()
        from PySide6.QtCore import QItemSelectionModel
        for row in rows:
            model.select(self.window.table.model().index(row, 0),
                         QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)

    def test_table_matches_inventory(self) -> None:
        self.assertEqual(self.window.table.rowCount(), 3)
        self.assertEqual(self.cell(0, "File"), "a.rom")
        self.assertEqual(self.cell(1, "ReBAR (ref)"), "no")
        self.assertEqual(self.cell(2, "Status"), "missing")
        self.assertIn("reference table's answers", self.window.note.text())
        self.assertIn("read-only", self.window.windowTitle())

    def test_details_follow_selection(self) -> None:
        self.assertIn("File:            a.rom", self.window.details.toPlainText())
        self.select(1)
        text = self.window.details.toPlainText()
        self.assertIn("File:            b.rom", text)
        self.assertIn("Reference table (not read from the file)", text)
        self.assertTrue(self.window.details.isReadOnly())
        self.select(2)
        self.assertIn("not present in this checkout", self.window.details.toPlainText())

    def test_compare_two(self) -> None:
        self.select(0, 1)
        self.window.compare_selected()
        text = self.window.comparison.toPlainText()
        self.assertIn("a.rom  vs  b.rom", text)
        self.assertIn("socket_power_limit_ac0_w: 225 -> 250", text)
        self.assertIs(self.window.tabs.currentWidget(), self.window.comparison)

    def test_compare_needs_two_present(self) -> None:
        self.select(0)
        self.window.compare_selected()
        self.assertIn("exactly two", self.window.statusBar().currentMessage())
        self.select(0, 2)
        self.window.compare_selected()
        self.assertIn("absent.rom", self.window.statusBar().currentMessage())

    def test_optional_external_tool_availability(self) -> None:
        self.assertTrue(self.window.tool_buttons["upp"].isEnabled())
        self.assertFalse(self.window.tool_buttons["atomdis"].isEnabled())
        self.select(2)
        self.assertFalse(self.window.tool_buttons["upp"].isEnabled())
        self.assertFalse(self.window.tool_buttons["atomdis"].isEnabled())

    def test_reload_and_bad_folder(self) -> None:
        (self.roms / "b.rom").unlink()
        self.window.reload()
        self.assertEqual(self.cell(1, "Status"), "missing")
        self.window.roms_dir = self.roms / "nowhere"
        self.window.reload()
        self.assertEqual(self.window.table.rowCount(), 0)
        self.assertIn("Cannot read", self.window.statusBar().currentMessage())


if __name__ == "__main__":
    unittest.main()
