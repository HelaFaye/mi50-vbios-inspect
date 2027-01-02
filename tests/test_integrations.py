"""External tool discovery and read-only execution tests."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from vbios_inspect import integrations


class IntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.rom = Path(self.tmp.name) / "test.rom"
        self.rom.write_bytes(b"synthetic ROM")

    def status(self, tool_id: str, command: tuple[str, ...]) -> integrations.ToolStatus:
        return integrations.ToolStatus(
            tool_id, tool_id.upper(), True, command, "test-version",
            ("inspection",), "test adapter",
        )

    def test_upp_uses_temporary_extract_then_dump_only(self) -> None:
        calls: list[tuple[str, ...]] = []

        def fake_run(command, timeout=30):
            args = tuple(command)
            calls.append(args)
            if "extract" in args:
                output = Path(args[args.index("--pp-file") + 1])
                output.write_bytes(b"synthetic PowerPlay table")
                return SimpleNamespace(returncode=0, stdout="extracted", stderr="")
            return SimpleNamespace(returncode=0, stdout="decoded PowerPlay", stderr="")

        with mock.patch.object(integrations, "_run", side_effect=fake_run):
            result = integrations.run_tool(
                "upp", self.rom, tools=(self.status("upp", ("upp",)),)
            )

        self.assertTrue(result.success)
        self.assertIn("decoded PowerPlay", result.output)
        self.assertEqual(len(calls), 2)
        self.assertIn("extract", calls[0])
        self.assertIn("dump", calls[1])
        self.assertIn(str(self.rom.resolve()), calls[0])
        self.assertIn("--pp-file", calls[0])
        self.assertIn("--pp-file", calls[1])
        self.assertNotIn("inject", calls[0] + calls[1])
        self.assertNotIn("set", calls[0] + calls[1])
        self.assertNotIn("--write", calls[0] + calls[1])
        self.assertEqual(result.command, calls[1])
        self.assertFalse(any(Path(arg).exists() for arg in calls[0] if arg.endswith(".pp_table")))

    def test_upp_rejects_empty_extraction(self) -> None:
        def fake_run(command, timeout=30):
            return SimpleNamespace(returncode=0, stdout="no table", stderr="")

        with mock.patch.object(integrations, "_run", side_effect=fake_run):
            result = integrations.run_tool(
                "upp", self.rom, tools=(self.status("upp", ("upp",)),)
            )

        self.assertFalse(result.success)
        self.assertIn("did not produce", result.output)
        self.assertIsNotNone(result.error)

    def test_atomdis_only_runs_info_and_table_list(self) -> None:
        with mock.patch.object(
            integrations, "_run",
            return_value=SimpleNamespace(returncode=0, stdout="AtomBIOS tables", stderr=""),
        ) as runner:
            result = integrations.run_tool(
                "atomdis", self.rom,
                tools=(self.status("atomdis", ("/opt/atomdis",)),),
            )

        self.assertTrue(result.success)
        self.assertIn("AtomBIOS tables", result.output)
        command = runner.call_args.args[0]
        self.assertEqual(command[-3:], (str(self.rom.resolve()), "i", "l"))

    def test_unavailable_tool_is_not_invoked(self) -> None:
        status = integrations.ToolStatus(
            "upp", "UPP", False, None, None, (), "not installed"
        )
        with mock.patch.object(integrations, "_run") as runner:
            result = integrations.run_tool("upp", self.rom, tools=(status,))
        runner.assert_not_called()
        self.assertFalse(result.success)
        self.assertIn("not installed", result.error)

    def test_unknown_tool_and_missing_rom_fail_closed(self) -> None:
        unknown = integrations.run_tool("unknown", self.rom, tools=())
        missing = integrations.run_tool(
            "atomdis", self.rom / "missing", tools=(self.status("atomdis", ("atomdis",)),)
        )
        self.assertFalse(unknown.success)
        self.assertFalse(missing.success)
        self.assertIn("does not exist", missing.error)

    def test_positive_timeout_required(self) -> None:
        result = integrations.run_tool(
            "atomdis", self.rom, timeout=0,
            tools=(self.status("atomdis", ("atomdis",)),),
        )
        self.assertFalse(result.success)
        self.assertIn("positive", result.error)

    def test_discovery_reports_missing_optional_tools(self) -> None:
        with mock.patch.object(integrations.shutil, "which", return_value=None), \
             mock.patch.object(integrations.importlib.util, "find_spec", return_value=None):
            statuses = integrations.discover_tools()
        self.assertEqual([item.tool_id for item in statuses], ["upp", "atomdis"])
        self.assertTrue(all(not item.available for item in statuses))


if __name__ == "__main__":
    unittest.main()
