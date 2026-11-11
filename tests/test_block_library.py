"""v0.7.0 tests — native project-scoped block recipes and expanded generator."""
import ast
import json
from pathlib import Path
import zipfile
import pytest

from discrat.projects import ProjectManager
from discrat.block_library import (
    new_definition, validate_library, empty_library, load_library, save_library,
    import_library, export_library, custom_map, validate_definition,
)
from discrat.visual_core import (
    VisualError, default_workspace, compile_workspace, save_workspace, load_workspace,
    generate_project_file,
)


def w(*blocks):
    return {"blocks": {"languageVersion": 0, "blocks": list(blocks)}}


def literal(text):
    return {"type": "text", "fields": {"TEXT": text}}


def input_block(type, **items):
    return {"type": type, "inputs": {key: {"block": value} for key, value in items.items()}}


def command(body):
    return {"type": "discrat_command", "fields": {"NAME": "hello", "DESCRIPTION": "Hello"},
            "inputs": {"DO": {"block": body}}}


@pytest.fixture
def bot(tmp_path):
    manager = ProjectManager(tmp_path / "app", tmp_path / "projects")
    return manager, manager.create("Advanced", "Discord Bot Starter")


def test_create_save_reload_library_and_optimistic_lock(bot):
    _, project = bot
    definition = new_definition("My Greeting", "text", "Hello!")
    doc = {"schema_version": 1, "blocks": [definition]}
    loaded, digest = load_library(project)
    assert loaded == empty_library() and digest is None
    first_digest = save_library(project, doc, None)
    assert load_library(project) == (doc, first_digest)
    assert first_digest == save_library(project, doc, first_digest)
    with pytest.raises(VisualError, match="changed on disk"):
        save_library(project, doc, None)


def test_library_is_copied_with_project_and_backup(bot):
    manager, project = bot
    doc = {"schema_version": 1, "blocks": [new_definition("Logger", "log", "LOG: ")]}
    save_library(project, doc, None)
    copied = manager.duplicate(project.id, "Advanced Copy")
    assert load_library(copied)[0] == doc
    backup = manager.create_backup(project.id)
    with zipfile.ZipFile(backup) as archive:
        assert any(name.endswith(".discrat/block-library.json") for name in archive.namelist())


def test_portable_export_and_merge(bot, tmp_path):
    manager, project = bot
    greet = new_definition("Hello block", "reply", "Hi ", ephemeral=True)
    doc = {"schema_version": 1, "blocks": [greet]}
    digest = save_library(project, doc, None)
    target = tmp_path / "export.json"
    export_library(doc, target, project)
    assert json.loads(target.read_text()) == doc
    second = manager.create("Other")
    imported, imported_digest = import_library(second, target, None)
    assert imported == doc and imported_digest
    again, newer_digest = import_library(second, target, imported_digest)
    assert again == doc and newer_digest
    assert load_library(project)[1] == digest


def test_import_collision_rejected_transactionally(bot, tmp_path):
    _, project = bot
    original = new_definition("Original", "reply")
    doc = {"schema_version": 1, "blocks": [original]}
    digest = save_library(project, doc, None)
    changed = {**original, "text": "Different"}
    path = tmp_path / "evil.json"
    path.write_text(json.dumps({"schema_version": 1, "blocks": [changed]}))
    with pytest.raises(VisualError, match="collision"):
        import_library(project, path, digest)
    assert load_library(project) == (doc, digest)


def test_untrusted_json_rejected_without_execution(tmp_path, bot):
    _, project = bot
    cases = [
        {"schema_version": 1, "blocks": [{"id": "a" * 12, "label": "X", "kind": "python", "code": "exec('X')"}]},
        {"schema_version": 1, "blocks": [{"id": "a" * 12, "label": "hi %1", "kind": "log"}]},
        {"schema_version": 1, "blocks": [{"id": "a" * 12, "label": "X", "kind": "log"}] * 2},
        {"schema_version": 1, "blocks": []} | {"schema_version": 100},
        {"schema_version": 1, "blocks": [{"id": "z" * 12, "label": "A", "kind": "log"}]},
    ]
    for data in cases:
        with pytest.raises(VisualError):
            validate_library(data)
    with pytest.raises(VisualError):
        export_library(empty_library(), project.path / ".discrat" / "block-library.json", project)
    source = tmp_path / "file.json"
    source.write_text(json.dumps(empty_library()))
    symlink = tmp_path / "alias.json"
    symlink.symlink_to(source)
    with pytest.raises(VisualError, match="regular JSON"):
        import_library(project, symlink, None)


