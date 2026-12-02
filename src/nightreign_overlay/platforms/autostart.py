"""Start the app with Windows so it is already waiting in the tray when the game launches.

The app needs administrator rights (ETW latency), so a plain ``Run`` registry entry would show a UAC prompt
at every logon. Instead a Task Scheduler task with ``HighestAvailable`` run level is registered while the
app is elevated; Windows then starts it elevated at logon without prompting. The app stays hidden in the
tray with detection paused until the game window appears (see ``ForegroundPolicy.detection_allowed``).

Only ``schtasks.exe`` is used: no service, no driver, nothing is injected into the game.
"""

from __future__ import annotations

import getpass
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from nightreign_overlay.core.log import get_logger
from nightreign_overlay.meta import APP_NAME

log = get_logger(__name__)

TASK_NAME = "NightreignOverlayHelper Autostart"
#: Command-line flag passed by the task: start hidden in the tray and wait for the game.
AUTOSTART_FLAG = "--autostart"
#: Give the desktop a moment after logon before starting Qt and the overlays.
LOGON_DELAY = "PT10S"
_CREATE_NO_WINDOW = 0x08000000
_TIMEOUT_SECONDS = 15


@dataclass(frozen=True)
class LaunchCommand:
    program: str
    arguments: tuple[str, ...]
    working_directory: str

    @property
    def argument_line(self) -> str:
        return subprocess.list2cmdline(self.arguments)


def current_launch_command(
    executable: str | None = None, frozen: bool | None = None, main_script: Path | None = None
) -> LaunchCommand:
    """How the logon task should start this installation (frozen EXE or source checkout)."""
    executable = executable or sys.executable
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    program = Path(executable)
    if frozen:
        return LaunchCommand(str(program), (AUTOSTART_FLAG,), str(program.parent))
    # Source checkout: prefer the console-less interpreter and the repository entry point.
    windowless = program.with_name("pythonw.exe")
    if windowless.exists():
        program = windowless
    script = main_script or Path(__file__).resolve().parents[3] / "main.py"
    return LaunchCommand(str(program), (str(script), AUTOSTART_FLAG), str(script.parent))


def build_task_xml(command: LaunchCommand, user: str, description: str = "") -> str:
    """Task Scheduler 1.2 definition: at logon of ``user``, elevated, no time limit, never on battery stop."""
    user = escape(user)
    description = description or f"Start {APP_NAME} in the tray at logon; it waits for the game."
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Author>{escape(APP_NAME)}</Author>
    <Description>{escape(description)}</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{user}</UserId>
      <Delay>{LOGON_DELAY}</Delay>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(command.program)}</Command>
      <Arguments>{escape(command.argument_line)}</Arguments>
      <WorkingDirectory>{escape(command.working_directory)}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _current_user() -> str:
    domain = os.environ.get("USERDOMAIN")
    user = getpass.getuser()
    return f"{domain}\\{user}" if domain else user


def _schtasks(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["schtasks", *arguments],
        capture_output=True,
        text=True,
        timeout=_TIMEOUT_SECONDS,
        creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        check=False,
    )


class AutostartTask:
    """Register / remove the logon task. Every method is a no-op returning ``False`` off Windows."""

    def __init__(self, task_name: str = TASK_NAME) -> None:
        self.task_name = task_name

    @property
    def supported(self) -> bool:
        return sys.platform == "win32"

    def is_registered(self) -> bool:
        if not self.supported:
            return False
        try:
            return _schtasks("/Query", "/TN", self.task_name).returncode == 0
        except (OSError, subprocess.SubprocessError):
            log.exception("Querying the autostart task failed")
            return False

    def register(self, command: LaunchCommand | None = None) -> bool:
        """Create or replace the task for the current installation path. Requires administrator rights."""
        if not self.supported:
            return False
        command = command or current_launch_command()
        xml = build_task_xml(command, _current_user())
        handle, path = tempfile.mkstemp(prefix="nroh-task-", suffix=".xml")
        try:
            with os.fdopen(handle, "w", encoding="utf-16") as file:
                file.write(xml)
            result = _schtasks("/Create", "/TN", self.task_name, "/XML", path, "/F")
        except (OSError, subprocess.SubprocessError):
            log.exception("Registering the autostart task failed")
            return False
        finally:
            Path(path).unlink(missing_ok=True)
        if result.returncode != 0:
            log.error(
                "schtasks /Create failed (%s): %s",
                result.returncode,
                (result.stderr or result.stdout).strip(),
            )
            return False
        log.info("Autostart task registered: %s %s", command.program, command.argument_line)
        return True

    def unregister(self) -> bool:
        if not self.supported:
            return False
        if not self.is_registered():
            return True
        try:
            result = _schtasks("/Delete", "/TN", self.task_name, "/F")
        except (OSError, subprocess.SubprocessError):
            log.exception("Removing the autostart task failed")
            return False
        if result.returncode != 0:
            log.error(
                "schtasks /Delete failed (%s): %s",
                result.returncode,
                (result.stderr or result.stdout).strip(),
            )
            return False
        log.info("Autostart task removed")
        return True
