"""Find a *real* Python interpreter to create project virtual environments.

A PyInstaller executable is not a Python interpreter and must never be passed
``-m venv``. Discrat can run without an interpreter until the user prepares a
project. When frozen, prefer a supported system interpreter or an explicit path.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

SUPPORTED_MIN = (3, 12)
SUPPORTED_MAX_EXCLUSIVE = (3, 15)
VERSION_PATTERN = re.compile(r"^DISCRAT_PYTHON=(\d+)\.(\d+)\.(\d+)$")


class PythonRuntimeError(ValueError):
    """The selected interpreter cannot create Discrat bot environments."""


def inspect_python(candidate: str | Path, *, timeout: float = 6) -> tuple[int, int, int]:
    """Check executable identity and venv/ensurepip support without changing disk."""
    path = str(candidate)
    if not path.strip():
        raise PythonRuntimeError("Choose a Python executable.")
    try:
        completed = subprocess.run(
            [path, "-I", "-c", "import sys, venv, ensurepip; "
             "print('DISCRAT_PYTHON=' + '.'.join(map(str, sys.version_info[:3])))"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False,
            **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PythonRuntimeError("That Python interpreter could not be launched or took too long to respond.") from exc
    if completed.returncode != 0:
        raise PythonRuntimeError("This Python installation cannot provide the venv and ensurepip modules.")
    matches = [VERSION_PATTERN.fullmatch(line.strip()) for line in completed.stdout.splitlines()]
    found = next((match for match in matches if match), None)
    if found is None:
        raise PythonRuntimeError("The selected program did not identify itself as a supported Python interpreter.")
    version = tuple(int(value) for value in found.groups())
    if not (SUPPORTED_MIN <= version[:2] < SUPPORTED_MAX_EXCLUSIVE):
        raise PythonRuntimeError("Discrat currently supports Python 3.12, 3.13 or 3.14 for bot environments.")
    return version


def _windows_py_launcher() -> str | None:
    """The Windows py launcher can find installs not on PATH."""
    launcher = shutil.which("py")
    if not launcher or os.name != "nt":
        return None
    try:
        result = subprocess.run(
            [launcher, "-3", "-c", "import sys; print(sys.executable)"],
            capture_output=True, text=True, timeout=6, encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip().splitlines()[-1] if result.returncode == 0 and result.stdout.strip() else None


def discover_python(*, configured: str = "") -> str | None:
    """Return a working Python path or None (never a frozen Discrat executable).

    An explicit configured interpreter is validated strictly; a bad setting is
    not silently replaced by a different installation.
    """
    if configured.strip():
        chosen = str(Path(configured).expanduser())
        inspect_python(chosen)
        return str(Path(chosen).resolve())

    candidates: list[str] = []
    override = os.environ.get("DISCRAT_BOT_PYTHON", "").strip()
    if override:
        candidates.append(override)
    if not getattr(sys, "frozen", False):
        candidates.append(sys.executable)
    if os.name == "nt":
        names = ("python3.14", "python3.13", "python3.12", "python", "python3")
    else:
        names = ("python3.14", "python3.13", "python3.12", "python3", "python")
    candidates.extend(filter(None, (shutil.which(name) for name in names)))
    from_launcher = _windows_py_launcher()
    if from_launcher:
        candidates.append(from_launcher)

    seen: set[str] = set()
    for candidate in candidates:
        canonical = str(Path(candidate).expanduser().resolve())
        if canonical in seen:
            continue
        seen.add(canonical)
        try:
            inspect_python(candidate)
        except PythonRuntimeError:
            continue
        return canonical
    return None
