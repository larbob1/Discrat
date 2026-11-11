"""Import existing Python Discord bots without executing or modifying their source.

Zip packages and folders are treated as untrusted inputs. Import uses a newly
allocated staging directory and never overwrites an existing project.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import os
import re
import shutil
import stat
import tempfile
import uuid
import zipfile

from .projects import (
    EXCLUDE_DIRS, EXCLUDE_FILES, METADATA_FILE, Project, ProjectError,
    ProjectManager, SCHEMA_VERSION, _atomic_write_json, _next_folder,
    _slug, _utc_now, validate_name,
)

MAX_IMPORT_FILES = 5000
MAX_IMPORT_BYTES = 512 * 1024 * 1024
MAX_SINGLE_FILE = 128 * 1024 * 1024
CHUNK = 1024 * 1024
PRIVATE_FILE_EXTENSIONS = {".pem", ".p12", ".pfx", ".key"}
PRIVATE_FILE_NAMES = {"credentials.json", "service-account.json", "token.json", "secrets.json"}
SKIP_DIRS = EXCLUDE_DIRS | frozenset({".tox", ".nox", "dist", "build", "__MACOSX"})


@dataclass(frozen=True)
class ImportPreview:
    source: Path
    kind: str
    files: tuple[str, ...]
    entrypoints: tuple[str, ...]
    skipped: tuple[str, ...]
    total_bytes: int
    wrapper: str = ""


@dataclass(frozen=True)
class _ImportFile:
    relative: str
    source: Path | None
    zip_member: str | None
    size: int


def _validate_rel(value: str) -> PurePosixPath:
    if not value or value.startswith("/") or "\\" in value or ":" in value:
        raise ProjectError("Import contains an unsafe or non-portable file path.")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in value.split("/")):
        raise ProjectError("Import contains a path outside the selected bot folder.")
    for part in path.parts:
        if part.endswith((" ", ".")) or any(ord(c) < 32 or c in '<>:"|?*' for c in part):
            raise ProjectError(f"Import contains a filename unsupported on Windows: {part}")
        stem = part.split(".", 1)[0].upper()
        if stem in {"CON", "PRN", "AUX", "NUL"} or re.fullmatch(r"(?:COM|LPT)[1-9]", stem):
            raise ProjectError(f"Import contains a reserved Windows filename: {part}")
    return path


def _skip(relative: PurePosixPath) -> bool:
    parts = relative.parts
    if any(part in SKIP_DIRS for part in parts[:-1]):
        return True
    name = parts[-1]
    return (
        name in EXCLUDE_FILES or name == METADATA_FILE or name in PRIVATE_FILE_NAMES
        or name == ".env" or name.startswith(".env.")
        or name.endswith((".pyc", ".log")) or Path(name).suffix.lower() in PRIVATE_FILE_EXTENSIONS
        or name in SKIP_DIRS
    )


def _choose_entrypoints(names: list[str]) -> tuple[str, ...]:
    python = [n for n in names if n.lower().endswith(".py") and not n.endswith("/__init__.py") and n != "__init__.py"]
    if not python:
        raise ProjectError("No runnable Python files were found. Select a Python bot folder or ZIP.")
    preferred = ("main.py", "bot.py", "run.py", "app.py", "src/main.py", "src/bot.py")
    return tuple(sorted(python, key=lambda n: (preferred.index(n) if n in preferred else len(preferred), n.count("/"), n.lower())))


def _check_limits(entries: list[_ImportFile]) -> None:
    if len(entries) > MAX_IMPORT_FILES:
        raise ProjectError(f"Bot import exceeds the {MAX_IMPORT_FILES:,} file limit.")
    if sum(e.size for e in entries) > MAX_IMPORT_BYTES or any(e.size > MAX_SINGLE_FILE for e in entries):
        raise ProjectError("Bot import exceeds the size limit (512 MiB total / 128 MiB per file).")
    seen = set()
    for entry in entries:
        key = entry.relative.casefold()
        if key in seen:
            raise ProjectError(f"Duplicate file path (case-insensitive): {entry.relative}")
        seen.add(key)


def _scan_folder(source: Path) -> tuple[list[_ImportFile], list[str], str]:
    entries: list[_ImportFile] = []
    skipped: list[str] = []
    for root, dirs, files in os.walk(source, topdown=True, followlinks=False):
        base = Path(root)
        kept = []
        for name in sorted(dirs):
            p = base / name
            rel = p.relative_to(source).as_posix()
            _validate_rel(rel)
            if p.is_symlink() or _skip(PurePosixPath(rel)):
                skipped.append(rel + "/")
            else:
                kept.append(name)
        dirs[:] = kept
        for name in sorted(files):
            item = base / name
            rel = item.relative_to(source).as_posix()
            path = _validate_rel(rel)
            if item.is_symlink() or _skip(path):
                skipped.append(rel)
                continue
            if not item.is_file():
                skipped.append(rel)
                continue
            size = item.stat().st_size
            entries.append(_ImportFile(rel, item, None, size))
            if len(entries) > MAX_IMPORT_FILES:
                raise ProjectError(f"Bot import exceeds the {MAX_IMPORT_FILES:,} file limit.")
    return entries, skipped, ""


def _scan_zip(source: Path) -> tuple[list[_ImportFile], list[str], str]:
    entries = []
    skipped = []
    with zipfile.ZipFile(source) as archive:
        info = archive.infolist()
        if len(info) > MAX_IMPORT_FILES * 4:
            raise ProjectError("ZIP contains too many entries.")
        # Validate the raw paths *before* stripping an optional wrapper folder.
        nonfolders = []
        for member in info:
            raw = member.filename
            pure = _validate_rel(raw.rstrip("/"))
            mode = member.external_attr >> 16
            if (mode & 0o170000) == stat.S_IFLNK or (mode & 0o170000) not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise ProjectError("ZIP contains links or special files, which are not supported.")
            if member.flag_bits & 1:
                raise ProjectError("Encrypted ZIP archives are not supported.")
            if member.is_dir():
                continue
            nonfolders.append((member, pure))
        if not nonfolders:
            raise ProjectError("The ZIP does not contain any files.")
        # Most GitHub/download ZIPs contain one enclosing folder.
        roots = {p.parts[0] for _m, p in nonfolders}
        wrapper = next(iter(roots)) if len(roots) == 1 and all(len(p.parts) > 1 for _, p in nonfolders) else ""
        for member, pure in nonfolders:
            rel = PurePosixPath(*pure.parts[1:]) if wrapper else pure
            if _skip(rel):
                skipped.append(rel.as_posix())
                continue
            entries.append(_ImportFile(rel.as_posix(), None, member.filename, member.file_size))
            if len(entries) > MAX_IMPORT_FILES:
                raise ProjectError(f"Bot import exceeds the {MAX_IMPORT_FILES:,} file limit.")
    return entries, skipped, wrapper


def _inspect(source: Path) -> tuple[ImportPreview, list[_ImportFile]]:
    source = Path(source).expanduser().resolve()
    if source.is_dir():
        entries, skipped, wrapper = _scan_folder(source)
        kind = "folder"
    elif source.is_file() and source.suffix.lower() == ".zip":
        try:
            entries, skipped, wrapper = _scan_zip(source)
        except (zipfile.BadZipFile, OSError, EOFError) as exc:
            raise ProjectError(f"Could not inspect ZIP archive: {exc}") from exc
        kind = "zip"
    else:
        raise ProjectError("Choose an existing bot folder or .zip file.")
    _check_limits(entries)
    names = [e.relative for e in entries]
    entrypoints = _choose_entrypoints(names)
    return ImportPreview(source, kind, tuple(names), entrypoints, tuple(skipped), sum(e.size for e in entries), wrapper), entries


def inspect_bot(source: Path) -> ImportPreview:
    """Inspect a bot source; does not execute, copy or modify any source files."""
    preview, _ = _inspect(source)
    return preview


def _copy_limited(src, target: Path, expected: int) -> None:
    copied = 0
    with target.open("xb") as output:
        while True:
            chunk = src.read(CHUNK)
            if not chunk:
                break
            copied += len(chunk)
            if copied > expected or copied > MAX_SINGLE_FILE:
                raise ProjectError("An imported file exceeds its declared size.")
            output.write(chunk)
    if copied != expected:
        raise ProjectError("A source file changed during import. Try importing again.")


def import_bot(manager: ProjectManager, source: Path, name: str, entrypoint: str,
               parent: Path | None = None) -> Project:
    """Copy a Python bot to a new Discrat project; never run imported code.

    In particular, the source directory and archive are untouched. Existing
    projects are not overwritten, even on errors or cancellation.
    """
    name = validate_name(name)
    preview, entries = _inspect(source)
    if entrypoint not in preview.entrypoints:
        raise ProjectError("Choose an existing Python startup file from the import preview.")
    root = Path(parent or manager.default_project_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = _next_folder(root, _slug(name))
    stage = Path(tempfile.mkdtemp(prefix=".discrat-import-", dir=root))
    try:
        archive = zipfile.ZipFile(preview.source) if preview.kind == "zip" else None
        try:
            for entry in entries:
                dest = stage.joinpath(*PurePosixPath(entry.relative).parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists() or dest.is_symlink():
                    raise ProjectError("Duplicate destination path in imported bot.")
                if archive:
                    with archive.open(entry.zip_member) as fh:
                        _copy_limited(fh, dest, entry.size)
                else:
                    # Refuse links even if the source was changed after scanning.
                    if entry.source.is_symlink() or not entry.source.is_file():
                        raise ProjectError("A source file changed during import. Try again.")
                    with entry.source.open("rb") as fh:
                        _copy_limited(fh, dest, entry.size)
        finally:
            if archive:
                archive.close()
        now = _utc_now()
        metadata = {
            "schema_version": SCHEMA_VERSION, "id": uuid.uuid4().hex,
            "name": name, "description": "Imported Python bot (source preserved)",
            "template": "Imported Python Bot", "entrypoint": entrypoint,
            "created_at": now, "updated_at": now,
        }
        if not (stage / "requirements.txt").is_file():
            (stage / "requirements.txt").write_text("# Add your bot's Python dependencies here.\n", encoding="utf-8")
        if not (stage / ".gitignore").exists():
            (stage / ".gitignore").write_text(".venv/\n__pycache__/\n.env\n.env.*\n*.log\n", encoding="utf-8")
        _atomic_write_json(stage / METADATA_FILE, metadata)
        # Reserve the destination without replacement. shutil.copytree writes
        # only into the folder this importer successfully created.
        target = _next_folder(root, _slug(name))
        target.mkdir(exist_ok=False)
        try:
            shutil.copytree(stage, target, dirs_exist_ok=True)
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise
        try:
            return manager._register(metadata, target, now)
        except Exception:
            # Retain the copied project if the index fails. It can be opened later.
            raise ProjectError(f"Bot files were imported to {target}, but could not be indexed. Use Open Folder to register it.")
    except (zipfile.BadZipFile, EOFError) as exc:
        raise ProjectError(f"ZIP data is damaged: {exc}") from exc
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
