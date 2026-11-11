"""Non-executing, Qt-free project diagnostics for the desktop bot studio.

The checker never imports or runs user Python and intentionally ignores .env,
virtual environments, hidden control files and symlinks. Reports contain
locations/messages, not source text or credential values.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import os

from .projects import Project, EXCLUDE_DIRS
from .editor_core import EditorError, read_text
from .visual_core import (
    GENERATED_FILE, MANIFEST_FILE, WORKSPACE_DIR, WORKSPACE_FILE,
    VisualError, load_workspace, compile_workspace,
)
from .block_library import load_library

MAX_FILES = 250
MAX_OUTPUT = 250
MAX_TOTAL_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class Issue:
    severity: str  # error, warning, info
    code: str
    message: str
    path: str = ""
    line: int = 0
    column: int = 0


@dataclass(frozen=True)
class HealthReport:
    issues: tuple[Issue, ...]
    files_checked: int

    @property
    def errors(self) -> int:
        return sum(item.severity == "error" for item in self.issues)

    @property
    def warnings(self) -> int:
        return sum(item.severity == "warning" for item in self.issues)


def check_project(project: Project) -> HealthReport:
    """Read-only, bounded checks for Python, entrypoint and saved blocks."""
    if project.missing or not project.path.is_dir() or project.path.is_symlink():
        return HealthReport((Issue("error", "missing-project", "Project directory is unavailable."),), 0)
    root = project.path.resolve()
    issues: list[Issue] = []
    count = 0
    has_entry = False
    truncated = False
    bytes_checked = 0
    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDE_DIRS and d != WORKSPACE_DIR
                         and not (Path(folder) / d).is_symlink())
        for filename in sorted(files):
            if not filename.endswith(".py"):
                continue
            path = Path(folder) / filename
            if path.is_symlink():
                issues.append(Issue("warning", "symlink", "Symbolic-link source was not inspected.",
                                    path.relative_to(root).as_posix()))
                continue
            if count >= MAX_FILES:
                truncated = True
                break
            relative = path.relative_to(root).as_posix()
            try:
                file_size = path.stat().st_size
            except OSError as exc:
                issues.append(Issue("warning", "unreadable-python", str(exc), relative))
                continue
            if bytes_checked + file_size > MAX_TOTAL_BYTES:
                truncated = True
                break
            bytes_checked += file_size
            if relative == project.entrypoint:
                has_entry = True
            count += 1
            try:
                snapshot = read_text(project, relative)
                ast.parse(snapshot.content, filename=relative)
            except SyntaxError as exc:
                issues.append(Issue("error", "syntax", exc.msg, relative,
                                    exc.lineno or 0, exc.offset or 0))
            except (EditorError, OSError, UnicodeError) as exc:
                issues.append(Issue("warning", "unreadable-python", str(exc), relative))
            if len(issues) >= MAX_OUTPUT:
                truncated = True
                break
        if truncated:
            break

    # Verify the configured startup path against the same safe-file policy as the editor.
    if not has_entry:
        try:
            read_text(project, project.entrypoint)
        except (EditorError, OSError) as exc:
            issues.append(Issue("error", "entrypoint", f"Startup file is missing or unsafe: {exc}", project.entrypoint))
        else:
            # Non-.py entrypoints should not be executed as bot scripts.
            if not project.entrypoint.endswith(".py"):
                issues.append(Issue("error", "entrypoint-type", "Startup file must be a Python (.py) file.", project.entrypoint))
    if not project.entrypoint.endswith(".py") and not any(i.code == "entrypoint-type" for i in issues):
        issues.append(Issue("error", "entrypoint-type", "Startup file must end in .py.", project.entrypoint))
    if truncated:
        issues.append(Issue("warning", "scan-limit", f"Inspection stopped at the safe scan limit ({MAX_FILES} files, {MAX_OUTPUT} issues or 16 MiB)."))

    requirements = root / "requirements.txt"
    if requirements.is_symlink():
        issues.append(Issue("warning", "requirements-symlink", "requirements.txt is a symbolic link and was not inspected.", "requirements.txt"))
    elif not requirements.is_file() and project.template != "Blank Python":
        issues.append(Issue("warning", "requirements-missing", "No requirements.txt found; imported bots may need dependencies installed.", "requirements.txt"))

    visual_dir = root / WORKSPACE_DIR
    workspace_path = visual_dir / WORKSPACE_FILE
    if visual_dir.is_symlink():
        issues.append(Issue("error", "workspace-symlink", "Visual workspace folder is a symbolic link.", WORKSPACE_DIR))
    elif workspace_path.exists() or workspace_path.is_symlink():
        try:
            state, _ = load_workspace(project)
            library, _ = load_library(project)
            compile_workspace(state, library)
        except (VisualError, OSError, ValueError, TypeError) as exc:
            issues.append(Issue("error", "visual-workspace", f"Saved Blockly workspace cannot generate Python: {exc}",
                                f"{WORKSPACE_DIR}/{WORKSPACE_FILE}"))
        else:
            generated = root / GENERATED_FILE
            manifest_path = visual_dir / MANIFEST_FILE
            if not generated.exists():
                issues.append(Issue("warning", "visual-not-generated", "Blocks are saved, but visual_bot.py has not been generated.", GENERATED_FILE))
            elif generated.is_symlink() or not generated.is_file():
                issues.append(Issue("error", "visual-output-unsafe", "Generated Python path is not a regular file.", GENERATED_FILE))
            elif not manifest_path.is_file() or manifest_path.is_symlink():
                issues.append(Issue("warning", "visual-untracked", "Visual output is not tracked by a generation manifest.", GENERATED_FILE))
            else:
                try:
                    if manifest_path.stat().st_size > 16_384:
                        raise ValueError("manifest too large")
                    data = json.loads(manifest_path.read_text(encoding="utf-8"))
                    recorded = data.get("generated_sha256")
                    if not isinstance(recorded, str) or len(recorded) != 64:
                        raise ValueError("invalid generated file checksum")
                    if generated.stat().st_size > 512 * 1024:
                        raise ValueError("generated file exceeds size limit")
                    actual = hashlib.sha256(generated.read_bytes()).hexdigest()
                    if actual != recorded:
                        issues.append(Issue("warning", "visual-modified", "Generated Python was changed outside Blockly; regeneration will refuse to overwrite it.", GENERATED_FILE))
                except (OSError, ValueError, TypeError) as exc:
                    issues.append(Issue("warning", "visual-manifest", f"Generated-file manifest could not be verified: {exc}", GENERATED_FILE))

    return HealthReport(tuple(issues), count)
