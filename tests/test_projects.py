"""Headless tests for local project storage; no PySide6 dependency."""
from pathlib import Path
import json
import shutil
import zipfile

import pytest

from discrat.projects import ProjectError, ProjectManager, TEMPLATES, validate_name


@pytest.fixture
def manager(tmp_path):
    return ProjectManager(tmp_path / "app-data", tmp_path / "my-bots")


def test_create_real_project_and_persist_index(manager):
    project = manager.create("Hello Bot", "Blank Python")
    assert project.path.name == "hello-bot"
    assert project.path.is_dir()
    assert (project.path / "main.py").is_file()
    assert (project.path / "requirements.txt").is_file()
    assert (project.path / "discrat.json").is_file()
    assert project.name == "Hello Bot"
    metadata = json.loads((project.path / "discrat.json").read_text())
    assert metadata["id"] == project.id
    assert metadata["schema_version"] == 1
    other = ProjectManager(manager.data_dir, manager.default_project_dir)
    assert other.get(project.id).name == project.name


def test_discord_starter_is_non_secret_template(manager):
    project = manager.create("A Server Bot", "Discord Bot Starter")
    source = (project.path / "main.py").read_text()
    assert "DISCORD_TOKEN" in source
    assert "@bot.tree.command" in source
    assert "discord.py" in (project.path / "requirements.txt").read_text()
    assert not (project.path / ".env").exists()


def test_project_name_validation_and_reserved_windows_names(manager):
    for invalid in ["", " ", ".", "CON", "nul", "COM1", "LPT9", "oops/path", "bad?name", "a" * 65, "bad\nname", "name."]:
        with pytest.raises(ProjectError):
            manager.create(invalid)
    with pytest.raises(ProjectError):
        manager.create("valid", "not a template")
    assert validate_name("Example Project") == "Example Project"


def test_duplicate_names_get_unique_directories(manager):
    first = manager.create("Bot")
    second = manager.create("Bot")
    assert first.id != second.id
    assert first.path != second.path
    assert second.path.name == "bot-2"
    assert len(manager.list_projects()) == 2


def test_rename_only_changes_display_name(manager):
    project = manager.create("Old Name")
    updated = manager.rename(project.id, "New Name")
    assert updated.path == project.path
    assert updated.name == "New Name"
    assert json.loads((project.path / "discrat.json").read_text())["name"] == "New Name"
    assert manager.list_projects()[0].name == "New Name"


def test_project_settings_are_persisted(manager):
    project = manager.create("Settings")
    (project.path / "runner.py").write_text("print('hello')", encoding="utf-8")
    updated = manager.update_settings(project.id, "My sample bot", "runner.py")
    assert (updated.description, updated.entrypoint) == ("My sample bot", "runner.py")
    with pytest.raises(ProjectError):
        manager.update_settings(project.id, "bad", "../outside.py")
    with pytest.raises(ProjectError):
        manager.update_settings(project.id, "bad", "missing.py")
    assert manager.get(project.id).entrypoint == "runner.py"


def test_duplicate_has_new_identity_and_skips_secrets_and_venv(manager):
    project = manager.create("Original")
    (project.path / "commands").mkdir()
    (project.path / "commands" / "ping.py").write_text("print('ping')", encoding="utf-8")
    (project.path / ".env").write_text("DISCORD_TOKEN=SECRET", encoding="utf-8")
    (project.path / ".venv").mkdir()
    (project.path / ".venv" / "ignored.txt").write_text("not copied")
    copied = manager.duplicate(project.id)
    assert copied.id != project.id
    assert copied.name == "Original Copy"
    assert (copied.path / "commands" / "ping.py").exists()
    assert not (copied.path / ".env").exists()
    assert not (copied.path / ".venv").exists()
    assert len(manager.list_projects()) == 2


def test_duplicate_skips_symlinks(manager, tmp_path):
    project = manager.create("Source")
    secret = tmp_path / "dont-copy.txt"
    secret.write_text("top secret")
    link = project.path / "linked.txt"
    try:
        link.symlink_to(secret)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks unavailable on this platform")
    copied = manager.duplicate(project.id)
    assert not (copied.path / "linked.txt").exists()


def test_open_project_after_manual_move(manager, tmp_path):
    project = manager.create("Move me")
    relocated = tmp_path / "relocated-bot"
    shutil.move(project.path, relocated)
    assert manager.get(project.id).missing
    reopened = manager.open(relocated)
    assert reopened.path == relocated
    assert not reopened.missing
    assert len(manager.list_projects()) == 1


def test_duplicate_id_conflict_on_import(manager, tmp_path):
    project = manager.create("First")
    different_folder = tmp_path / "copied-outside"
    shutil.copytree(project.path, different_folder)
    with pytest.raises(ProjectError, match="already registered"):
        manager.open(different_folder)
    assert len(manager.list_projects()) == 1


def test_open_non_project_is_rejected(manager, tmp_path):
    folder = tmp_path / "not-a-project"
    folder.mkdir()
    with pytest.raises(ProjectError, match="Not a Discrat project"):
        manager.open(folder)


