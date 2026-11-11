"""Per-project non-secret runtime environment configuration.

Stored in Discrat's application data directory, never in the imported bot's
source tree or exported project archives. Passwords, tokens, and other secrets
must go through a credential vault, not this unencrypted SQLite database.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sqlite3

VAR_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
PROJECT_ID = re.compile(r"[0-9a-f]{32}\Z")
MAX_VARIABLES = 64
MAX_VALUE_LENGTH = 4096
# Protect subprocess configuration and explicit secret-like variable names.
BLOCKED_EXACT = frozenset({
    "PATH", "PATHEXT", "HOME", "USERPROFILE", "COMSPEC", "SYSTEMROOT",
    "TMP", "TEMP", "TMPDIR", "LD_PRELOAD", "LD_LIBRARY_PATH", "DYLD_INSERT_LIBRARIES",
    "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONINSPECT", "PYTHONBREAKPOINT",
    "VIRTUAL_ENV", "PYTHONUNBUFFERED", "DISCORD_TOKEN", "PIP_CONFIG_FILE",
})
SECRET_MARKERS = ("TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL", "PRIVATE_KEY", "API_KEY", "AUTHORIZATION", "COOKIE")


class EnvironmentConfigError(ValueError):
    """Invalid or potentially unsafe persistent environment configuration."""


def valid_variable_name(name: str) -> str:
    if not isinstance(name, str) or not VAR_NAME.fullmatch(name) or len(name) > 128:
        raise EnvironmentConfigError("Variable names must contain only letters, numbers, and underscores, starting with a letter or underscore.")
    return name


def parse_variable_entry(name_text: str, value_text: str) -> tuple[str, str]:
    """Parse NAME and VALUE fields, also accepting pasted ``NAME=value``.

    This is deliberately a single assignment, not a .env-file parser: secrets
    must never be stored by the ordinary variable persistence layer.
    """
    if not isinstance(name_text, str) or not isinstance(value_text, str):
        raise EnvironmentConfigError("Enter text for the variable name and value.")
    if any(ch in name_text or ch in value_text for ch in ("\0", "\n", "\r")):
        raise EnvironmentConfigError("Enter only one NAME=value assignment at a time (no newlines).")
    name = name_text.strip()
    value = value_text
    if "=" in name:
        name, inline_value = name.split("=", 1)
        name = name.strip()
        inline_value = inline_value.strip()
        if inline_value and value:
            raise EnvironmentConfigError(
                "Value entered twice. Use NAME=value in the name box, or enter the name and value separately."
            )
        if inline_value:
            value = inline_value
    valid_variable_name(name)
    return name, value


def validate_variables(values: dict[str, str], *, token_alias: str = "DISCORD_TOKEN") -> dict[str, str]:
    if not isinstance(values, dict) or len(values) > MAX_VARIABLES:
        raise EnvironmentConfigError(f"Use no more than {MAX_VARIABLES} environment variables.")
    token_alias = valid_variable_name(token_alias)
    result: dict[str, str] = {}
    seen = set()
    for name, value in values.items():
        valid_variable_name(name)
        upper = name.upper()
        if upper in seen:
            raise EnvironmentConfigError(f"Duplicate variable name: {name}")
        seen.add(upper)
        if upper in BLOCKED_EXACT or upper.startswith(("PYTHON", "PIP_", "LD_", "DYLD_")):
            raise EnvironmentConfigError(f"{name} is managed by the operating system or Discrat and cannot be overridden here.")
        if any(marker in upper for marker in SECRET_MARKERS) or upper.endswith("_KEY"):
            raise EnvironmentConfigError(f"{name} looks like a secret. Do not store credentials as ordinary variables. Use Bot Token for Discord tokens.")
        if upper == token_alias.upper():
            raise EnvironmentConfigError(f"{name} is already reserved as the Discord token variable.")
        if not isinstance(value, str) or len(value) > MAX_VALUE_LENGTH or "\0" in value or "\n" in value or "\r" in value:
            raise EnvironmentConfigError(f"{name} must have a single-line text value no longer than {MAX_VALUE_LENGTH} characters.")
        result[name] = value
    return result


def validate_token_alias(name: str) -> str:
    valid_variable_name(name)
    upper = name.upper()
    if upper != "DISCORD_TOKEN" and (
        upper in BLOCKED_EXACT or upper.startswith(("PYTHON", "PIP_", "LD_", "DYLD_"))
    ):
        raise EnvironmentConfigError("This token variable name is reserved for the operating system or Discrat.")
    return name


@dataclass(frozen=True)
class BotEnvironment:
    variables: dict[str, str] = field(default_factory=dict)
    token_alias: str = "DISCORD_TOKEN"


class EnvironmentStore:
    """SQLite-backed config; intentionally limited to non-sensitive values."""

    def __init__(self, data_dir: Path):
        data_dir = Path(data_dir).expanduser().resolve()
        data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = data_dir / "runtime_environment.sqlite3"
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS bot_environment (
                project_id TEXT PRIMARY KEY,
                variables_json TEXT NOT NULL,
                token_alias TEXT NOT NULL
            )""")

    @staticmethod
    def _check_project(project_id: str) -> None:
        if not isinstance(project_id, str) or not PROJECT_ID.fullmatch(project_id):
            raise EnvironmentConfigError("Invalid project ID.")

    def load(self, project_id: str) -> BotEnvironment:
        self._check_project(project_id)
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT variables_json, token_alias FROM bot_environment WHERE project_id=?", (project_id,)).fetchone()
        if row is None:
            return BotEnvironment()
        try:
            alias = validate_token_alias(row[1])
            variables = validate_variables(json.loads(row[0]), token_alias=alias)
        except (EnvironmentConfigError, ValueError, TypeError) as exc:
            raise EnvironmentConfigError("Saved bot environment configuration is invalid. Review and reset its local configuration.") from exc
        return BotEnvironment(variables, alias)

    def save(self, project_id: str, variables: dict[str, str], token_alias: str = "DISCORD_TOKEN") -> None:
        self._check_project(project_id)
        alias = validate_token_alias(token_alias)
        values = validate_variables(variables, token_alias=alias)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""INSERT INTO bot_environment (project_id, variables_json, token_alias)
                VALUES (?, ?, ?) ON CONFLICT(project_id) DO UPDATE SET
                variables_json=excluded.variables_json, token_alias=excluded.token_alias""",
                (project_id, json.dumps(values, ensure_ascii=False), alias))
