"""Untrusted folder/ZIP import behavior, portable across Windows and Linux."""
import os
from pathlib import Path
import stat
import zipfile

import pytest

from discrat.bot_import import inspect_bot, import_bot, MAX_SINGLE_FILE
from discrat.projects import ProjectError, ProjectManager


@pytest.fixture
def manager(tmp_path):
    return ProjectManager(tmp_path / "appdata", tmp_path / "projects")


def source_bot(tmp_path):
    source = tmp_path / "custom bot"
    source.mkdir()
    (source / "bot.py").write_text("print('Ready')\n", encoding="utf-8")
    (source / "requirements.txt").write_text("discord.py>=2.4,<3\n", encoding="utf-8")
    (source / "commands").mkdir()
    (source / "commands" / "hello.py").write_text("# Command\n", encoding="utf-8")
    return source


def test_import_folder_preserves_original_and_dependencies(manager, tmp_path):
    source = source_bot(tmp_path)
    report = inspect_bot(source)
    assert report.entrypoints[0] == "bot.py"
    bot = import_bot(manager, source, "My Test Bot", "bot.py")
    assert bot.entrypoint == "bot.py"
    assert bot.name == "My Test Bot"
    assert bot.template == "Imported Python Bot"
    assert bot.path.is_dir()
    assert bot.path != source
    assert (bot.path / "bot.py").read_text() == (source / "bot.py").read_text()
    assert (bot.path / "commands" / "hello.py").exists()
    assert (bot.path / "requirements.txt").read_text() == "discord.py>=2.4,<3\n"
    assert len(manager.list_projects()) == 1
    (bot.path / "bot.py").write_text("# changed", encoding="utf-8")
    assert (source / "bot.py").read_text() == "print('Ready')\n"


def test_import_zip_with_wrapper_folder(manager, tmp_path):
    archive = tmp_path / "bot-download.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("my-bot/bot.py", "print('ok')\n")
        z.writestr("my-bot/extensions/ping.py", "pass\n")
    report = inspect_bot(archive)
    assert report.wrapper == "my-bot"
    assert report.entrypoints == ("bot.py", "extensions/ping.py")
    project = import_bot(manager, archive, "Zipped Bot", "bot.py")
    assert (project.path / "bot.py").exists()
    assert (project.path / "extensions" / "ping.py").exists()
    assert "dependencies" in (project.path / "requirements.txt").read_text()
    assert (project.path / "discrat.json").exists()


def test_import_ignores_credentials_and_virtual_env(manager, tmp_path):
    src = source_bot(tmp_path)
    (src / ".env").write_text("DISCORD_TOKEN=SECRET\n")
    (src / "token.json").write_text('{"token": "SECRET"}')
    (src / "server.key").write_text("key")
    (src / "bot.log").write_text("log")
    (src / ".venv").mkdir()
    (src / ".venv" / "unused.py").write_text("print('no')")
    report = inspect_bot(src)
    assert len(report.skipped) >= 5
    project = import_bot(manager, src, "Safe Bot", "bot.py")
    for ignored in (".env", "token.json", "server.key", "bot.log", ".venv"):
        assert not (project.path / ignored).exists()


def test_import_does_not_include_source_metadata(manager, tmp_path):
    source = source_bot(tmp_path)
    (source / "discrat.json").write_text('{"id":"other"}')
    project = import_bot(manager, source, "Fresh", "bot.py")
    assert project.id != "other"


def test_zip_traversal_rejected(manager, tmp_path):
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("bot.py", "print('ok')")
        z.writestr("../outside.py", "print('bad')")
    with pytest.raises(ProjectError, match="path outside"):
        import_bot(manager, archive, "Bad", "bot.py")
    assert manager.list_projects() == []
    assert not (tmp_path / "outside.py").exists()


def test_zip_absolute_path_rejected(manager, tmp_path):
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("/tmp/bot.py", "print(42)")
    with pytest.raises(ProjectError, match="unsafe"):
        inspect_bot(archive)


def test_zip_symlink_rejected(manager, tmp_path):
    archive = tmp_path / "evil.zip"
    link = zipfile.ZipInfo("link.py")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("bot.py", "print('ok')")
        z.writestr(link, "../../etc/passwd")
    with pytest.raises(ProjectError, match="links or special"):
        inspect_bot(archive)


def test_duplicate_case_insensitive_names_rejected(manager, tmp_path):
    archive = tmp_path / "duplicate.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("bot.py", "pass")
        z.writestr("BOT.py", "pass")
    with pytest.raises(ProjectError, match="Duplicate file path"):
        inspect_bot(archive)


def test_entrypoint_must_exist(manager, tmp_path):
    source = source_bot(tmp_path)
    with pytest.raises(ProjectError, match="startup file"):
        import_bot(manager, source, "Missing", "not-here.py")
    assert not manager.list_projects()


def test_no_python_file_rejected(manager, tmp_path):
    source = tmp_path / "empty-bot"
    source.mkdir()
    (source / "README.md").write_text("not Python")
    with pytest.raises(ProjectError, match="No runnable Python"):
        inspect_bot(source)


def test_oversize_file_rejected_without_copy(manager, tmp_path):
    source = tmp_path / "oversize"
    source.mkdir()
    with (source / "bot.py").open("wb") as f:
        f.truncate(MAX_SINGLE_FILE + 1)
    with pytest.raises(ProjectError, match="size limit"):
        inspect_bot(source)
    assert manager.list_projects() == []


def test_windows_reserved_names_rejected(manager, tmp_path):
    archive = tmp_path / "windows.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("bot.py", "pass")
        z.writestr("AUX.txt", "bad")
    with pytest.raises(ProjectError, match="reserved Windows"):
        inspect_bot(archive)


def test_folder_symlink_is_skipped(manager, tmp_path):
    source = source_bot(tmp_path)
    try:
        (source / "outside.py").symlink_to(tmp_path / "elsewhere.py")
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not available")
    project = import_bot(manager, source, "Links Removed", "bot.py")
    assert not (project.path / "outside.py").exists()


def test_reimport_creates_different_projects(manager, tmp_path):
    source = source_bot(tmp_path)
    a = import_bot(manager, source, "Test", "bot.py")
    b = import_bot(manager, source, "Test", "bot.py")
    assert a.path != b.path
    assert a.id != b.id
    assert len(manager.list_projects()) == 2


def test_existing_project_can_be_imported_as_new_copy(manager, tmp_path):
    original = manager.create("Original")
    imported = import_bot(manager, original.path, "Imported", "main.py")
    assert imported.id != original.id
    assert imported.path != original.path
    assert len(manager.list_projects()) == 2
