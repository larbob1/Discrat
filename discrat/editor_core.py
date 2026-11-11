"""Qt-free Python project editing services.

Files are real project files, not a copy in a database. Read/write operations
validate that paths stay inside the project and don't traverse symlinks.
Saving is atomic and protected against silent external edits.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile

from .projects import EXCLUDE_DIRS, METADATA_FILE, Project

MAX_TEXT_BYTES = 2 * 1024 * 1024
MAX_TREE_ITEMS = 1200
SUPPORTED_EXTENSIONS = {".py", ".txt", ".md", ".toml", ".json", ".yaml", ".yml", ".ini", ".cfg", ".rst"}
ALLOWED_SPECIAL = {".gitignore", ".editorconfig"}
HIDDEN_NAMES = {METADATA_FILE, ".env", ".env.local", ".env.production", ".env.development"}
WINDOWS_RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?$", re.I)


class EditorError(Exception):
    """A recoverable editor error that can be displayed to the user."""


class ExternalModificationError(EditorError):
    """Another process changed the file after it was opened."""


@dataclass(frozen=True)
class FileSnapshot:
    relative: str
    content: str
    digest: str
    newline: str = "\n"
    bom: bool = False


@dataclass(frozen=True)
class Diagnostic:
    line: int
    column: int
    message: str


def _relative(relative: str) -> PurePosixPath:
    if not isinstance(relative, str) or not relative or "\\" in relative or "\0" in relative:
        raise EditorError("Choose a valid relative file path.")
    value = PurePosixPath(relative)
    if value.is_absolute() or len(value.parts) == 0 or any(p in {".", ".."} for p in value.parts):
        raise EditorError("Files must be inside the selected project.")
    for part in value.parts:
        if (not part or part.endswith((".", " ")) or part in (EXCLUDE_DIRS | {".discrat"}) or part.startswith(".env")
            or WINDOWS_RESERVED.fullmatch(part) or any(ord(ch) < 32 or ch in '<>:"|?*' for ch in part)):
            raise EditorError("That file path is not portable or contains a protected directory.")
    if value.name in HIDDEN_NAMES or (value.suffix.lower() not in SUPPORTED_EXTENSIONS and value.name not in ALLOWED_SPECIAL):
        raise EditorError("Only editable text/code files are supported. Project metadata and secrets are protected.")
    return value


def _path(project: Project, relative: str, *, existing: bool) -> Path:
    if project.missing or not project.path.is_dir():
        raise EditorError("The project folder is missing.")
    name = _relative(relative)
    root = project.path.resolve()
    candidate = root.joinpath(*name.parts)
    # No symlink anywhere in the path; prevents editing files outside the project
    # and avoids ambiguous targets even if a symlink points back inside the root.
    current = root
    for part in name.parts:
        current = current / part
        if current.is_symlink():
            raise EditorError("Editing through symbolic links is disabled.")
    if not candidate.resolve().is_relative_to(root):
        raise EditorError("File escapes the project directory.")
    if existing and not candidate.is_file():
        raise EditorError(f"File not found: {relative}")
    return candidate


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _decode(data: bytes) -> tuple[str, str, bool]:
    if b"\0" in data:
        raise EditorError("Binary files cannot be opened in the Python editor.")
    bom = data.startswith(b"\xef\xbb\xbf")
    try:
        raw = data.decode("utf-8-sig" if bom else "utf-8")
    except UnicodeDecodeError as exc:
        raise EditorError("File is not UTF-8 text. Convert it to UTF-8 before editing.") from exc
    newline = "\r\n" if "\r\n" in raw else ("\r" if "\r" in raw else "\n")
    return raw.replace("\r\n", "\n").replace("\r", "\n"), newline, bom


def read_text(project: Project, relative: str) -> FileSnapshot:
    target = _path(project, relative, existing=True)
    if target.stat().st_size > MAX_TEXT_BYTES:
        raise EditorError("File is larger than the 2 MiB editor limit.")
    data = target.read_bytes()
    if len(data) > MAX_TEXT_BYTES:
        raise EditorError("File is larger than the 2 MiB editor limit.")
    content, newline, bom = _decode(data)
    return FileSnapshot(relative, content, _digest(data), newline, bom)


def save_text(project: Project, snapshot: FileSnapshot, new_content: str) -> FileSnapshot:
    target = _path(project, snapshot.relative, existing=True)
    if not isinstance(new_content, str):
        raise EditorError("File contents must be text.")
    new_bytes = new_content.replace("\r\n", "\n").replace("\r", "\n").replace("\n", snapshot.newline).encode("utf-8")
    if snapshot.bom:
        new_bytes = b"\xef\xbb\xbf" + new_bytes
    if len(new_bytes) > MAX_TEXT_BYTES:
        raise EditorError("Changes exceed the 2 MiB editor file limit.")
    if not snapshot.digest or _digest(target.read_bytes()) != snapshot.digest:
        raise ExternalModificationError("This file changed on disk since it was opened. Reload it, or copy your edits elsewhere before continuing.")
    mode = stat.S_IMODE(target.stat().st_mode)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=target.parent, prefix=".discrat-save-", suffix=".tmp", delete=False) as handle:
            temp_path = Path(handle.name)
            handle.write(new_bytes)
            handle.flush()
            os.fsync(handle.fileno())
        temp_path.chmod(mode)
        # Recheck before replacing (a separate process may have modified it
        # since the first check). A shared lock would be needed for a fully
        # transactional save across external programs.
        if _digest(target.read_bytes()) != snapshot.digest:
            raise ExternalModificationError("File changed on disk while saving; no changes were overwritten.")
        os.replace(temp_path, target)
        return FileSnapshot(snapshot.relative, new_content.replace("\r\n", "\n").replace("\r", "\n"), _digest(new_bytes), snapshot.newline, snapshot.bom)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def create_file(project: Project, relative: str) -> FileSnapshot:
    target = _path(project, relative, existing=False)
    if target.exists() or target.is_symlink():
        raise EditorError("A file or folder already exists at that location.")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Recheck parents after mkdir; never write through a symlink.
    target = _path(project, relative, existing=False)
    try:
        with target.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write("")
    except FileExistsError as exc:
        raise EditorError("A file already exists at that location.") from exc
    return read_text(project, relative)


def list_editable_files(project: Project) -> list[str]:
    if project.missing or not project.path.is_dir():
        return []
    root = project.path.resolve()
    collected: list[str] = []
    for directory, dirs, filenames in os.walk(root, followlinks=False):
        depth = len(Path(directory).relative_to(root).parts)
        dirs[:] = [d for d in sorted(dirs, key=str.casefold)
                   if d not in (EXCLUDE_DIRS | {".discrat"}) and not d.startswith(".env")
                   and not (Path(directory) / d).is_symlink() and depth < 9]
        for name in sorted(filenames, key=str.casefold):
            if len(collected) >= MAX_TREE_ITEMS:
                return collected
            path = Path(directory) / name
            if path.is_symlink():
                continue
            relative = path.relative_to(root).as_posix()
            try:
                _relative(relative)
            except EditorError:
                continue
            collected.append(relative)
    return collected


def validate_python(content: str, filename: str = "<editor>") -> list[Diagnostic]:
    try:
        ast.parse(content, filename=filename)
    except (SyntaxError, ValueError) as exc:
        if isinstance(exc, SyntaxError):
            return [Diagnostic(exc.lineno or 1, exc.offset or 1, exc.msg or "Syntax error")]
        return [Diagnostic(1, 1, str(exc))]
    return []


def format_python(content: str) -> str:
    try:
        import black
    except ImportError as exc:
        raise EditorError("Black formatter is not installed in the Discrat application environment.") from exc
    try:
        return black.format_str(content, mode=black.Mode())
    except (black.InvalidInput, ValueError) as exc:
        raise EditorError(f"Cannot format Python: {exc}") from exc