def test_custom_reply_text_join_and_log_generate_valid_python():
    greet = new_definition("Greeting", "text", "Hello")
    join = new_definition("Custom Join", "join", "--")
    reply = new_definition("Custom Reply", "reply", "prefix ", ephemeral=True)
    log = new_definition("Custom Log", "log", "debug: ")
    library = {"schema_version": 1, "blocks": [greet, join, reply, log]}
    names = {d["label"]: "discrat_custom_" + d["id"] for d in library["blocks"]}
    text = {"type": names["Greeting"], "fields": {"TEXT": "I can edit"}}
    joined = input_block(names["Custom Join"], A=text, B=literal("there"))
    reply_block = input_block(names["Custom Reply"], MESSAGE=joined)
    log_block = input_block(names["Custom Log"], MESSAGE=literal("saved"))
    reply_block["next"] = {"block": log_block}
    source = compile_workspace(w(command(reply_block)), library)
    assert "I can edit" in source and "--" in source
    assert "ephemeral=True" in source and "prefix " in source and "debug: " in source
    ast.parse(source)


def test_custom_block_without_definition_fails():
    output = command({"type": "discrat_custom_a1b2c3d4e5f6", "inputs": {"MESSAGE": {"block": literal("Hi")}}})
    with pytest.raises(VisualError, match="Unsupported action"):
        compile_workspace(w(output))


def test_conditional_repeat_and_member_join_event():
    reply = input_block("discrat_reply", MESSAGE=literal("Yes"))
    otherwise = input_block("discrat_log", MESSAGE=literal("No"))
    conditional = input_block("discrat_if", CONDITION={"type": "logic_boolean", "fields": {"BOOL": "TRUE"}}, DO=reply, ELSE=otherwise)
    repeated = input_block("discrat_repeat", COUNT={"type": "math_number", "fields": {"NUM": 2}}, DO=conditional)
    greet = input_block("discrat_welcome_channel", MESSAGE={"type": "discrat_member_name"})
    joins = {"type": "discrat_on_member_join", "inputs": {"DO": {"block": greet}}}
    source = compile_workspace(w(command(repeated), joins))
    assert "for _discrat_loop_" in source
    assert "range(max(0, min(25" in source
    assert "if bool(True):" in source
    assert "intents.members = True" in source
    assert "async def on_member_join" in source
    assert "member.guild.system_channel.send" in source
    ast.parse(source)


def test_disallowed_scopes_rejected():
    with pytest.raises(VisualError, match="Member Name"):
        compile_workspace(w(command(input_block("discrat_reply", MESSAGE={"type": "discrat_member_name"}))))
    with pytest.raises(VisualError, match="require an On Member Join"):
        compile_workspace(w(command(input_block("discrat_welcome_channel", MESSAGE=literal("Hi")))))
    with pytest.raises(VisualError, match="Only one On Member Join"):
        compile_workspace(w({"type": "discrat_on_member_join"}, {"type": "discrat_on_member_join"}))


def test_python_injection_stays_in_strings():
    data = "Hello'); __import__('os').system('NOPE') #"
    block = new_definition("Message", "reply", data)
    library = {"schema_version": 1, "blocks": [block]}
    source = compile_workspace(w(command(input_block("discrat_custom_" + block["id"], MESSAGE=literal(data)))), library)
    tree = ast.parse(source)
    assert not any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "system" for node in ast.walk(tree))


def test_library_and_workspace_round_trip_with_codegen(bot):
    _, project = bot
    definition = new_definition("My Log", "log", "LOG ")
    document = {"schema_version": 1, "blocks": [definition]}
    save_library(project, document, None)
    workspace = w(command(input_block("discrat_custom_" + definition["id"], MESSAGE=literal("Hello"))))
    save_workspace(project, workspace, None)
    loaded, _ = load_workspace(project)
    code = compile_workspace(loaded, load_library(project)[0])
    generated = generate_project_file(project, code)
    assert generated.is_file()
    assert "LOG " in generated.read_text()
