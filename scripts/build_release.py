"""Build and verify an allowlisted source release using only the standard library.

Usage: python scripts/build_release.py [--output-dir dist] [--version 2.2.1]
       python scripts/build_release.py --verify dist/provenance-lab-2.2.1.zip
       python scripts/build_release.py --self-test

The ZIP contains source, setup scripts, tests, project documentation, and a fresh
per-file SHA-256 manifest. Runtime data, installed dependencies, media, local
detector configuration, existing manifests, and repository history are excluded.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
import zipfile


ROOT_FILES = frozenset({
    "app.py", "start.bat", "setup.bat", "requirements.txt", "requirements-dev.txt",
    "requirements-lock.txt", "detector.example.json", ".gitignore", ".gitattributes",
    ".editorconfig", "README.md", "CHANGELOG.md", "AUDIT.md", "VALIDATION.md",
    "RESEARCH_GUIDE.md", "PLATFORM_PROCESSING.md", "DETECTOR_ACCESS.md",
    "DETECTOR_SETUP.md", "CONTRIBUTING.md", "SECURITY.md", "SUPPORT.md", "CODE_OF_CONDUCT.md",
    "LICENSE", "LICENSE.md", "LICENSE.txt", "NOTICE", "NOTICE.md", "CITATION.cff",
})
DIRECTORY_SUFFIXES = {
    "lab": {".py"},
    "tests": {".py"},
    "static": {".html", ".css", ".js", ".svg"},
    "scripts": {".py", ".ps1", ".bat", ".sh"},
    "docs": {".md", ".rst", ".txt", ".svg"},
    ".github": {".yml", ".yaml", ".md"},
}
BLOCKED_PARTS = frozenset({
    ".git", ".venv", "venv", "workspace", "media", "uploads", "downloads",
    "__pycache__", ".pytest_cache", ".aws", ".codex", "secrets", "credentials",
    "node_modules", "dist", "build",
})
REQUIRED_FILES = frozenset({
    "app.py", "README.md", "start.bat", "setup.bat", "requirements.txt",
    "requirements-dev.txt", "requirements-lock.txt", "lab/__init__.py",
    "lab/engine.py", "static/index.html", "scripts/build_release.py",
})
VERSION_PATTERN = r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9][A-Za-z0-9.-]*)?"
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_RELEASE_BYTES = 50 * 1024 * 1024
MANIFEST_NAME = "BUILD_MANIFEST.json"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def checked_version(value):
    if not isinstance(value, str) or not re.fullmatch(VERSION_PATTERN, value):
        raise ValueError("Version must be a filename-safe version such as 2.2.1 or 2.2.1-rc.1")
    return value


def application_version(root):
    # Parsing source must never import app.py or execute its dependencies.
    tree = ast.parse((root / "app.py").read_text(encoding="utf-8-sig"))
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in statement.targets):
            return checked_version(ast.literal_eval(statement.value))
    raise ValueError("app.py must define a literal VERSION string")


def allowed(relative):
    path = PurePosixPath(relative)
    if path.as_posix() != relative or path.is_absolute() or "\\" in relative or ":" in relative or ".." in path.parts:
        return False
    if any(part.lower() in BLOCKED_PARTS or part.lower().startswith(".env") for part in path.parts):
        return False
    if len(path.parts) == 1:
        return relative in ROOT_FILES
    if any(part.startswith(".") for part in path.parts[1:]):
        return False
    if path.stem.lower() in {"secret", "secrets", "credentials", "token", "tokens", "private_key", "detector"}:
        return False
    return path.suffix.lower() in DIRECTORY_SUFFIXES.get(path.parts[0], set())


def is_link(path):
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def collect_files(root):
    root = root.resolve()
    selected = {}
    for directory, directories, filenames in os.walk(root, followlinks=False):
        base = Path(directory)
        if base == root:
            directories[:] = [name for name in directories if name in DIRECTORY_SUFFIXES]
        else:
            directories[:] = [name for name in directories if name.lower() not in BLOCKED_PARTS and not name.startswith(".")]
        for name in directories:
            if is_link(base / name):
                raise ValueError(f"Release source directory must not be a link: {(base / name).relative_to(root).as_posix()}")
        for name in filenames:
            path = base / name
            relative = path.relative_to(root).as_posix()
            if not allowed(relative):
                continue
            if is_link(path) or path.resolve().parent != base.resolve():
                raise ValueError(f"Release source file must not be a link: {relative}")
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError(f"Source file exceeds the 5 MiB packaging limit: {relative}")
            selected[relative] = path.read_bytes()
    missing = sorted(REQUIRED_FILES - selected.keys())
    if missing:
        raise ValueError("Required release files are missing: " + ", ".join(missing))
    if sum(map(len, selected.values())) > MAX_RELEASE_BYTES:
        raise ValueError("Allowlisted source exceeds the 50 MiB packaging limit")
    return dict(sorted(selected.items()))


def write_member(archive, name, data):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data, compresslevel=9)


def verify_release(zip_path):
    zip_path = Path(zip_path).resolve()
    manifest_path = zip_path.with_suffix(".manifest.json")
    checksum_path = zip_path.with_suffix(".sha256")
    expected_checksums = {}
    for line in checksum_path.read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9.+_-]+)", line)
        if not match or match[2] in expected_checksums:
            raise ValueError("Malformed or duplicate release checksum entry")
        expected_checksums[match[2]] = match[1]
    expected_names = {zip_path.name, manifest_path.name}
    if set(expected_checksums) != expected_names:
        raise ValueError("Checksum file must cover exactly the ZIP and external manifest")
    for path in (zip_path, manifest_path):
        if path.stat().st_size > MAX_RELEASE_BYTES + MAX_FILE_BYTES:
            raise ValueError("Release artifact exceeds the size limit")
        if sha256(path.read_bytes()) != expected_checksums[path.name]:
            raise ValueError(f"Checksum mismatch: {path.name}")
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    version = checked_version(manifest["release_version"])
    checked_version(manifest["application_version"])
    prefix = f"provenance-lab-{version}/"
    if manifest.get("schema_version") != 1 or zip_path.name != prefix[:-1] + ".zip":
        raise ValueError("Release manifest version or filename is inconsistent")
    entries = manifest["files"]
    paths = [entry["path"] for entry in entries]
    if len(set(paths)) != len(paths) or not REQUIRED_FILES.issubset(paths) or not all(allowed(path) for path in paths):
        raise ValueError("Manifest contains duplicate, disallowed, or missing source paths")
    with zipfile.ZipFile(zip_path) as archive:
        members = archive.infolist()
        names = [member.filename for member in members]
        expected = {prefix + path for path in paths} | {prefix + MANIFEST_NAME}
        if len(set(names)) != len(names) or set(names) != expected:
            raise ValueError("ZIP has duplicate, missing, or unlisted files")
        if sum(member.file_size for member in members) > MAX_RELEASE_BYTES + MAX_FILE_BYTES:
            raise ValueError("Expanded release exceeds the size limit")
        if archive.read(prefix + MANIFEST_NAME) != manifest_bytes:
            raise ValueError("Embedded and external manifests differ")
        for entry in entries:
            data = archive.read(prefix + entry["path"])
            if len(data) != entry["size_bytes"] or sha256(data) != entry["sha256"]:
                raise ValueError(f"Packaged file failed verification: {entry['path']}")
        if archive.testzip() is not None:
            raise ValueError("ZIP integrity check failed")
    return manifest


def build_release(root, output_dir, version=None):
    root, output_dir = Path(root).resolve(), Path(output_dir).resolve()
    source_version = application_version(root)
    version = checked_version(version or source_version)
    selected = collect_files(root)
    prefix = f"provenance-lab-{version}"
    manifest = {
        "schema_version": 1, "product": "Provenance Lab",
        "release_version": version, "application_version": source_version,
        "scope": "Allowlisted source release; no runtime data, media, dependencies, or local credentials",
        "files": [{"path": path, "size_bytes": len(data), "sha256": sha256(data)} for path, data in selected.items()],
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".release-", dir=output_dir) as temporary:
        stage = Path(temporary)
        archive_path = stage / (prefix + ".zip")
        manifest_path = stage / (prefix + ".manifest.json")
        checksum_path = stage / (prefix + ".sha256")
        with zipfile.ZipFile(archive_path, "w") as archive:
            for path, data in selected.items():
                write_member(archive, prefix + "/" + path, data)
            write_member(archive, prefix + "/" + MANIFEST_NAME, manifest_bytes)
        manifest_path.write_bytes(manifest_bytes)
        checksum_path.write_text("".join(f"{sha256(path.read_bytes())}  {path.name}\n" for path in (archive_path, manifest_path)), encoding="ascii")
        verify_release(archive_path)
        for path in (archive_path, manifest_path, checksum_path):
            destination = output_dir / path.name
            if is_link(destination):
                raise ValueError(f"Release destination must not be a link: {destination.name}")
            os.replace(path, destination)
    return output_dir / (prefix + ".zip"), manifest


def self_test():
    with tempfile.TemporaryDirectory(prefix="provenance-lab-package-test-") as temporary:
        root = Path(temporary) / "source"
        for name in REQUIRED_FILES:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture\n", encoding="utf-8")
        (root / "app.py").write_text('VERSION = "1.2.3"\nraise RuntimeError("must not import")\n', encoding="utf-8")
        excluded = ["workspace/report.json", "workspace/private.py", ".venv/private.py", ".git/config",
                    "detector.json", "private.json", "BUILD_MANIFEST.json", ".env", "owned.mp4",
                    "tests/owned.png", "docs/private.mp4", "lab/__pycache__/private.py", "scripts/secrets.py"]
        included = ["detector.example.json", "LICENSE", "NOTICE", "CITATION.cff", "docs/guide.md", ".github/workflows/ci.yml"]
        for name in excluded + included:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture\n", encoding="utf-8")
        first, manifest = build_release(root, Path(temporary) / "first")
        second, _ = build_release(root, Path(temporary) / "second")
        paths = {item["path"] for item in manifest["files"]}
        if any(path in paths for path in excluded) or not set(included).issubset(paths):
            raise AssertionError("Release allowlist regression")
        if first.read_bytes() != second.read_bytes():
            raise AssertionError("Identical sources did not produce identical archives")
        first.write_bytes(first.read_bytes() + b"tampered")
        try:
            verify_release(first)
        except ValueError:
            pass
        else:
            raise AssertionError("Tampered archive passed verification")
        for unsafe in ("../1.2.3", "1.2.3/secret", "1.2.3\n"):
            try:
                checked_version(unsafe)
            except ValueError:
                continue
            raise AssertionError("Unsafe version was accepted")
    print("Release self-test passed: allowlist, reproducibility, version safety, and tamper rejection")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output-dir", type=Path, default=Path("dist"))
    parser.add_argument("--version", help="Explicit release version; default is the literal VERSION in app.py")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--verify", type=Path, metavar="ZIP", help="Verify a ZIP and its adjacent manifest/checksum files")
    modes.add_argument("--self-test", action="store_true", help="Run isolated packaging regression checks")
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test()
        elif args.verify:
            manifest = verify_release(args.verify)
            print(f"Verified {args.verify.name}: {len(manifest['files'])} source files")
        else:
            archive, manifest = build_release(Path(__file__).resolve().parents[1], args.output_dir, args.version)
            print(f"Built and verified {archive}: {len(manifest['files'])} source files")
            print(f"Manifest: {archive.with_suffix('.manifest.json')}")
            print(f"Checksums: {archive.with_suffix('.sha256')}")
    except (OSError, ValueError, KeyError, TypeError, SyntaxError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"Release failed: {exc}\n")


if __name__ == "__main__":
    main()
