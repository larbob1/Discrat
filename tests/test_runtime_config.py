"""v0.6.1 regression coverage for imported .env-based Python bots."""
from pathlib import Path
import sqlite3
import sys
import time

import pytest

from discrat.projects import ProjectManager
from discrat.runtime import ACTIVE, RuntimeManager
from discrat.runtime_config import (
    EnvironmentConfigError, EnvironmentStore, validate_token_alias,
    validate_variables,
)


def wait_until(predicate, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.025)
    raise AssertionError("Child process did not finish")


def test_guild_id_persists_outside_project_and_can_be_used(tmp_path, monkeypatch):
    manager = ProjectManager(tmp_path / "app", tmp_path / "projects")
    project = manager.create("Imported Config Test")
    store = EnvironmentStore(manager.data_dir)
    store.save(project.id, {"GUILD_ID": "123456789"})
    assert store.load(project.id).variables == {"GUILD_ID": "123456789"}
    assert EnvironmentStore(manager.data_dir).load(project.id).variables == {"GUILD_ID": "123456789"}
    # Configuration must not be stored in the project folder or exported backups.
    assert not (project.path / ".env").exists()
    assert not (project.path / "runtime_environment.sqlite3").exists()
    (project.path / "main.py").write_text(
        "import os\nassert os.getenv('GUILD_ID') == '123456789'\nprint('GUILD_OK', flush=True)\n", encoding="utf-8")
    monkeypatch.setattr("discrat.runtime.project_python", lambda _: Path(sys.executable))
    runner = RuntimeManager()
    try:
        runner.start(project, variables=store.load(project.id).variables)
        wait_until(lambda: runner.state(project.id).status not in ACTIVE)
        assert runner.state(project.id).exit_code == 0
        assert any("GUILD_OK" in line for line in runner.log_history(project.id))
    finally:
        runner.shutdown()


def test_custom_token_name_is_injected_and_redacted(tmp_path, monkeypatch):
    manager = ProjectManager(tmp_path / "app", tmp_path / "projects")
    project = manager.create("Imported Token Test")
    secret = "fake-example-secret-do-not-log"
    store = EnvironmentStore(manager.data_dir)
    store.save(project.id, {"GUILD_ID": "9999"}, "BOT_TOKEN")
    assert store.load(project.id).token_alias == "BOT_TOKEN"
    (project.path / "main.py").write_text(
        "import os\nassert os.getenv('GUILD_ID') == '9999'\n"
        "assert os.getenv('BOT_TOKEN') == os.getenv('DISCORD_TOKEN')\n"
        "print(os.getenv('BOT_TOKEN'), flush=True)\n", encoding="utf-8")
    monkeypatch.setattr("discrat.runtime.project_python", lambda _: Path(sys.executable))
    runner = RuntimeManager()
    try:
        cfg = store.load(project.id)
        runner.start(project, token=secret, variables=cfg.variables, token_alias=cfg.token_alias)
        wait_until(lambda: runner.state(project.id).status not in ACTIVE)
        assert runner.state(project.id).exit_code == 0
        log = "\n".join(runner.log_history(project.id))
        assert secret not in log and "[REDACTED]" in log
        assert secret not in store.db_path.read_bytes().decode('utf-8', errors='ignore')
    finally:
        runner.shutdown()


def test_restart_keeps_custom_variables(tmp_path, monkeypatch):
    manager = ProjectManager(tmp_path / "app", tmp_path / "projects")
    project = manager.create("Restart Custom Env")
    (project.path / "main.py").write_text(
        "import os,time\nprint('VAR=' + str(os.environ.get('GUILD_ID')), flush=True)\n"
        "while True: time.sleep(0.05)\n", encoding="utf-8")
    monkeypatch.setattr("discrat.runtime.project_python", lambda _: Path(sys.executable))
    runner = RuntimeManager()
    try:
        runner.start(project, variables={"GUILD_ID": "999"})
        wait_until(lambda: any("VAR=999" in line for line in runner.log_history(project.id)))
        first_pid = runner.state(project.id).pid
        runner.restart(project, variables={"GUILD_ID": "999"})
        wait_until(lambda: runner.state(project.id).pid not in (None, first_pid))
        wait_until(lambda: sum("VAR=999" in line for line in runner.log_history(project.id)) >= 2)
        assert runner.state(project.id).status == "running"
    finally:
        runner.shutdown()


@pytest.mark.parametrize("bad", ["DISCORD_TOKEN", "MY_API_KEY", "PASSWORD", "SECRET_VALUE", "PATH", "PYTHONPATH", "GUILD-ID"])
def test_unsafe_variables_cannot_be_persisted(tmp_path, bad):
    store = EnvironmentStore(tmp_path)
    with pytest.raises(EnvironmentConfigError):
        store.save("0" * 32, {bad: "secret"})


def test_duplicate_names_case_insensitively_rejected(tmp_path):
    store = EnvironmentStore(tmp_path)
    with pytest.raises(EnvironmentConfigError, match="Duplicate"):
        store.save("0" * 32, {"GUILD_ID": "1", "guild_id": "2"})


def test_token_alias_cannot_overwrite_platform_variables():
    with pytest.raises(EnvironmentConfigError):
        validate_token_alias("PATH")
    with pytest.raises(EnvironmentConfigError):
        validate_variables({"TOKEN": "unsafe"})
    with pytest.raises(EnvironmentConfigError):
        validate_variables({"GUILD_ID": "1"}, token_alias="GUILD_ID")


def test_process_error_suggests_environment_variables(tmp_path, monkeypatch):
    manager = ProjectManager(tmp_path / "app", tmp_path / "projects")
    project = manager.create("Configuration Error")
    (project.path / "main.py").write_text('raise RuntimeError("GUILD_ID is missing from .env")\n')
    monkeypatch.setattr("discrat.runtime.project_python", lambda _: Path(sys.executable))
    runner = RuntimeManager()
    try:
        runner.start(project)
        wait_until(lambda: runner.state(project.id).status not in ACTIVE)
        assert runner.state(project.id).status == "crashed"
        assert any("Environment Variables" in line for line in runner.log_history(project.id))
    finally:
        runner.shutdown()
