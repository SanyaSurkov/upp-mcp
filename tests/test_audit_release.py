from __future__ import annotations

import hashlib
import importlib.util
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("audit_release", ROOT / "scripts" / "audit_release.py")
audit_release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit_release)


def test_audit_detects_generic_fingerprint_and_network_path(tmp_path):
    fingerprint = hashlib.sha256(b"private fixture").hexdigest()
    network_path = chr(92) * 2 + "host\\share\\file.txt"
    (tmp_path / "fixture.txt").write_text(
        fingerprint + "\n" + network_path,
        encoding="utf-8",
    )

    findings = audit_release.audit(tmp_path)

    assert any(item.startswith("fingerprint: fixture.txt") for item in findings)
    assert any(item.startswith("network path: fixture.txt") for item in findings)


def test_audit_allows_placeholder_and_extended_windows_paths(tmp_path):
    extended = chr(92) * 2 + "?\\C:\\source\\Form.bin"
    (tmp_path / "config.txt").write_text(
        "C:/Users/YOUR_NAME/AppData/Local/upp-mcp\n" + extended,
        encoding="utf-8",
    )

    assert audit_release.audit(tmp_path) == []


def test_audit_scans_wheel_and_sdist_members(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    fingerprint = hashlib.sha256(b"archived fixture").hexdigest()
    with zipfile.ZipFile(dist / "demo.whl", "w") as archive:
        archive.writestr("demo/module.py", fingerprint)
    with tarfile.open(dist / "demo.tar.gz", "w:gz") as archive:
        source = tmp_path / "member.py"
        source.write_text(fingerprint, encoding="utf-8")
        archive.add(source, arcname="demo/module.py")

    findings = audit_release.audit(tmp_path)

    assert "fingerprint: dist/demo.whl!demo/module.py" in findings
    assert "fingerprint: dist/demo.tar.gz!demo/module.py" in findings


def test_audit_scans_git_history_after_sensitive_commit_is_removed(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    fixture = tmp_path / "fixture.txt"
    fixture.write_text("clean", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "fixture.txt"], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "clean"],
        check=True,
    )
    fixture.write_text(hashlib.sha256(b"historical fixture").hexdigest(), encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "fixture.txt"], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "sensitive"],
        check=True,
    )
    fixture.write_text("clean again", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "fixture.txt"], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "remove"],
        check=True,
    )

    findings = audit_release.audit(tmp_path)

    assert "history fingerprint" in findings


@pytest.mark.parametrize(
    ("label", "value"),
    [
        ("credential assignment", "UPP_MCP_" + "PASSWORD=" + "example-secret-123"),
        ("infobase path", "base: '" + "actual-server\\production-base'"),
        ("private path", "source_dump: '" + "D:" + "/customer/" + "private-configuration'"),
        ("internal URL", "http://10.20.30." + "40/base/"),
    ],
)
def test_audit_detects_private_configuration_classes(tmp_path, label, value):
    (tmp_path / "fixture.txt").write_text(value, encoding="utf-8")

    findings = audit_release.audit(tmp_path)

    assert f"{label}: fixture.txt" in findings


def test_audit_allows_documented_placeholder_configuration(tmp_path):
    values = [
        "UPP_MCP_PASSWORD=<your-password>",
        "base: 'server\\infobase'",
        "source_dump: 'D:/source/upp'",
        "agent_desktop: 'C:/tools/agent-desktop.exe'",
        "exe: 'C:/Program Files/1cv8/bin/1cv8.exe'",
        "config: 'C:/path/to/private/upp-mcp.yaml'",
    ]
    (tmp_path / "config.txt").write_text("\n".join(values), encoding="utf-8")

    assert audit_release.audit(tmp_path) == []


def test_audit_scans_commit_messages(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    fixture = tmp_path / "fixture.txt"
    fixture.write_text("clean", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "fixture.txt"], check=True)
    message = "release " + hashlib.sha256(b"commit message fixture").hexdigest()
    subprocess.run(
        ["git", "-C", str(tmp_path), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", message],
        check=True,
    )

    assert "history fingerprint" in audit_release.audit(tmp_path)
