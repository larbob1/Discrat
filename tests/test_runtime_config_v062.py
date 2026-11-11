"""v0.6.2: regression tests for imported-bot environment entry and credentials."""
from pathlib import Path
import sys
import time

import pytest

from discrat.credentials import TokenVault
from discrat.projects import ProjectManager
from discrat.runtime import RuntimeManager, ACTIVE
from discrat.runtime_config import (
    EnvironmentConfigError, EnvironmentStore, parse_variable_entry,
    validate_variables,
)


@pytest.mark.parametrize("name,value,expected", [
    ("GUILD_ID", "123456789", ("GUILD_ID", "123456789")),
    ("_PRIVATE_SETTING", "yes", ("_PRIVATE_SETTING", "yes")),
    (" GUILD_ID = 123456789 ", "", ("GUILD_ID", "123456789")),
    ("BOT_TOKEN=some_sample_token", "", ("BOT_TOKEN", "some_sample_token")),
    ("GUILD_ID=", "42", ("GUILD_ID", "42")),
])
def test_variable_entry_allows_underscores_and_paste(name, value, expected):
    assert parse_variable_entry(name, value) == expected


@pytest.mark.parametrize("name,value", [
    ("GUILD ID", "12"),
    ("123GUILD_ID", "12"),
    ("GUILD-ID", "12"),
    ("GUILD_ID=123", "456"),
    ("DISCORD_TOKEN=abc\nEVIL=1", ""),
])
def test_invalid_entries_fail_with_actionable_error(name, value):
    with pytest.raises(EnvironmentConfigError):
        parse_variable_entry(name, value)


def test_plain_variable_storage_accepts_underscore_but_rejects_token(tmp_path):
    store = EnvironmentStore(tmp_path / "appdata")
    project_id = "b" * 32
    store.save(project_id, {"GUILD_ID": "123456789"}, token_alias="BOT_TOKEN")
    assert store.load(project_id).variables["GUILD_ID"] == "123456789"
    with pytest.raises(EnvironmentConfigError, match="secret"):
        store.save(project_id, {"BOT_TOKEN": "should-not-store"})
    assert b"should-not-store" not in store.db_path.read_bytes()


class MemoryKeyring:
    """Mock secure backend; returns success without touching a desktop keyring."""
    def __init__(self):
        self.contents = {}

    def set_password(self, service, key, password):
        self.contents[(service, key)] = password

    def get_password(self, service, key):
        return self.contents.get((service, key))

    def delete_password(self, service, key):
        self.contents.pop((service, key), None)


def test_secure_token_storage_and_subprocess_alias(tmp_path, monkeypatch):
    manager = ProjectManager(tmp_path / "data", tmp_path / "projects")
    project = manager.create("Imported Bot")
    env_store = EnvironmentStore(manager.data_dir)
    env_store.save(project.id, {"GUILD_ID": "123456789"}, token_alias="BOT_TOKEN")
    vault = TokenVault(backend=MemoryKeyring())
    secret = "test.example.secret"
    assert vault.store(project.id, secret) is True
    assert secret not in env_store.db_path.read_text(encoding="utf-8", errors="ignore")

    (project.path / "main.py").write_text(
        "import os\n"
        "assert os.getenv('GUILD_ID') == '123456789'\n"
        "assert os.getenv('BOT_TOKEN') == os.getenv('DISCORD_TOKEN')\n"
        "print(os.getenv('BOT_TOKEN'), flush=True)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("discrat.runtime.project_python", lambda _: Path(sys.executable))
    runner = RuntimeManager()
    try:
        config = env_store.load(project.id)
        runner.start(project, vault.get(project.id), config.variables, config.token_alias)
        deadline = time.monotonic() + 8
        while runner.state(project.id).status in ACTIVE and time.monotonic() < deadline:
            time.sleep(0.025)
        assert runner.state(project.id).exit_code == 0
        output = "\n".join(runner.log_history(project.id))
        assert "[REDACTED]" in output and secret not in output
    finally:
        runner.shutdown()


def test_invalid_token_prevalidation():
    for token in ("", " token", "hello world", "x" * 513):
        with pytest.raises(ValueError):
            TokenVault.validate_token(token)
