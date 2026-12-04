from __future__ import annotations

import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

TEXT_SUFFIXES = {
    ".py", ".md", ".toml", ".yaml", ".yml", ".json", ".txt",
    ".gitignore", ".gitattributes",
}
SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache"}
MAX_FILE_BYTES = 2 * 1024 * 1024


def data_patterns() -> list[tuple[str, re.Pattern]]:
    return [
        ("fingerprint", re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")),
        ("network path", re.compile(r"\\\\(?!\?\\)[A-Za-z0-9._-]+\\[^\\\s]+")),
        (
            "personal path",
            re.compile(
                r"(?i)\b[A-Z]:[\\/]+Users[\\/]+"
                r"(?!YOUR_NAME[\\/]|USERNAME[\\/]|<)[^\\/\s]+[\\/]"
            ),
        ),
        (
            "credential assignment",
            re.compile(
                r"(?:\b[A-Z][A-Z0-9_]*(?:PASSWORD|SECRET|TOKEN)\s*=\s*(?!<)[A-Za-z0-9][^\s'\"]{7,}"
                r"|(?i:\b[A-Z0-9_]*(?:PASSWORD|SECRET|TOKEN))\s*[:=]\s*['\"](?!\s*<)[A-Za-z0-9][^'\"]{7,}['\"])"
            ),
        ),
        (
            "infobase path",
            re.compile(
                r"(?i)\bbase\s*:\s*['\"](?!server\\+infobase['\"])"
                r"[^'\"\r\n]+\\[^'\"\r\n]+['\"]"
            ),
        ),
        (
            "private path",
            re.compile(
                r"(?i)\b[A-Z]:/"
                r"(?!Users[\\/]+(?:YOUR_NAME|USERNAME)[\\/]|Program Files[\\/]|tools[\\/]|path[\\/]|source[\\/]|missing[\\/])"
                r"[^\\/\s'\"]+[\\/]"
            ),
        ),
        (
            "internal URL",
            re.compile(
                r"(?i)\bhttps?://(?:"
                r"10(?:\.\d{1,3}){3}|"
                r"192\.168(?:\.\d{1,3}){2}|"
                r"172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}"
                r")(?::\d+)?(?:/|\b)"
            ),
        ),
        ("GitHub token", re.compile(r"\bgh[oprsu]_[A-Za-z0-9]{20,}\b")),
        ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
        ("possible secret", re.compile(r"(?i)\bpassword\s*[:=]\s*['\"]?[^\s<'\"]{8,}")),
        (
            "possible secret",
            re.compile(r"(?i)\b(?:api[_-]?key|access[_-]?token)\s*[:=]\s*['\"][^'\"]{12,}"),
        ),
    ]


def scan_text(text: str, location: str) -> list[str]:
    return [
        f"{label}: {location}"
        for label, pattern in data_patterns()
        if pattern.search(text)
    ]


def scan_archive(path: Path, relative: Path) -> list[str]:
    findings = []
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                members = [(item, item.filename) for item in archive.infolist() if not item.is_dir()]
                for item, name in members:
                    if item.file_size > MAX_FILE_BYTES:
                        findings.append(f"oversized archive member: {relative.as_posix()}!{name}")
                        continue
                    try:
                        text = archive.read(item).decode("utf-8")
                    except UnicodeDecodeError:
                        findings.append(f"non-UTF-8 archive member: {relative.as_posix()}!{name}")
                        continue
                    findings.extend(scan_text(text, f"{relative.as_posix()}!{name}"))
            return findings
        with tarfile.open(path, "r:*") as archive:
            for item in archive.getmembers():
                if not item.isfile():
                    continue
                name = item.name.removeprefix("./")
                if item.size > MAX_FILE_BYTES:
                    findings.append(f"oversized archive member: {relative.as_posix()}!{name}")
                    continue
                extracted = archive.extractfile(item)
                if extracted is None:
                    continue
                try:
                    text = extracted.read().decode("utf-8")
                except UnicodeDecodeError:
                    findings.append(f"non-UTF-8 archive member: {relative.as_posix()}!{name}")
                    continue
                findings.extend(scan_text(text, f"{relative.as_posix()}!{name}"))
    except (OSError, tarfile.TarError, zipfile.BadZipFile) as exc:
        findings.append(f"archive error: {relative}: {exc}")
    return findings


def audit_history(root: Path) -> list[str]:
    inside = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
    )
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        return []
    revisions = subprocess.run(
        ["git", "-C", str(root), "rev-list", "--all"],
        capture_output=True,
        text=True,
    )
    if revisions.returncode != 0:
        return ["history audit failed"]
    if not revisions.stdout.strip():
        return []
    result = subprocess.run(
        ["git", "-C", str(root), "log", "--all", "--format=%B", "--no-ext-diff", "--no-color", "-p", "--text"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        return ["history audit failed"]
    findings = []
    for item in scan_text(result.stdout, "history"):
        label = item.split(": ", 1)[0]
        finding = f"history {label}"
        if finding not in findings:
            findings.append(finding)
    return findings


def audit(root: Path) -> list[str]:
    findings = []
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_symlink():
            findings.append(f"symlink: {path.relative_to(root)}")
            continue
        if path.is_dir():
            continue
        relative = path.relative_to(root)
        if path.stat().st_size > MAX_FILE_BYTES:
            findings.append(f"oversized file: {relative}")
        if path.suffix in {".whl", ".zip"} or path.name.endswith((".tar.gz", ".tgz")):
            findings.extend(scan_archive(path, relative))
            continue
        if path.name not in {"LICENSE", "MANIFEST.in", ".gitignore", ".gitattributes"} and path.suffix and path.suffix not in TEXT_SUFFIXES:
            findings.append(f"non-text release file: {relative}")
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            findings.append(f"non-UTF-8 file: {relative}")
            continue
        findings.extend(scan_text(text, relative.as_posix()))
    findings.extend(audit_history(root))
    return findings


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else ".").resolve()
    findings = audit(root)
    if findings:
        print("\n".join(findings))
        return 1
    print(f"release audit OK: {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
