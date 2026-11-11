"""Cross-platform local subprocess supervisor for Discrat.

Qt-free by design: operations are tested with temporary Python programs. The
manager never invokes a shell and never stores bot tokens in project files.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
import os
from pathlib import Path
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from typing import Optional

from .projects import Project, _validate_entrypoint
from .runtime_config import validate_variables, validate_token_alias, EnvironmentConfigError
from .python_runtime import discover_python, PythonRuntimeError


MAX_LOG_LINES = 1500
OUTPUT_CHUNK_LIMIT = 8192
ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ACTIVE = frozenset({"starting", "running", "stopping", "preparing", "installing"})


class RuntimeErrorInfo(Exception):
    """Expected runtime configuration/launch failure."""


@dataclass(frozen=True)
class RuntimeEvent:
    project_id: str
    kind: str
    message: str
    at: str


@dataclass(frozen=True)
class RuntimeState:
    project_id: str
    status: str = "stopped"
    pid: Optional[int] = None
    exit_code: Optional[int] = None
    started_at: Optional[str] = None
    connection: str = "Not verified"


@dataclass
class _Session:
    status: str = "stopped"
    process: Optional[subprocess.Popen] = None
    operation: str = ""
    exit_code: Optional[int] = None
    started_at: Optional[str] = None
    secret: str = ""
    logs: deque[str] = field(default_factory=lambda: deque(maxlen=MAX_LOG_LINES))
    restart: Optional[tuple[Project, Optional[str], dict[str, str], str]] = None
    stop_requested: bool = False


def project_python(project: Project) -> Path:
    """Virtual environment interpreter for the CURRENT operating system."""
    if os.name == "nt":
        return project.path / ".venv" / "Scripts" / "python.exe"
    return project.path / ".venv" / "bin" / "python"


def _timestamp() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S")


def _external_process_env(environment: dict[str, str]) -> dict[str, str]:
    """Undo PyInstaller-specific environment changes for bot Python processes.

    Frozen bundles can set LD_LIBRARY_PATH to their bundled Qt libraries. If a
    separate Python process inherits that directory, imports or crypto modules
    may fail to load against the host OS. Keep the original user environment.
    """
    result = dict(environment)
    if not getattr(sys, "frozen", False):
        return result
    for key in tuple(result):
        if key.startswith("_PYI_") or key.startswith("PYINSTALLER_"):
            result.pop(key, None)
    if os.name == "posix":
        original = result.pop("LD_LIBRARY_PATH_ORIG", None)
        if original is not None:
            result["LD_LIBRARY_PATH"] = original
        else:
            result.pop("LD_LIBRARY_PATH", None)
    return result


class RuntimeManager:
    """Multiple independent local bots; event queue is safe to poll from Qt."""

    def __init__(self, python_executable: str | None = None):
        try:
            self.python_executable = discover_python(configured=python_executable or "")
        except PythonRuntimeError:
            self.python_executable = None
        self._lock = threading.RLock()
        self._sessions: dict[str, _Session] = {}
        self._events: queue.Queue[RuntimeEvent] = queue.Queue(maxsize=5000)
        self._closing = False

    def _session(self, project_id: str) -> _Session:
        return self._sessions.setdefault(project_id, _Session())

    def state(self, project_id: str) -> RuntimeState:
        with self._lock:
            session = self._session(project_id)
            return RuntimeState(
                project_id, session.status,
                session.process.pid if session.process and session.process.poll() is None else None,
                session.exit_code, session.started_at,
            )

    def all_states(self) -> dict[str, RuntimeState]:
        with self._lock:
            return {project_id: self.state(project_id) for project_id in self._sessions}

    def is_active(self, project_id: str) -> bool:
        return self.state(project_id).status in ACTIVE

    def log_history(self, project_id: str) -> list[str]:
        with self._lock:
            return list(self._session(project_id).logs)

    def clear_logs(self, project_id: str) -> None:
        with self._lock:
            self._session(project_id).logs.clear()

    def poll_events(self, limit: int = 200) -> list[RuntimeEvent]:
        result = []
        for _ in range(limit):
            try:
                result.append(self._events.get_nowait())
            except queue.Empty:
                break
        return result

    def _emit(self, project_id: str, kind: str, message: str, secret: str = "") -> None:
        sanitized = ANSI_ESCAPE.sub("", message.replace(secret, "[REDACTED]") if secret else message)
        sanitized = sanitized.replace("\x00", "")
        with self._lock:
            session = self._session(project_id)
            # Sanitize again with the current session token; never expose it in logs.
            if session.secret:
                sanitized = sanitized.replace(session.secret, "[REDACTED]")
            line = f"[{_timestamp()}] {sanitized}"
            session.logs.append(line)
            event = RuntimeEvent(project_id, kind, line, _timestamp())
            try:
                self._events.put_nowait(event)
            except queue.Full:
                # A very noisy bot cannot consume unbounded GUI memory.
                try:
                    self._events.get_nowait()
                    self._events.put_nowait(event)
                except queue.Empty:
                    pass

    @staticmethod
    def _assert_project(project: Project) -> None:
        if project.missing or not project.path.is_dir():
            raise RuntimeErrorInfo("Project folder is missing. Relink it in Projects first.")
        try:
            _validate_entrypoint(project.path, project.entrypoint)
        except Exception as exc:
            raise RuntimeErrorInfo(str(exc)) from exc

    def prepare(self, project: Project) -> None:
        """Create a per-project venv asynchronously; install is a separate action."""
        self._assert_project(project)
        if not self.python_executable:
            raise RuntimeErrorInfo("No supported Python runtime found. Choose Python 3.12–3.14 in Settings → Bot Python Runtime before preparing an environment.")
        venv_python = project_python(project)
        if venv_python.is_file():
            raise RuntimeErrorInfo("A Python environment already exists for this OS. Use Install Requirements next.")
        if (project.path / ".venv").exists():
            raise RuntimeErrorInfo("An incompatible or incomplete .venv exists. Rename or remove it before preparing again.")
        self._launch(project, [self.python_executable, "-m", "venv", str(project.path / ".venv")], "preparing")

    def install_requirements(self, project: Project) -> None:
        """Explicit opt-in: pip may download packages and execute package installers."""
        self._assert_project(project)
        interpreter = project_python(project)
        if not interpreter.is_file():
            raise RuntimeErrorInfo("Prepare the Python environment before installing requirements.")
        requirements = project.path / "requirements.txt"
        if not requirements.is_file() or requirements.is_symlink():
            raise RuntimeErrorInfo("No requirements.txt file was found in this project.")
        if requirements.stat().st_size > 1024 * 1024:
            raise RuntimeErrorInfo("requirements.txt is unexpectedly large.")
        if not requirements.read_text(encoding="utf-8").strip():
            self._emit(project.id, "log", "No dependencies listed in requirements.txt; nothing to install.")
            return
        self._launch(project, [str(interpreter), "-m", "pip", "install", "-r", str(requirements)], "installing")

    def start(self, project: Project, token: Optional[str] = None,
              variables: Optional[dict[str, str]] = None,
              token_alias: str = "DISCORD_TOKEN") -> None:
        self._assert_project(project)
        interpreter = project_python(project)
        if not interpreter.is_file():
            raise RuntimeErrorInfo("Prepare the Python environment before starting the bot.")
        if project.template == "Discord Bot Starter" and not token:
            raise RuntimeErrorInfo("This Discord bot needs a token. Choose Bot Token to configure it.")
        try:
            token_alias = validate_token_alias(token_alias)
            values = validate_variables(variables or {}, token_alias=token_alias)
        except EnvironmentConfigError as exc:
            raise RuntimeErrorInfo(str(exc)) from exc
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        # Overrides may be ordinary non-secret settings, e.g. GUILD_ID.
        # These are injected only into this project's child process, not Discrat.
        env.update(values)
        # Clean an inherited alias to avoid accidentally using a different bot's token.
        env.pop(token_alias, None)
        if token:
            env["DISCORD_TOKEN"] = token
            env[token_alias] = token
        else:
            # Do not unintentionally reuse a different bot's inherited token.
            env.pop("DISCORD_TOKEN", None)
        self._launch(project, [str(interpreter), "-u", project.entrypoint], "running", env=env, secret=token or "")

    def _launch(self, project: Project, argv: list[str], operation: str,
                env: Optional[dict[str, str]] = None, secret: str = "") -> None:
        with self._lock:
            if self._closing:
                raise RuntimeErrorInfo("Discrat is closing; cannot start new operations.")
            s = self._session(project.id)
            if s.status in ACTIVE:
                raise RuntimeErrorInfo("This project's process or environment operation is already active.")
            flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
            if env is None:
                env = os.environ.copy()
                env.pop("DISCORD_TOKEN", None)
            environment = _external_process_env(env)
            # PyInstaller Windows GUI bundles alter the process-wide DLL search
            # directory; reset it while spawning the external bot interpreter.
            restore_dll_path = None
            if getattr(sys, "frozen", False) and os.name == "nt":
                try:
                    import ctypes
                    dll_api = ctypes.windll.kernel32.SetDllDirectoryW
                    restore_dll_path = (dll_api, str(getattr(sys, "_MEIPASS", "")))
                    dll_api(None)
                except (AttributeError, OSError):
                    restore_dll_path = None
            try:
                proc = subprocess.Popen(
                    argv, cwd=str(project.path), env=environment, shell=False,
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    bufsize=1, text=True, encoding="utf-8", errors="replace",
                    creationflags=flags, start_new_session=(os.name != "nt"),
                )
            except OSError as exc:
                raise RuntimeErrorInfo(f"Could not launch Python: {exc}") from exc
            finally:
                if restore_dll_path is not None:
                    dll_api, original = restore_dll_path
                    dll_api(original)
            s.process = proc
            s.operation = operation
            s.status = operation
            s.exit_code = None
            s.started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            s.secret = secret
            s.stop_requested = False
            s.restart = None
            self._emit(project.id, "status", f"{operation.capitalize()} · PID {proc.pid}")
            # A separate thread drains the pipe so noisy bots cannot deadlock.
            threading.Thread(target=self._watch, args=(project.id, proc, operation, secret), daemon=True,
                             name=f"discrat-{project.id[:8]}").start()

    def _watch(self, project_id: str, proc: subprocess.Popen, operation: str, secret: str) -> None:
        try:
            assert proc.stdout is not None
            # Bounded reads also handle malformed output with no line breaks.
            for part in iter(lambda: proc.stdout.readline(OUTPUT_CHUNK_LIMIT), ""):
                part = part.rstrip("\r\n")
                if part:
                    self._emit(project_id, "log", part, secret)
                    # Imported .env files are deliberately omitted. Point users
                    # to per-bot settings when an imported script asks for one.
                    if re.search(r"[A-Za-z_][A-Za-z0-9_]* is missing from \.env", part):
                        self._emit(project_id, "log", "Discrat tip: configure non-secret values in Bot Manager → Environment Variables…; .env files are excluded during import.", secret)
            rc = proc.wait()
        except Exception as exc:
            self._emit(project_id, "log", f"Output stream error: {type(exc).__name__}", secret)
            rc = proc.wait()
        finally:
            if proc.stdout:
                proc.stdout.close()
        pending = None
        with self._lock:
            session = self._session(project_id)
            if session.process is not proc:
                return
            requested = session.stop_requested
            pending = session.restart
            session.process = None
            session.exit_code = rc
            session.status = "stopped" if requested or rc == 0 else "crashed"
            session.secret = ""
            session.restart = None
            session.stop_requested = False
            if self._closing:
                pending = None
            result = "Stopped" if requested else (
                "Finished" if rc == 0 else f"Exited with code {rc}")
            if operation == "preparing" and rc == 0:
                result = "Python environment created; next select Install Requirements."
            elif operation == "installing" and rc == 0:
                result = "Requirements installed successfully."
            self._emit(project_id, "status", result, secret)
        if pending is not None:
            project, token, variables, alias = pending
            try:
                self.start(project, token, variables, alias)
            except RuntimeErrorInfo as exc:
                self._emit(project_id, "status", f"Restart failed: {exc}")

    @staticmethod
    def _signal_terminate(proc: subprocess.Popen) -> None:
        if proc.poll() is not None:
            return
        try:
            if os.name == "nt":
                proc.terminate()
            else:
                os.killpg(proc.pid, signal.SIGTERM)
        except (OSError, ProcessLookupError):
            pass

    @staticmethod
    def _signal_kill(proc: subprocess.Popen) -> None:
        if proc.poll() is not None:
            return
        try:
            if os.name == "nt":
                proc.kill()
            else:
                os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass

    def stop(self, project_id: str, *, cancel_restart: bool = True) -> None:
        with self._lock:
            s = self._session(project_id)
            proc = s.process
            if proc is None or proc.poll() is not None:
                if cancel_restart:
                    s.restart = None
                return
            s.stop_requested = True
            if cancel_restart:
                s.restart = None
            s.status = "stopping"
            self._emit(project_id, "status", "Stopping process…")
            self._signal_terminate(proc)
            threading.Thread(target=self._escalate, args=(proc,), daemon=True).start()

    def _escalate(self, proc: subprocess.Popen) -> None:
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self._signal_kill(proc)

    def restart(self, project: Project, token: Optional[str] = None,
                variables: Optional[dict[str, str]] = None,
                token_alias: str = "DISCORD_TOKEN") -> None:
        with self._lock:
            s = self._session(project.id)
            if s.status in {"preparing", "installing"}:
                raise RuntimeErrorInfo("Wait for environment preparation to finish before restarting.")
            if s.process and s.process.poll() is None:
                s.restart = (project, token, dict(variables or {}), token_alias)
                self.stop(project.id, cancel_restart=False)
                return
        self.start(project, token, variables, token_alias)

    def shutdown(self, timeout: float = 5.0) -> None:
        """Stop managed bots when the desktop application quits."""
        with self._lock:
            self._closing = True
            procs = [(pid, s.process) for pid, s in self._sessions.items() if s.process and s.process.poll() is None]
        for project_id, proc in procs:
            self.stop(project_id)
        deadline = time.monotonic() + timeout
        for _project_id, proc in procs:
            try:
                proc.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                self._signal_kill(proc)
        for _project_id, proc in procs:
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
