import pytest


@pytest.fixture(autouse=True)
def generic_config_environment(monkeypatch):
    monkeypatch.setenv("UPP_MCP_CONFIG", "fixture-config.yaml")
