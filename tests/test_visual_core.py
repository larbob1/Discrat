"""Regression suite for visual programming, with no GUI/Discord required."""
import ast
import json
from pathlib import Path

import pytest

from discrat.projects import ProjectManager
from discrat.visual_core import (
    VisualError, GENERATED_FILE, MAX_WORKSPACE_BYTES, default_workspace,
    load_workspace, save_workspace, compile_workspace, generate_project_file,
    normalize_workspace,
)


@pytest.fixture
def project(tmp_path):
    manager = ProjectManager(tmp_path / "app-data", tmp_path / "projects")
    return manager.create("Visual Bot", "Discord Bot Starter")


def command(name="ping", desc="Send a pong", body=None):
    return {"type": "discrat_command", "fields": {"NAME": name, "DESCRIPTION": desc},
            "inputs": {"DO": {"block": body}} if body else {}}


def literal(value="Hi!"):
    return {"type": "text", "fields": {"TEXT": value}}


def reply(value=None, ephemeral="FALSE"):
    return {"type": "discrat_reply", "fields": {"EPHEMERAL": ephemeral},
            "inputs": {"MESSAGE": {"block": value or literal()}}}


def workspace(*blocks):
    return {"blocks": {"languageVersion": 0, "blocks": list(blocks)}}


def test_default_workspace_generates_syntax_valid_discord_bot():
    source = compile_workspace(default_workspace())
    ast.parse(source)
    assert '@bot.tree.command(name=\'hello\'' in source
    assert "Hello from Discrat!" in source
    assert "DISCORD_TOKEN" in source
    assert "await interaction.response.send_message" in source


def test_generates_private_reply_and_user_name():
    join = {"type": "discrat_join", "inputs": {"A": {"block": literal("Hello ")},
                "B": {"block": {"type": "discrat_username"}}}}
    source = compile_workspace(workspace(command(body=reply(join, "TRUE"))))
    assert "ephemeral=True" in source
    assert "interaction.user.display_name" in source
    ast.parse(source)


def test_on_ready_log_and_multiple_commands():
    ready = {"type": "discrat_on_ready", "inputs": {"DO": {"block": {
        "type": "discrat_log", "inputs": {"MESSAGE": {"block": literal("online")}},
    }}}}
    source = compile_workspace(workspace(ready, command("ping"), command("echo")))
    assert source.count("@bot.tree.command") == 2
    assert "print('online', flush=True)" in source
    ast.parse(source)


@pytest.mark.parametrize("invalid", ["Ping", "hello there", "a!", "", "a" * 33, "1ping"])
def test_invalid_command_name_rejected(invalid):
    with pytest.raises(VisualError, match="Slash command names"):
        compile_workspace(workspace(command(invalid)))


def test_duplicate_commands_rejected():
    with pytest.raises(VisualError, match="Two slash commands"):
        compile_workspace(workspace(command(), command()))


def test_invalid_description_rejected():
    with pytest.raises(VisualError, match="descriptions"):
        compile_workspace(workspace(command(desc="")))


def test_invalid_root_and_reply_outside_command_rejected():
    with pytest.raises(VisualError, match="top-level"):
        compile_workspace(workspace(reply()))
    wrong_ready = {"type": "discrat_on_ready", "inputs": {"DO": {"block": reply()}}}
    with pytest.raises(VisualError, match="inside a slash command"):
        compile_workspace(workspace(wrong_ready))


def test_username_only_available_in_command():
    wrong_ready = {"type": "discrat_on_ready", "inputs": {"DO": {"block": {
        "type": "discrat_log", "inputs": {"MESSAGE": {"block": {"type": "discrat_username"}}}
    }}}}
    with pytest.raises(VisualError, match="only be used inside"):
        compile_workspace(workspace(wrong_ready))


def test_empty_workspace_cannot_be_generated_but_can_be_saved(project):
    empty = workspace()
    with pytest.raises(VisualError, match="Add a slash command"):
        compile_workspace(empty)
    assert save_workspace(project, empty, None)


def test_escapes_user_fields_without_code_injection():
    injected = "'''); import os; os.system('oops') #\n\u2603"
    source = compile_workspace(workspace(command(body=reply(literal(injected)))))
    ast.parse(source)
    assert "os.system('oops')" in source
    tree = ast.parse(source)
    assert not any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                   and node.func.attr == "system" for node in ast.walk(tree))


