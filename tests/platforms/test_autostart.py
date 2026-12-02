"""Logon task used to start the app with Windows (it then waits for the game in the tray)."""

from __future__ import annotations

import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from nightreign_overlay.__main__ import parse_args
from nightreign_overlay.platforms import autostart
from nightreign_overlay.platforms.autostart import (
    AUTOSTART_FLAG,
    AutostartTask,
    LaunchCommand,
    build_task_xml,
    current_launch_command,
)

_NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


def test_frozen_command_starts_the_exe_with_the_autostart_flag(tmp_path: Path) -> None:
    exe = tmp_path / "Night Reign" / "nightreign-overlay-helper.exe"
    command = current_launch_command(str(exe), frozen=True)
    assert command == LaunchCommand(str(exe), (AUTOSTART_FLAG,), str(exe.parent))
    assert command.argument_line == AUTOSTART_FLAG


def test_source_command_prefers_pythonw_and_main_script(tmp_path: Path) -> None:
    python = tmp_path / "python.exe"
    python.touch()
    script = tmp_path / "repo dir" / "main.py"
    assert current_launch_command(str(python), frozen=False, main_script=script).program == str(python)
    (tmp_path / "pythonw.exe").touch()
    command = current_launch_command(str(python), frozen=False, main_script=script)
    assert command.program == str(tmp_path / "pythonw.exe")
    assert command.arguments == (str(script), AUTOSTART_FLAG)
    # Paths with spaces are quoted for Task Scheduler.
    assert command.argument_line.startswith('"') and command.argument_line.endswith(AUTOSTART_FLAG)
    assert command.working_directory == str(script.parent)


def test_task_xml_is_an_elevated_logon_task_without_time_limit() -> None:
    command = LaunchCommand(r"C:\Games & Tools\helper.exe", (AUTOSTART_FLAG,), r"C:\Games & Tools")
    root = ET.fromstring(build_task_xml(command, r"PC\player").replace('encoding="UTF-16"', ""))
    assert root.find("t:Triggers/t:LogonTrigger/t:UserId", _NS).text == r"PC\player"
    assert root.find("t:Principals/t:Principal/t:RunLevel", _NS).text == "HighestAvailable"
    assert root.find("t:Principals/t:Principal/t:LogonType", _NS).text == "InteractiveToken"
    assert root.find("t:Settings/t:ExecutionTimeLimit", _NS).text == "PT0S"
    assert root.find("t:Settings/t:DisallowStartIfOnBatteries", _NS).text == "false"
    assert root.find("t:Settings/t:MultipleInstancesPolicy", _NS).text == "IgnoreNew"
    assert root.find("t:Actions/t:Exec/t:Command", _NS).text == command.program  # "&" escaped and restored
    assert root.find("t:Actions/t:Exec/t:Arguments", _NS).text == AUTOSTART_FLAG


class _Runs:
    def __init__(self, codes: dict[str, int]) -> None:
        self.codes = codes
        self.calls: list[tuple[str, ...]] = []
        self.xml: str | None = None

    def __call__(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        self.calls.append(arguments)
        if arguments[0] == "/Create":
            self.xml = Path(arguments[arguments.index("/XML") + 1]).read_text(encoding="utf-16")
        return subprocess.CompletedProcess(
            ["schtasks", *arguments], self.codes.get(arguments[0], 0), "", "err"
        )


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(autostart.sys, "platform", "win32")


def test_register_writes_a_temporary_utf16_definition(windows, monkeypatch: pytest.MonkeyPatch) -> None:
    runs = _Runs({})
    monkeypatch.setattr(autostart, "_schtasks", runs)
    command = LaunchCommand(r"C:\app\helper.exe", (AUTOSTART_FLAG,), r"C:\app")
    assert AutostartTask("Test Task").register(command)
    [call] = runs.calls
    assert call[:3] == ("/Create", "/TN", "Test Task") and call[-1] == "/F"
    assert not Path(call[call.index("/XML") + 1]).exists()
    assert runs.xml is not None and r"C:\app\helper.exe" in runs.xml


def test_failures_are_reported_and_unregister_is_idempotent(windows, monkeypatch: pytest.MonkeyPatch) -> None:
    task = AutostartTask("Test Task")
    monkeypatch.setattr(autostart, "_schtasks", _Runs({"/Create": 1}))
    assert not task.register(LaunchCommand("x.exe", (), "."))

    missing = _Runs({"/Query": 1})
    monkeypatch.setattr(autostart, "_schtasks", missing)
    assert not task.is_registered()
    assert task.unregister()
    assert [call[0] for call in missing.calls] == ["/Query", "/Query"]  # nothing to delete

    present = _Runs({})
    monkeypatch.setattr(autostart, "_schtasks", present)
    assert task.unregister()
    assert [call[0] for call in present.calls] == ["/Query", "/Delete"]

    def broken(*_arguments: str) -> None:
        raise OSError("schtasks missing")

    monkeypatch.setattr(autostart, "_schtasks", broken)
    assert not task.is_registered()
    assert not task.register(LaunchCommand("x.exe", (), "."))


def test_other_platforms_do_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(autostart.sys, "platform", "darwin")
    called = []
    monkeypatch.setattr(autostart, "_schtasks", lambda *a: called.append(a))
    task = AutostartTask()
    assert not task.supported
    assert not task.register() and not task.unregister() and not task.is_registered()
    assert called == []


def test_autostart_flag_is_parsed() -> None:
    assert parse_args([AUTOSTART_FLAG]).autostart is True
    assert parse_args([]).autostart is False
