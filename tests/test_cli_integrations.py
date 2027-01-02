"""CLI routes for optional read-only inspection tools."""
from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from vbios_inspect import cli
from vbios_inspect.integrations import ToolResult, ToolStatus


class ExternalCliTests(unittest.TestCase):
    def test_tools_lists_discovery_without_running_analyzer(self) -> None:
        statuses = (
            ToolStatus("upp", "UPP", True, ("upp",), "0.2.4", ("dump",), "ready"),
            ToolStatus("atomdis", "AtomDis", False, None, None, (), "not installed"),
        )
        output = io.StringIO()
        with mock.patch.object(cli, "discover_tools", return_value=statuses), redirect_stdout(output):
            result = cli.main(["tools"])
        self.assertEqual(result, 0)
        self.assertIn("UPP: available (0.2.4)", output.getvalue())
        self.assertIn("AtomDis: not installed", output.getvalue())

    def test_external_command_runs_selected_analyzer_and_reports_status(self) -> None:
        output = io.StringIO()
        expected = ToolResult("upp", True, ("upp", "dump"), 0, "PowerPlay decoded")
        with mock.patch.object(cli, "run_tool", return_value=expected) as runner, redirect_stdout(output):
            result = cli.main(["external", "upp", "my-card.rom"])
        self.assertEqual(result, 0)
        runner.assert_called_once_with("upp", Path("my-card.rom"), timeout=30)
        self.assertIn("PowerPlay decoded", output.getvalue())

    def test_external_command_returns_nonzero_on_failure(self) -> None:
        output = io.StringIO()
        errors = io.StringIO()
        failed = ToolResult("atomdis", False, (), 1, "no AtomBIOS", "analysis failed")
        with mock.patch.object(cli, "run_tool", return_value=failed), \
             redirect_stdout(output), mock.patch("sys.stderr", errors):
            result = cli.main(["external", "atomdis", "bad.rom"])
        self.assertEqual(result, 1)
        self.assertIn("no AtomBIOS", output.getvalue())
        self.assertIn("analysis failed", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