def test_workspace_persistence_and_hash(project):
    state, original_digest = load_workspace(project)
    assert original_digest is None
    digest = save_workspace(project, state, original_digest)
    loaded, reloaded_digest = load_workspace(project)
    assert loaded == state
    assert digest == reloaded_digest
    second = save_workspace(project, workspace(command("second")), digest)
    assert second != digest
    with pytest.raises(VisualError, match="changed on disk"):
        save_workspace(project, state, digest)


def test_external_new_workspace_conflicts(project):
    state, initial = load_workspace(project)
    assert initial is None
    (project.path / ".discrat").mkdir()
    (project.path / ".discrat" / "visual-workspace.json").write_text('{}', encoding='utf-8')
    with pytest.raises(VisualError, match="changed on disk"):
        save_workspace(project, state, None)


def test_save_does_not_touch_main_py(project):
    original = (project.path / "main.py").read_bytes()
    code = compile_workspace(default_workspace())
    save_workspace(project, default_workspace(), None)
    path = generate_project_file(project, code)
    assert path == project.path / GENERATED_FILE
    assert (project.path / "main.py").read_bytes() == original
    assert path.read_text(encoding="utf-8") == code
    assert generate_project_file(project, code) == path


def test_manual_change_to_generated_file_protected(project):
    code = compile_workspace(default_workspace())
    target = generate_project_file(project, code)
    target.write_text("# manually edited!\n", encoding="utf-8")
    with pytest.raises(VisualError, match="edited outside"):
        generate_project_file(project, code)
    assert target.read_text(encoding="utf-8") == "# manually edited!\n"


def test_unowned_generated_file_protected(project):
    target = project.path / GENERATED_FILE
    target.write_text("# someone's work\n", encoding="utf-8")
    with pytest.raises(VisualError, match="already exists"):
        generate_project_file(project, compile_workspace(default_workspace()))
    assert target.read_text(encoding="utf-8") == "# someone's work\n"


def test_generated_file_symlink_protected(project, tmp_path):
    outside = tmp_path / "outside.py"
    outside.write_text("# not safe\n", encoding='utf-8')
    (project.path / GENERATED_FILE).symlink_to(outside)
    with pytest.raises(VisualError):
        generate_project_file(project, compile_workspace(default_workspace()))
    assert outside.read_text(encoding='utf-8') == "# not safe\n"


def test_workspace_folder_symlink_protected(project, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (project.path / ".discrat").symlink_to(outside, target_is_directory=True)
    with pytest.raises(VisualError, match="symbolic link"):
        save_workspace(project, default_workspace(), None)


def test_max_depth_and_invalid_block_structure():
    block = literal()
    for i in range(70):
        block = {"type": "discrat_join", "inputs": {"A": {"block": block}}}
    with pytest.raises(VisualError, match="nesting depth"):
        normalize_workspace(workspace(block))
    with pytest.raises(VisualError, match="block collection"):
        normalize_workspace({"blocks": []})


def test_max_workspace_bytes():
    with pytest.raises(VisualError, match="exceeds"):
        normalize_workspace({"blocks": {"blocks": []}, "other": "x" * MAX_WORKSPACE_BYTES})


def test_legacy_project_not_changed_by_workspace_save(project):
    before = (project.path / "discrat.json").read_bytes()
    save_workspace(project, default_workspace(), None)
    assert (project.path / "discrat.json").read_bytes() == before


def test_visual_metadata_not_exposed_in_python_editor(project):
    from discrat.editor_core import list_editable_files, read_text, EditorError
    save_workspace(project, default_workspace(), None)
    assert not any("visual-workspace" in name for name in list_editable_files(project))
    with pytest.raises(EditorError):
        read_text(project, ".discrat/visual-workspace.json")


def test_visual_workspace_survives_project_duplicate(tmp_path, project):
    manager = ProjectManager(tmp_path / "app-data", tmp_path / "projects")
    save_workspace(project, default_workspace(), None)
    generate_project_file(project, compile_workspace(default_workspace()))
    duplicate = manager.duplicate(project.id, "Visual Bot Copy")
    state, digest = load_workspace(duplicate)
    assert digest is not None
    assert state == default_workspace()
    assert (duplicate.path / GENERATED_FILE).is_file()


def test_generator_blocks_sibling_output_and_manifest_symlinks(project, tmp_path):
    code = compile_workspace(default_workspace())
    folder = project.path / ".discrat"
    folder.mkdir()
    outside = tmp_path / "manifest.json"
    outside.write_text('{"hello": "world"}', encoding='utf-8')
    (folder / "visual-manifest.json").symlink_to(outside)
    with pytest.raises(VisualError):
        generate_project_file(project, code)
    assert json.loads(outside.read_text()) == {"hello": "world"}
