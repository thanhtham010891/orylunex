import platform
import subprocess
from pathlib import Path

import pytest
from fake_system import FakeSystem

from orylunex import service_cli, service_orbit, service_parts, service_status
from orylunex.background import launchd, systemd
from orylunex.background.system import MCP
from orylunex.config_file import SETTINGS


@pytest.fixture(params=["Darwin", "Linux"])
def fake(request, tmp_path, monkeypatch):
    made = FakeSystem(tmp_path)
    monkeypatch.setattr(subprocess, "run", made.run)
    monkeypatch.setattr(platform, "system", lambda: request.param)
    monkeypatch.setattr(
        service_parts, "answers", lambda part, file: (made.mcp if part == MCP else made).process is not None
    )
    monkeypatch.setattr(service_parts, "is_mcp_server", lambda file: made.mcp.process is not None)
    monkeypatch.setattr(service_parts, "address_problem", lambda part, file: None)
    for module, name in ((service_orbit, "answers"), (service_status, "orbit_answers"), (service_cli, "orbit_answers")):
        monkeypatch.setattr(module, name, lambda db: "" if made.orbit.process else "Orbit does not answer")
    monkeypatch.setattr(service_status, "is_mcp_server", lambda file: made.in_terminal)
    monkeypatch.setattr(service_cli, "is_mcp_server", lambda file: made.in_terminal)
    monkeypatch.setattr(service_parts, "STARTED_WITHIN", 0.0)
    monkeypatch.setattr(launchd, "STOP_WITHIN", 0.3)
    monkeypatch.setattr(systemd, "lingers", lambda name: made.lingers)
    real = Path.is_dir
    monkeypatch.setattr(Path, "is_dir", lambda self: str(self) == "/run/systemd/system" or real(self))
    for setting in SETTINGS:
        monkeypatch.delenv(setting.variable, raising=False)
    for name in ("ORYLUNEX_DB", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    command = tmp_path / "bin" / "orylunex"
    command.parent.mkdir()
    command.touch(mode=0o755)
    monkeypatch.setattr("sys.argv", [str(command)])
    monkeypatch.chdir(tmp_path)
    return made


@pytest.fixture
def org(tmp_path):
    folder = tmp_path / ".orylunex"
    folder.mkdir(mode=0o700)
    return folder