def test_remove_from_index_does_not_delete_files(manager):
    project = manager.create("Safe removal")
    manager.remove_from_list(project.id)
    assert manager.list_projects() == []
    assert (project.path / "main.py").exists()
    manager.open(project.path)
    assert len(manager.list_projects()) == 1


def test_move_to_trash_and_restore(manager):
    project = manager.create("Recovered")
    original = project.path
    trashed = manager.move_to_trash(project.id)
    assert not original.exists()
    assert trashed.trash_path.exists()
    assert len(manager.list_trash()) == 1
    assert manager.list_projects() == []
    recovered = manager.restore_from_trash(project.id)
    assert recovered.path == original
    assert original.exists()
    assert not trashed.trash_path.exists()
    assert manager.list_trash() == []


def test_trash_restore_refuses_to_overwrite_existing_folder(manager):
    project = manager.create("Collision")
    manager.move_to_trash(project.id)
    project.path.mkdir()
    with pytest.raises(ProjectError, match="destination already exists"):
        manager.restore_from_trash(project.id)
    assert len(manager.list_trash()) == 1


def test_backup_restore_recovers_previous_files_and_keeps_undo_backup(manager):
    project = manager.create("Backup Example")
    main = project.path / "main.py"
    main.write_text("version = 1\n", encoding="utf-8")
    backup = manager.create_backup(project.id)
    assert backup.is_file()
    assert backup.with_suffix(".sha256").exists()
    main.write_text("version = 2\n", encoding="utf-8")
    restored = manager.restore_backup(project.id, backup)
    assert restored.id == project.id
    assert main.read_text(encoding="utf-8") == "version = 1\n"
    assert len(manager.list_backups(project.id)) == 2


def test_backup_skips_env_and_virtualenv(manager):
    project = manager.create("No Secrets")
    (project.path / ".env").write_text("TOKEN=DO_NOT_SHARE")
    (project.path / "venv").mkdir()
    (project.path / "venv" / "secret.py").write_text("TOKEN='x'")
    path = manager.create_backup(project.id)
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
    assert "discrat.json" in names
    assert ".env" not in names
    assert not any(name.startswith("venv/") for name in names)


def test_backup_checksum_corruption_blocks_restore(manager):
    project = manager.create("Corrupt")
    backup = manager.create_backup(project.id)
    backup.write_bytes(backup.read_bytes() + b"tampered")
    with pytest.raises(ProjectError, match="checksum"):
        manager.restore_backup(project.id, backup)
    assert (project.path / "main.py").exists()


def test_backup_for_wrong_project_is_rejected(manager):
    first = manager.create("First")
    second = manager.create("Second")
    backup = manager.create_backup(first.id)
    with pytest.raises(ProjectError, match="Select a backup"):
        manager.restore_backup(second.id, backup)


def test_project_missing_appears_in_list(manager):
    project = manager.create("Delete externally")
    shutil.rmtree(project.path)
    items = manager.list_projects()
    assert len(items) == 1
    assert items[0].missing
    manager.remove_from_list(project.id)
    assert manager.list_projects() == []


def test_file_save_survives_multiple_metadata_updates(manager):
    project = manager.create("Atomic JSON")
    for i in range(15):
        manager.rename(project.id, f"Project {i}")
        metadata = json.loads((project.path / "discrat.json").read_text())
        assert metadata["name"] == f"Project {i}"
    assert list(project.path.glob("*.tmp")) == []


def test_relocating_project_to_another_machine_style_folder(manager, tmp_path):
    project = manager.create("Portable")
    dest = tmp_path / "different-user" / "project-folder"
    dest.parent.mkdir()
    shutil.copytree(project.path, dest)
    separate = ProjectManager(tmp_path / "second-app-state", tmp_path / "second-default")
    imported = separate.open(dest)
    assert imported.name == project.name
    assert imported.id == project.id
    assert imported.path == dest


def test_missing_entrypoint_can_be_repaired_through_settings(manager):
    project = manager.create("Repair")
    (project.path / "main.py").unlink()
    (project.path / "replacement.py").write_text("print(1)")
    assert manager.get(project.id).name == "Repair"
    repaired = manager.update_settings(project.id, "", "replacement.py")
    assert repaired.entrypoint == "replacement.py"


def test_unreadable_metadata_remains_removable(manager):
    project = manager.create("Broken JSON")
    (project.path / "discrat.json").write_text("{broken", encoding="utf-8")
    rows = manager.list_projects()
    assert len(rows) == 1 and rows[0].missing
    manager.remove_from_list(project.id)
    assert manager.list_projects() == []
    assert project.path.exists()


def test_unsafe_member_in_backup_is_rejected(manager, tmp_path):
    import hashlib
    project = manager.create("Archive safety")
    good = manager.create_backup(project.id)
    with zipfile.ZipFile(good, "a") as zf:
        zf.writestr("../outside-this-project.txt", "do not extract me")
    good.with_suffix(".sha256").write_text(hashlib.sha256(good.read_bytes()).hexdigest())
    with pytest.raises(ProjectError, match="Unsafe"):
        manager.restore_backup(project.id, good)
    assert not (project.path.parent / "outside-this-project.txt").exists()
    assert (project.path / "main.py").exists()
