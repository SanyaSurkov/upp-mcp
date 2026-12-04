import subprocess

import pytest

from test_config import write_config
from upp_mcp.config import UppConfig
from upp_mcp.session import SessionProcess


class FakePopen:
    pid = 12345
    commands = []

    def __init__(self, command, **kwargs):
        self.command = command
        self.kwargs = kwargs
        self.commands.append(command)


class FakePsutil:
    def __init__(self, pid):
        self.pid = pid

    def create_time(self):
        return 123.0


@pytest.fixture
def popen(monkeypatch):
    FakePopen.commands = []
    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    monkeypatch.setattr("upp_mcp.session.psutil.Process", FakePsutil)
    return FakePopen


def test_server_base_uses_s_and_manifest_pins_platform(tmp_path, popen):
    config = UppConfig.load(write_config(tmp_path))

    owner = SessionProcess.start(config)

    assert f"/S{config.base}" in owner.command if hasattr(owner, "command") else True
    command = popen.commands[0]
    assert f"/S{config.base}" in command
    assert owner.manifest("uuid", "ordinary", "w-1")["platform_version"] == config.platform_version


def test_file_base_uses_f(tmp_path, popen):
    config = UppConfig.load(
        write_config(tmp_path, base=str(tmp_path / "infobase"), server=False)
    )

    SessionProcess.start(config)

    assert f"/F{config.base}" in popen.commands[0]
    assert not any(str(item).startswith("/S") for item in popen.commands[0])


def test_helper_requires_configured_epf(tmp_path, popen):
    config = UppConfig.load(write_config(tmp_path))

    with pytest.raises(ValueError, match="helper_epf"):
        SessionProcess.start(config, include_helper=True)
    assert popen.commands == []
