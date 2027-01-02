"""Terminal UI driven through a fake curses screen, with synthetic ROMs only."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from vbios_inspect import tui
from vbios_inspect.cli import main
from vbios_inspect.manifest import SCHEMA
from tests.test_powerplay import rom_with_powerplay
from tests.test_vbios_inspect import entry


class FakeScreen:
    """The part of a curses window the TUI uses."""

    def __init__(self, keys: list[int], height: int = 30, width: int = 160) -> None:
        self.keys = list(keys)
        self.height, self.width = height, width
        self.rows: list[str] = []
        self.frames: list[list[str]] = []

    def getmaxyx(self) -> tuple[int, int]:
        return self.height, self.width

    def erase(self) -> None:
        self.rows = [""] * self.height

    def addnstr(self, y: int, x: int, text: str, n: int) -> None:
        self.rows[y] = text[:n]

    def refresh(self) -> None:
        self.frames.append(list(self.rows))

    def getch(self) -> int:
        return self.keys.pop(0) if self.keys else ord("q")


class TuiTests(unittest.TestCase):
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

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def drive(self, keys: list[int], height: int = 30) -> tuple[tui.App, FakeScreen]:
        app = tui.App(self.roms)
        screen = FakeScreen(keys, height=height)
        tui.loop(screen, app)
        return app, screen

    def test_list_screen(self) -> None:
        _, screen = self.drive([])
        first = "\n".join(screen.frames[0])
        self.assertIn("read-only", first)
        self.assertIn("ReBAR (ref)", first)
        self.assertIn("> ", first)
        self.assertIn("missing", first)
        self.assertIn("reference table's answers", first)

    def test_movement_is_clamped(self) -> None:
        app, _ = self.drive([tui.KEY_UP, tui.KEY_DOWN, tui.KEY_DOWN, tui.KEY_DOWN, tui.KEY_DOWN])
        self.assertEqual(app.selected, 2)

    def test_detail_view_and_back(self) -> None:
        app, screen = self.drive([10])
        text = "\n".join(screen.frames[-1])
        self.assertEqual(app.view, "detail")
        self.assertIn("Reference table (not read from the file)", text)
        self.assertIn("Power AC / DC:     225 / 0 W", text)  # the synthetic ROM sets no DC limit
        self.assertIn("Esc back", text)
        app, _ = self.drive([10, 27])
        self.assertEqual(app.view, "list")

    def test_detail_of_missing_rom(self) -> None:
        _, screen = self.drive([tui.KEY_DOWN, tui.KEY_DOWN, 10])
        self.assertIn("not present in this checkout", "\n".join(screen.frames[-1]))

    def test_compare_marked_pair(self) -> None:
        app, screen = self.drive([ord(" "), tui.KEY_DOWN, ord("c")])
        text = "\n".join(screen.frames[-1])
        self.assertEqual(app.view, "compare")
        self.assertIn("a.rom  vs  b.rom", text)
        self.assertIn("socket_power_limit_ac0_w: 225 -> 250", text)

    def test_compare_needs_two_present_roms(self) -> None:
        app, screen = self.drive([ord("c")])
        self.assertEqual(app.view, "list")
        self.assertIn("Mark two ROMs", "\n".join(screen.frames[-1]))
        app, screen = self.drive([ord(" "), tui.KEY_DOWN, tui.KEY_DOWN, ord("c")])
        self.assertIn("Not present in this checkout: absent.rom", "\n".join(screen.frames[-1]))

    def test_scroll_stays_in_range(self) -> None:
        app, screen = self.drive([10] + [tui.KEY_NPAGE] * 20, height=10)
        self.assertLessEqual(app.scroll, max(0, len(app.page) - 7))
        self.assertTrue(all(len(f) == 10 for f in screen.frames))

    def test_small_screen_does_not_fail(self) -> None:
        _, screen = self.drive([10, 27, ord(" "), tui.KEY_DOWN, ord("c")], height=4)
        self.assertTrue(screen.frames)

    def test_external_tool_shortcuts_from_detail_and_list(self) -> None:
        statuses = (
            tui.ToolStatus("upp", "UPP", True, ("upp",), "0.2.4", ("dump",), "available"),
            tui.ToolStatus("atomdis", "AtomDis", True, ("atomdis",), None, ("list",), "available"),
        )
        calls: list[str] = []

        def runner(tool_id: str, rom_path: Path) -> tui.ToolResult:
            calls.append(f"{tool_id}:{rom_path.name}")
            return tui.ToolResult(tool_id, True, ("fake-tool",), 0, f"{tool_id} output")

        app = tui.App(self.roms, tool_detector=lambda: statuses, tool_runner=runner)
        app.handle(10)  # open selected ROM detail
        app.handle(ord("u"))
        self.assertEqual(app.view, "tool")
        self.assertIn("UPP: PASS", "\n".join(app.page))
        self.assertIn("upp output", "\n".join(app.page))
        app.handle(27)  # back to ROM list
        app.handle(ord("a"))  # list shortcut also works
        self.assertEqual(app.view, "tool")
        self.assertIn("AtomDis: PASS", "\n".join(app.page))
        self.assertEqual(calls, ["upp:a.rom", "atomdis:a.rom"])

    def test_external_tool_unavailable_is_not_invoked(self) -> None:
        statuses = (tui.ToolStatus("upp", "UPP", False, None, None, (), "UPP unavailable"),)
        calls: list[str] = []
        app = tui.App(self.roms, tool_detector=lambda: statuses,
                      tool_runner=lambda tool, path: calls.append(tool))
        app.handle(ord("u"))
        self.assertEqual(calls, [])
        self.assertIn("unavailable", app.message)

    def test_dump_command(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["tui", str(self.roms), "--dump"])
        self.assertEqual(code, 0)
        self.assertIn("a.rom", out.getvalue())
        self.assertNotIn(" \n", out.getvalue())


    def test_real_terminal_80x24(self) -> None:
        """Real curses under a pseudo-terminal: the list's key columns fit 80 columns."""
        try:
            import curses  # noqa: F401
            import fcntl
            import pty
            import termios
        except ImportError:
            self.skipTest("needs curses and a POSIX pseudo-terminal")
        import os
        import re
        import select
        import struct
        import sys
        import time

        pid, fd = pty.fork()
        if pid == 0:  # child: the real UI
            os.environ["TERM"] = "xterm"
            os.execv(sys.executable, [sys.executable, "-m", "vbios_inspect", "tui", str(self.roms)])
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        out = bytearray()

        def pump(seconds: float) -> None:
            end = time.time() + seconds
            while time.time() < end:
                ready, _, _ = select.select([fd], [], [], 0.1)
                if ready:
                    try:
                        out.extend(os.read(fd, 65536))
                    except OSError:
                        return

        pump(3.0)
        list_screen = len(out)
        for key in (b"\r", b"\x1b", b"q"):
            os.write(fd, key)
            pump(1.5)
        _, status = os.waitpid(pid, 0)
        os.close(fd)
        text = re.sub(rb"\x1b\[[0-9;?]*[A-Za-z]|\x1b[()][A-Z0-9]|\x1b[=>]", b"", bytes(out)).decode("utf-8", "replace")
        self.assertEqual(os.waitstatus_to_exitcode(status), 0, text[-2000:])
        self.assertIn("ReBAR (ref)", text[:list_screen])
        self.assertIn("Reference table (not read from the file)", text)
        self.assertNotIn("Traceback", text)


if __name__ == "__main__":
    unittest.main()
