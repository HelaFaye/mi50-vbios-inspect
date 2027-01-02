"""Optional, read-only adapters for external VBIOS inspection tools.

The core parser does not depend on UPP or AtomDis. Adapters invoke only
inspection operations, never UPP mutation commands or hardware-writing tools.
"""
from __future__ import annotations

from dataclasses import dataclass
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Sequence

DEFAULT_TIMEOUT_SECONDS = 30
MAX_OUTPUT_CHARS = 1_000_000


@dataclass(frozen=True)
class ToolStatus:
    tool_id: str
    label: str
    available: bool
    command: tuple[str, ...] | None
    version: str | None
    capabilities: tuple[str, ...]
    note: str


@dataclass(frozen=True)
class ToolResult:
    tool_id: str
    success: bool
    command: tuple[str, ...]
    returncode: int | None
    output: str
    error: str | None = None


def _resolve_command(env_name: str, executable: str) -> tuple[str, ...] | None:
    override = os.environ.get(env_name)
    if override:
        candidate = Path(override).expanduser()
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return (str(candidate.resolve()),)
        return None
    found = shutil.which(executable)
    return (found,) if found else None


def _upp_command() -> tuple[str, ...] | None:
    command = _resolve_command("MI50_UPP_EXECUTABLE", "upp")
    if command:
        return command
    try:
        if importlib.util.find_spec("upp.upp") is not None:
            return (sys.executable, "-m", "upp.upp")
    except (ImportError, ModuleNotFoundError, ValueError):
        pass
    return None


def discover_tools(*, probe_versions: bool = True) -> tuple[ToolStatus, ...]:
    """Detect supported tools without changing files or touching hardware."""
    upp = _upp_command()
    upp_version = None
    upp_note = "Not installed; install UPP or set MI50_UPP_EXECUTABLE."
    if upp and not probe_versions:
        upp_note = "Installed; version probe deferred until requested."
    elif upp:
        try:
            probe = subprocess.run(
                [*upp, "version"], capture_output=True, text=True,
                timeout=5, check=False,
            )
            value = (probe.stdout or probe.stderr).strip()
            if probe.returncode == 0 and value:
                upp_version = value.splitlines()[0][:160]
                upp_note = "Inspection only: extract a temporary PowerPlay table and dump it."
            else:
                upp_note = "Found, but its version command did not return a version."
        except (OSError, subprocess.TimeoutExpired) as exc:
            upp_note = f"Found, but version probe failed: {exc}"
    atomdis = _resolve_command("MI50_ATOMDIS_EXECUTABLE", "atomdis")
    atomdis_note = (
        "Installed; version is not reported by the upstream command-line interface."
        if atomdis else
        "Not installed; build AtomDis or set MI50_ATOMDIS_EXECUTABLE."
    )
    return (
        ToolStatus(
            "upp", "UPP — PowerPlay", bool(upp), upp, upp_version,
            ("Extract PowerPlay table to a temporary file", "Dump decoded PowerPlay values"),
            upp_note,
        ),
        ToolStatus(
            "atomdis", "AtomDis — AtomBIOS", bool(atomdis), atomdis, None,
            ("Dump AtomBIOS identity", "List AtomBIOS data and command tables"),
            atomdis_note,
        ),
    )


def _run(
    command: Sequence[str], *, timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command), capture_output=True, text=True, errors="replace",
        timeout=timeout, check=False,
    )


def _combined_output(*parts: str) -> str:
    text = "\n".join(part.rstrip() for part in parts if part and part.strip())
    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS] + "\n\n[output truncated by mi50-vbios-inspect]"
    return text


def run_tool(
    tool_id: str,
    rom_path: str | Path,
    *,
    tools: tuple[ToolStatus, ...] | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> ToolResult:
    """Run the tool's fixed inspection workflow against one ROM.

    UPP is invoked only for its read-only `extract` and `dump` commands.
    Its extracted table is held in a temporary directory. AtomDis is invoked
    only with its read-only `i` (info) and `l` (table-list) commands.
    """
    if timeout < 1:
        return ToolResult(tool_id, False, (), None, "", "Timeout must be a positive number of seconds.")
    available_tools = tools if tools is not None else discover_tools(probe_versions=False)
    status = next((item for item in available_tools if item.tool_id == tool_id), None)
    if status is None:
        return ToolResult(tool_id, False, (), None, "", "Unknown inspection tool.")
    if not status.available or not status.command:
        return ToolResult(tool_id, False, (), None, "", status.note)
    rom = Path(rom_path).expanduser()
    if not rom.is_file():
        return ToolResult(tool_id, False, (), None, "", f"ROM file does not exist: {rom}")
    rom = rom.resolve()

    if tool_id == "upp":
        with tempfile.TemporaryDirectory(prefix="mi50-vbios-upp-") as temp_dir:
            pp_file = Path(temp_dir) / "extracted.pp_table"
            extract_command = (
                *status.command, "--pp-file", str(pp_file),
                "extract", "--video-rom", str(rom),
            )
            try:
                extracted = _run(extract_command, timeout=timeout)
            except subprocess.TimeoutExpired:
                return ToolResult(tool_id, False, extract_command, None, "",
                                  f"UPP extraction exceeded the {timeout}s timeout.")
            except OSError as exc:
                return ToolResult(tool_id, False, extract_command, None, "", str(exc))
            extract_output = _combined_output(extracted.stdout, extracted.stderr)
            if extracted.returncode != 0 or not pp_file.is_file() or pp_file.stat().st_size == 0:
                return ToolResult(
                    tool_id, False, extract_command, extracted.returncode,
                    _combined_output("UPP extraction did not produce a PowerPlay table.", extract_output),
                    "The ROM may not contain a PowerPlay table understood by this UPP version.",
                )
            dump_command = (*status.command, "--pp-file", str(pp_file), "dump")
            try:
                dumped = _run(dump_command, timeout=timeout)
            except subprocess.TimeoutExpired:
                return ToolResult(tool_id, False, dump_command, None, extract_output,
                                  f"UPP dump exceeded the {timeout}s timeout.")
            except OSError as exc:
                return ToolResult(tool_id, False, dump_command, None, extract_output, str(exc))
            output = _combined_output(
                f"UPP version: {status.version or 'unknown'}",
                f"Extracted PowerPlay table: {pp_file.stat().st_size} bytes (temporary file)",
                extract_output,
                dumped.stdout,
                dumped.stderr,
            )
            return ToolResult(
                tool_id, dumped.returncode == 0,
                dump_command, dumped.returncode, output,
                None if dumped.returncode == 0 else "UPP could not decode the extracted table.",
            )

    if tool_id == "atomdis":
        command = (*status.command, str(rom), "i", "l")
        try:
            result = _run(command, timeout=timeout)
        except subprocess.TimeoutExpired:
            return ToolResult(tool_id, False, command, None, "",
                              f"AtomDis exceeded the {timeout}s timeout.")
        except OSError as exc:
            return ToolResult(tool_id, False, command, None, "", str(exc))
        output = _combined_output(result.stdout, result.stderr)
        return ToolResult(
            tool_id, result.returncode == 0, command, result.returncode, output,
            None if result.returncode == 0 else "AtomDis returned a non-zero status.",
        )

    return ToolResult(tool_id, False, (), None, "", "No safe inspection workflow is defined for this tool.")
