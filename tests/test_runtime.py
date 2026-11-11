"""Headless cross-platform regression coverage for the v0.3.0 bot supervisor."""
import sys
import time
from pathlib import Path

import pytest

from discrat.projects import ProjectManager
from discrat.runtime import RuntimeManager, RuntimeErrorInfo, ACTIVE
from discrat.credentials import TokenVault


def wait_for(predicate, timeout=12.0):
    limit = time.monotonic() + timeout
    while time.monotonic() < limit:
        if predicate():
            return
        time.sleep(0.04)
    raise AssertionError("Runtime operation timed out")


@pytest.fixture
def managed(tmp_path, monkeypatch):
    projects = ProjectManager(tmp_path / "app", tmp_path / "projects")
    runner = RuntimeManager()
    monkeypatch.setattr("discrat.runtime.project_python", lambda _: Path(sys.executable))
    yield projects, runner
    runner.shutdown()


def test_start_finish_and_live_log(managed):
    projects, runner = managed
    bot = projects.create("Print Bot")
    (bot.path / "main.py").write_text("print('a line from the bot', flush=True)\n")
    runner.start(bot)
    wait_for(lambda: runner.state(bot.id).status not in ACTIVE)
    assert runner.state(bot.id).status == "stopped"
    assert runner.state(bot.id).exit_code == 0
    assert any("a line from the bot" in line for line in runner.log_history(bot.id))
    assert any(e.kind == "status" for e in runner.poll_events())


def test_crashing_bot_exposes_error_but_not_app_crash(managed):
    projects, runner = managed
    bot = projects.create("Crash Bot")
    (bot.path / "main.py").write_text("raise SystemExit(9)\n")
    runner.start(bot)
    wait_for(lambda: runner.state(bot.id).status not in ACTIVE)
    assert runner.state(bot.id).status == "crashed"
    assert runner.state(bot.id).exit_code == 9


def test_stop_one_process_does_not_stop_another(managed):
    projects, runner = managed
    one = projects.create("First")
    two = projects.create("Second")
    program = "import time\nprint('READY',flush=True)\nwhile True:time.sleep(.05)\n"
    for project in (one, two):
        (project.path / "main.py").write_text(program)
        runner.start(project)
    wait_for(lambda: all(any("READY" in s for s in runner.log_history(p.id)) for p in (one, two)))
    assert runner.state(one.id).pid != runner.state(two.id).pid
    runner.stop(one.id)
    wait_for(lambda: runner.state(one.id).status == "stopped")
    assert runner.state(two.id).status == "running"
    runner.stop(two.id)
    wait_for(lambda: runner.state(two.id).status == "stopped")


def test_restart_relaunches_process(managed):
    projects, runner = managed
    bot = projects.create("Restart Bot")
    (bot.path / "main.py").write_text("import time\nprint('READY', flush=True)\nwhile True: time.sleep(0.05)\n")
    runner.start(bot)
    wait_for(lambda: any("READY" in s for s in runner.log_history(bot.id)))
    old_pid = runner.state(bot.id).pid
    runner.restart(bot)
    wait_for(lambda: runner.state(bot.id).status == "running" and runner.state(bot.id).pid != old_pid)
    assert runner.state(bot.id).pid != old_pid


def test_token_redacted_in_logs(managed):
    projects, runner = managed
    bot = projects.create("Token Test")
    secret = "test.token.secret-value"
    (bot.path / "main.py").write_text("import os\nprint(os.getenv('DISCORD_TOKEN'), flush=True)\n")
    runner.start(bot, token=secret)
    wait_for(lambda: runner.state(bot.id).status not in ACTIVE)
    combined = "\n".join(runner.log_history(bot.id))
    assert secret not in combined
    assert "[REDACTED]" in combined
    assert not (bot.path / ".env").exists()


def test_token_not_inherited_from_discrat_environment(managed, monkeypatch):
    projects, runner = managed
    monkeypatch.setenv("DISCORD_TOKEN", "should-never-leak")
    bot = projects.create("Clean Environment")
    (bot.path / "main.py").write_text("import os\nprint(os.getenv('DISCORD_TOKEN', 'ABSENT'))\n")
    runner.start(bot)
    wait_for(lambda: runner.state(bot.id).status not in ACTIVE)
    assert any("ABSENT" in s for s in runner.log_history(bot.id))
    assert not any("should-never-leak" in s for s in runner.log_history(bot.id))


def test_launcher_checks_missing_interpreter_and_entrypoint(tmp_path):
    projects = ProjectManager(tmp_path / "app", tmp_path / "projects")
    runner = RuntimeManager()
    bot = projects.create("Missing Venv")
    with pytest.raises(RuntimeErrorInfo, match="Prepare the Python environment"):
        runner.start(bot)
    (bot.path / "main.py").unlink()
    with pytest.raises(RuntimeErrorInfo, match="missing"):
        runner.prepare(bot)


def test_environment_preparation(tmp_path):
    projects = ProjectManager(tmp_path / "app", tmp_path / "projects")
    runner = RuntimeManager()
    bot = projects.create("Real Environment")
    try:
        runner.prepare(bot)
        wait_for(lambda: runner.state(bot.id).status not in ACTIVE, timeout=35)
        assert runner.state(bot.id).exit_code == 0
        from discrat.runtime import project_python
        assert project_python(bot).is_file()
        runner.install_requirements(bot)
        assert any("No dependencies" in s for s in runner.log_history(bot.id))
    finally:
        runner.shutdown()


def test_shutdown_stops_all_child_processes(managed):
    projects, runner = managed
    bots = [projects.create("Alpha"), projects.create("Beta")]
    for bot in bots:
        (bot.path / "main.py").write_text("import time\nwhile True: time.sleep(.1)\n")
        runner.start(bot)
    runner.shutdown()
    wait_for(lambda: all(runner.state(bot.id).status not in ACTIVE for bot in bots))
    assert all(runner.state(bot.id).status == "stopped" for bot in bots)


class FakeVault:
    def __init__(self):
        self.data = {}

    def set_password(self, service, key, value):
        self.data[(service, key)] = value

    def get_password(self, service, key):
        return self.data.get((service, key))

    def delete_password(self, service, key):
        self.data.pop((service, key), None)


def test_token_keyring_contract_and_session_fallback():
    identifier = "0" * 32
    persistent = TokenVault(FakeVault())
    assert persistent.store(identifier, "abc.def.ghi") is True
    assert persistent.get(identifier) == "abc.def.ghi"
    persistent.delete(identifier)
    assert persistent.get(identifier) is None
    session = TokenVault()
    session._persistent = None
    assert session.store(identifier, "secret") is False
    assert session.get(identifier) == "secret"
    with pytest.raises(ValueError):
        session.store(identifier, "has spaces")
