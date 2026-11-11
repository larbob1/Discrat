"""Local bot projects: real folders, safe metadata, SQLite index, backups and trash.

This module deliberately has no Qt imports, so it can be tested headlessly on
Windows and Linux and reused by later editor/runtime releases.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import tempfile
import unicodedata
from uuid import uuid4
import zipfile


SCHEMA_VERSION = 1
METADATA_FILE = "discrat.json"
TEMPLATES = ("Blank Python", "Discord Bot Starter", "Imported Python Bot")
NEW_PROJECT_TEMPLATES = TEMPLATES[:2]
EXCLUDE_DIRS = frozenset({".venv", "venv", "__pycache__", ".git", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".idea"})
EXCLUDE_FILES = frozenset({".DS_Store", "Thumbs.db"})
MAX_BACKUP_BYTES = 256 * 1024 * 1024
MAX_BACKUP_FILES = 5000
MAX_METADATA_BYTES = 128 * 1024


class ProjectError(Exception):
    """Expected validation or filesystem failure suitable for UI display."""


@dataclass(frozen=True)
class Project:
    id: str
    name: str
    path: Path
    template: str
    description: str
    entrypoint: str
    created_at: str
    updated_at: str
    last_opened: str
    missing: bool = False


@dataclass(frozen=True)
class TrashedProject:
    id: str
    name: str
    original_path: Path
    trash_path: Path
    deleted_at: str


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_name(name: str) -> str:
    if not isinstance(name, str):
        raise ProjectError("Project name must be text.")
    cleaned = name.strip()
    if not cleaned or len(cleaned) > 64:
        raise ProjectError("Project name must be between 1 and 64 characters.")
    if cleaned.endswith(".") or any(ord(c) < 32 or c in '<>:"/\\|?*' for c in cleaned):
        raise ProjectError("Project name contains characters that are not portable across Windows and Linux.")
    stem = cleaned.split(".", 1)[0].upper()
    if stem in {"CON", "PRN", "AUX", "NUL"} or re.fullmatch(r"(?:COM|LPT)[1-9]", stem):
        raise ProjectError("That name is reserved on Windows.")
    return cleaned


def _slug(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name)
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    return (slug[:48].rstrip("-") or "project")


def _next_folder(parent: Path, base: str) -> Path:
    candidate = parent / base
    counter = 2
    while candidate.exists() or candidate.is_symlink():
        candidate = parent / f"{base}-{counter}"
        counter += 1
    return candidate


def _atomic_write_json(path: Path, payload: dict) -> None:
    contents = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    handle = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".discrat-", suffix=".tmp", delete=False) as file:
            handle = Path(file.name)
            file.write(contents)
            file.flush()
            os.fsync(file.fileno())
        os.replace(handle, path)
        if os.name == "posix":
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if handle is not None:
            handle.unlink(missing_ok=True)


def _read_metadata(folder: Path) -> dict:
    path = folder / METADATA_FILE
    if path.is_symlink() or not path.is_file():
        raise ProjectError(f"Not a Discrat project: {folder}\nNo {METADATA_FILE} file was found.")
    if path.stat().st_size > MAX_METADATA_BYTES:
        raise ProjectError("Project metadata is unexpectedly large.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError, OSError) as exc:
        raise ProjectError(f"Could not read project metadata: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise ProjectError("Unsupported project metadata version. This release supports version 1.")
    if not isinstance(data.get("id"), str) or not re.fullmatch(r"[0-9a-f]{32}", data["id"]):
        raise ProjectError("Project metadata has an invalid identifier.")
    validate_name(data.get("name"))
    if not isinstance(data.get("description", ""), str):
        raise ProjectError("Project metadata has an invalid description.")
    if data.get("template", "Blank Python") not in TEMPLATES:
        raise ProjectError("Project metadata has an unsupported template.")
    entrypoint = data.get("entrypoint", "main.py")
    if not isinstance(entrypoint, str) or not entrypoint or "\\" in entrypoint:
        raise ProjectError("Project metadata has an invalid entry point.")
    relative = PurePosixPath(entrypoint)
    if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".py":
        raise ProjectError("Project metadata has an invalid entry point.")
    return data


def _validate_entrypoint(folder: Path, filename: str) -> str:
    if not isinstance(filename, str) or not filename or "\\" in filename:
        raise ProjectError("Entry point must be a relative Python file path.")
    relative = PurePosixPath(filename)
    if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".py":
        raise ProjectError("Entry point must be a Python file inside the project.")
    resolved = (folder / filename).resolve()
    if not resolved.is_relative_to(folder.resolve()) or not resolved.is_file():
        raise ProjectError("The selected Python entry point is missing or outside the project.")
    return filename


def _template_main(template: str) -> str:
    if template == "Blank Python":
        return '"""Discrat bot project. Add your code here."""\n\n\nif __name__ == "__main__":\n    print("Your bot project is ready for editing.")\n'
    return '''"""A starter Discord bot. Configure DISCORD_TOKEN before running."""
import os
import discord
from discord import app_commands


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        await self.tree.sync()


bot = Bot()


@bot.tree.command(name="hello", description="Say hello")
async def hello(interaction: discord.Interaction):
    await interaction.response.send_message("Hello from Discrat!")


if __name__ == "__main__":
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        raise SystemExit("DISCORD_TOKEN has not been configured.")
    bot.run(token)
'''


def _ignore_copy(directory: str, names: list[str]) -> set[str]:
    excluded = set()
    for name in names:
        p = Path(directory) / name
        if p.is_symlink() or (p.is_dir() and name in EXCLUDE_DIRS) or (
            p.is_file() and (name in EXCLUDE_FILES or name == ".env" or name.startswith(".env.") or name.endswith((".log", ".pyc")))
        ):
            excluded.add(name)
    return excluded


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class ProjectManager:
    def __init__(self, data_dir: Path, default_project_dir: Path):
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.default_project_dir = Path(default_project_dir).expanduser().resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "projects.sqlite3"
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
                template TEXT NOT NULL, last_opened TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS trash (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, original_path TEXT NOT NULL,
                trash_path TEXT NOT NULL, deleted_at TEXT NOT NULL)""")

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA busy_timeout=10000")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _register(self, data: dict, folder: Path, timestamp: str | None = None):
        time = timestamp or _utc_now()
        with self._db() as db:
            existing = db.execute("SELECT path FROM projects WHERE id=?", (data["id"],)).fetchone()
            if existing and Path(existing["path"]).resolve() != folder.resolve() and Path(existing["path"]).exists():
                raise ProjectError("This project ID is already registered at a different location. Use Duplicate instead of copying the folder manually.")
            occupant = db.execute("SELECT id FROM projects WHERE path=?", (str(folder),)).fetchone()
            if occupant and occupant["id"] != data["id"]:
                db.execute("DELETE FROM projects WHERE path=?", (str(folder),))
            db.execute("""INSERT INTO projects (id, path, name, template, last_opened)
                VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                path=excluded.path, name=excluded.name, template=excluded.template,
                last_opened=excluded.last_opened""",
                (data["id"], str(folder), data["name"], data["template"], time))
        return self.get(data["id"])

    def create(self, name: str, template: str = "Blank Python", parent: Path | None = None) -> Project:
        name = validate_name(name)
        if template not in NEW_PROJECT_TEMPLATES:
            raise ProjectError("Unknown project template.")
        root = Path(parent or self.default_project_dir).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        folder = _next_folder(root, _slug(name))
        folder.mkdir(exist_ok=False)
        now = _utc_now()
        data = {
            "schema_version": SCHEMA_VERSION, "id": uuid4().hex,
            "name": name, "description": "", "template": template,
            "entrypoint": "main.py", "created_at": now, "updated_at": now,
        }
        try:
            (folder / "main.py").write_text(_template_main(template), encoding="utf-8")
            (folder / "requirements.txt").write_text("discord.py>=2.4,<3\n" if template == "Discord Bot Starter" else "", encoding="utf-8")
            (folder / ".gitignore").write_text(".venv/\n__pycache__/\n.env\n.env.*\n*.log\n", encoding="utf-8")
            _atomic_write_json(folder / METADATA_FILE, data)
            return self._register(data, folder, now)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    def open(self, folder: Path) -> Project:
        folder = Path(folder).expanduser().resolve()
        if not folder.is_dir():
            raise ProjectError("Project folder does not exist.")
        data = _read_metadata(folder)
        return self._register(data, folder)

    def get(self, project_id: str) -> Project:
        with self._db() as db:
            row = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            raise ProjectError("Project was not found in Discrat.")
        folder = Path(row["path"])
        data = None
        if folder.is_dir():
            try:
                data = _read_metadata(folder)
                if data["id"] != project_id:
                    data = None
            except ProjectError:
                # Keep malformed projects in the index so they can be removed.
                data = None
        return Project(
            id=project_id, name=data["name"] if data else row["name"],
            path=folder, template=data.get("template", "Blank Python") if data else row["template"],
            description=data.get("description", "") if data else "",
            entrypoint=data.get("entrypoint", "main.py") if data else "main.py",
            created_at=data.get("created_at", "") if data else "",
            updated_at=data.get("updated_at", "") if data else "",
            last_opened=row["last_opened"], missing=data is None,
        )

    def list_projects(self) -> list[Project]:
        with self._db() as db:
            ids = [r["id"] for r in db.execute("SELECT id FROM projects ORDER BY last_opened DESC, name COLLATE NOCASE")]
        result = []
        for project_id in ids:
            try:
                result.append(self.get(project_id))
            except ProjectError:
                # Still show a corrupt or moved project so it can be removed/relinked.
                with self._db() as db:
                    row = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
                if row:
                    result.append(Project(project_id, row["name"], Path(row["path"]), row["template"], "", "main.py", "", "", row["last_opened"], True))
        return result

    def rename(self, project_id: str, new_name: str) -> Project:
        name = validate_name(new_name)
        project = self.get(project_id)
        if project.missing:
            raise ProjectError("Cannot rename a missing project.")
        data = _read_metadata(project.path)
        data["name"] = name
        data["updated_at"] = _utc_now()
        _atomic_write_json(project.path / METADATA_FILE, data)
        with self._db() as db:
            db.execute("UPDATE projects SET name=? WHERE id=?", (name, project_id))
        return self.get(project_id)

    def update_settings(self, project_id: str, description: str, entrypoint: str) -> Project:
        project = self.get(project_id)
        if project.missing:
            raise ProjectError("Cannot modify a missing project.")
        if not isinstance(description, str) or len(description) > 2000:
            raise ProjectError("Description must be 2,000 characters or fewer.")
        valid_entrypoint = _validate_entrypoint(project.path, entrypoint)
        data = _read_metadata(project.path)
        data.update(description=description, entrypoint=valid_entrypoint, updated_at=_utc_now())
        _atomic_write_json(project.path / METADATA_FILE, data)
        return self.get(project_id)

    def duplicate(self, project_id: str, new_name: str | None = None) -> Project:
        project = self.get(project_id)
        if project.missing:
            raise ProjectError("Cannot duplicate a missing project.")
        name = validate_name(new_name or (project.name + " Copy"))
        target = _next_folder(project.path.parent, _slug(name))
        # Reserve the destination before copying. If another process creates the
        # same folder, we must not delete its contents during error cleanup.
        target.mkdir(exist_ok=False)
        try:
            shutil.copytree(project.path, target, ignore=_ignore_copy, symlinks=False, dirs_exist_ok=True)
            data = _read_metadata(target)
            now = _utc_now()
            data.update(id=uuid4().hex, name=name, created_at=now, updated_at=now)
            _atomic_write_json(target / METADATA_FILE, data)
            return self._register(data, target, now)
        except Exception:
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
            raise

    def remove_from_list(self, project_id: str) -> None:
        with self._db() as db:
            result = db.execute("DELETE FROM projects WHERE id=?", (project_id,))
        if result.rowcount == 0:
            raise ProjectError("Project was not found in Discrat.")

    def move_to_trash(self, project_id: str) -> TrashedProject:
        project = self.get(project_id)
        if project.missing:
            raise ProjectError("Project folder is missing. Use Remove from List instead.")
        trash_dir = self.data_dir / "trash"
        trash_dir.mkdir(parents=True, exist_ok=True)
        destination = trash_dir / f"{project.id}-{uuid4().hex[:8]}"
        if project.path == self.data_dir or self.data_dir.is_relative_to(project.path):
            raise ProjectError("Cannot trash a folder containing Discrat's application data.")
        shutil.move(str(project.path), str(destination))
        deleted_at = _utc_now()
        try:
            with self._db() as db:
                db.execute("""INSERT INTO trash(id,name,original_path,trash_path,deleted_at)
                    VALUES (?,?,?,?,?)""", (project.id, project.name, str(project.path), str(destination), deleted_at))
                db.execute("DELETE FROM projects WHERE id=?", (project.id,))
        except Exception:
            shutil.move(str(destination), str(project.path))
            raise
        return TrashedProject(project.id, project.name, project.path, destination, deleted_at)

    def list_trash(self) -> list[TrashedProject]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM trash ORDER BY deleted_at DESC").fetchall()
        return [TrashedProject(r["id"], r["name"], Path(r["original_path"]), Path(r["trash_path"]), r["deleted_at"]) for r in rows]

    def restore_from_trash(self, project_id: str) -> Project:
        with self._db() as db:
            row = db.execute("SELECT * FROM trash WHERE id=?", (project_id,)).fetchone()
        if row is None:
            raise ProjectError("Deleted project was not found.")
        original, trashed = Path(row["original_path"]), Path(row["trash_path"])
        if original.exists() or original.is_symlink():
            raise ProjectError(f"Cannot restore: destination already exists: {original}")
        if not trashed.is_dir():
            raise ProjectError("Project trash folder is missing.")
        data = _read_metadata(trashed)
        if data["id"] != project_id:
            raise ProjectError("Trash entry does not match project metadata.")
        original.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(trashed), str(original))
        try:
            with self._db() as db:
                db.execute("DELETE FROM trash WHERE id=?", (project_id,))
                db.execute("INSERT INTO projects(id,path,name,template,last_opened) VALUES(?,?,?,?,?)",
                           (project_id, str(original), data["name"], data["template"], _utc_now()))
        except Exception:
            shutil.move(str(original), str(trashed))
            raise
        return self.get(project_id)

    def _backups_folder(self, project_id: str) -> Path:
        return self.data_dir / "backups" / project_id

    def list_backups(self, project_id: str) -> list[Path]:
        directory = self._backups_folder(project_id)
        return sorted((p for p in directory.glob("*.zip") if p.is_file() and p.with_suffix(".sha256").is_file()), reverse=True) if directory.is_dir() else []

    def create_backup(self, project_id: str) -> Path:
        project = self.get(project_id)
        if project.missing:
            raise ProjectError("Cannot back up a missing project.")
        if self.data_dir == project.path or self.data_dir.is_relative_to(project.path):
            raise ProjectError("Cannot create a backup of a folder containing Discrat application data.")
        backup_dir = self._backups_folder(project.id)
        backup_dir.mkdir(parents=True, exist_ok=True)
        archive = backup_dir / f"{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:8]}.zip"
        size = 0
        count = 0
        try:
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
                for parent, dirs, files in os.walk(project.path, followlinks=False):
                    dirs[:] = [d for d in sorted(dirs) if d not in EXCLUDE_DIRS and not (Path(parent) / d).is_symlink()]
                    for name in sorted(files):
                        file = Path(parent) / name
                        if name in EXCLUDE_FILES or name == ".env" or name.startswith(".env.") or name.endswith((".log", ".pyc")) or file.is_symlink():
                            continue
                        file_size = file.stat().st_size
                        count += 1
                        size += file_size
                        if count > MAX_BACKUP_FILES or size > MAX_BACKUP_BYTES:
                            raise ProjectError("Project exceeds the backup limit (5,000 files or 256 MiB). Remove generated assets or use an external backup tool.")
                        zf.write(file, arcname=file.relative_to(project.path).as_posix())
            digest = _sha256_file(archive)
            (archive.with_suffix(".sha256")).write_text(digest + "\n", encoding="ascii")
            return archive
        except Exception:
            archive.unlink(missing_ok=True)
            archive.with_suffix(".sha256").unlink(missing_ok=True)
            raise

    def restore_backup(self, project_id: str, archive: Path) -> Project:
        project = self.get(project_id)
        if project.missing:
            raise ProjectError("Cannot restore a missing project.")
        archive = Path(archive).resolve()
        if archive not in self.list_backups(project.id):
            raise ProjectError("Select a backup created by Discrat for this project.")
        expected = archive.with_suffix(".sha256").read_text(encoding="ascii").strip()
        if _sha256_file(archive) != expected:
            raise ProjectError("Backup checksum does not match. The backup may be damaged.")
        staging = Path(tempfile.mkdtemp(prefix=".discrat-restore-", dir=project.path.parent))
        previous = project.path.parent / f".discrat-pre-restore-{uuid4().hex}"
        old_moved = False
        try:
            with zipfile.ZipFile(archive) as zf:
                size = 0
                names = set()
                for item in zf.infolist():
                    candidate = PurePosixPath(item.filename)
                    if (not item.filename or item.filename.startswith("/") or "\\" in item.filename
                        or ".." in candidate.parts or ":" in item.filename or item.filename in names
                        or ((item.external_attr >> 16) & 0o170000) == 0o120000):
                        raise ProjectError("Unsafe file path or link in backup.")
                    names.add(item.filename)
                    size += item.file_size
                    if size > MAX_BACKUP_BYTES or len(names) > MAX_BACKUP_FILES:
                        raise ProjectError("Backup exceeds supported size limits.")
                zf.extractall(staging)
            data = _read_metadata(staging)
            if data["id"] != project.id:
                raise ProjectError("Backup belongs to a different project.")
            # Back up the current state so a restore is always reversible.
            self.create_backup(project.id)
            os.replace(project.path, previous)
            old_moved = True
            os.replace(staging, project.path)
            old_moved = False
            try:
                shutil.rmtree(previous)
            except OSError:
                # The new project has already been restored. Keep the old copy
                # rather than reporting a failure after the successful swap.
                pass
            return self.get(project_id)
        except Exception:
            if old_moved:
                os.replace(previous, project.path)
            raise
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
