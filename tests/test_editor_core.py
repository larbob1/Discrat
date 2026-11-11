from __future__ import annotations

from dataclasses import replace
import hashlib
import os
from pathlib import Path

import pytest

from discrat.editor_core import (
    EditorError, ExternalModificationError, FileSnapshot, create_file, format_python,
    list_editable_files, read_text, save_text, validate_python,
)
from discrat.projects import ProjectManager


@pytest.fixture
def project(tmp_path):
    manager = ProjectManager(tmp_path / "app-data", tmp_path / "projects")
    return manager.create("TestBot", "Blank Python")


def test_read_default_template(project):
    snapshot = read_text(project, "main.py")
    assert snapshot.relative == "main.py"
    assert "Discrat bot project" in snapshot.content
    assert len(snapshot.digest) == 64


def test_edit_and_save(project):
    current = read_text(project, "main.py")
    updated = save_text(project, current, 'print("new")\n')
    assert updated.digest != current.digest
    assert read_text(project, "main.py").content == 'print("new")\n'
    assert save_text(project, updated, 'print("new")\n').digest == updated.digest


def test_preserves_crlf_and_bom(project):
    target = project.path / "main.py"
    target.write_bytes(b'\xef\xbb\xbfprint("A")\r\nprint("B")\r\n')
    snap = read_text(project, "main.py")
    assert snap.bom is True and snap.newline == "\r\n"
    assert snap.content == 'print("A")\nprint("B")\n'
    save_text(project, snap, 'print("C")\n')
    assert target.read_bytes() == b'\xef\xbb\xbfprint("C")\r\n'


def test_preserves_unix_permissions(project):
    target = project.path / "main.py"
    target.chmod(0o744)
    save_text(project, read_text(project, "main.py"), "pass\n")
    if os.name == "posix":
        assert target.stat().st_mode & 0o777 == 0o744


def test_conflict_protects_external_modification(project):
    original = read_text(project, "main.py")
    (project.path / "main.py").write_text('print("external")\n', encoding="utf-8")
    with pytest.raises(ExternalModificationError):
        save_text(project, original, 'print("overwritten")\n')
    assert read_text(project, "main.py").content == 'print("external")\n'


def test_conflict_on_missing_digest(project):
    original = read_text(project, "main.py")
    with pytest.raises(ExternalModificationError):
        save_text(project, replace(original, digest=""), "pass\n")


def test_rejects_traversal_and_absolute_paths(project, tmp_path):
    paths = ("../outside.py", "/etc/passwd", "..\\secret.py", "a/../main.py", "C:/danger.py", "./.env", "foo/.venv/main.py")
    for name in paths:
        with pytest.raises(EditorError):
            read_text(project, name)


def test_rejects_reserved_and_sensitive_files(project):
    for name in ("discrat.json", ".env", ".env.example", "CON.py", "scripts/COM1.py", "foo.exe", "foo.sqlite3"):
        with pytest.raises(EditorError):
            create_file(project, name)


def test_can_create_nested_python_file(project):
    snap = create_file(project, "commands/ping.py")
    assert snap.content == ""
    assert snap.relative == "commands/ping.py"
    assert "commands/ping.py" in list_editable_files(project)
    with pytest.raises(EditorError):
        create_file(project, "commands/ping.py")


def test_filters_virtual_env_and_project_metadata(project):
    (project.path / ".venv").mkdir()
    (project.path / ".venv" / "test.py").write_text("oops")
    (project.path / "notes.md").write_text("# Hello")
    files = list_editable_files(project)
    assert "main.py" in files and "notes.md" in files
    assert "discrat.json" not in files
    assert ".venv/test.py" not in files


def test_symlink_is_rejected(project, tmp_path):
    outside = tmp_path / "outside.py"
    outside.write_text("print('secret')\n")
    link = project.path / "leak.py"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation isn't available")
    with pytest.raises(EditorError):
        read_text(project, "leak.py")
    assert "leak.py" not in list_editable_files(project)


def test_symlinked_directory_is_rejected(project, tmp_path):
    outside = tmp_path / "external"
    outside.mkdir()
    (outside / "hello.py").write_text("print('hello')")
    link = project.path / "outside"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation isn't available")
    with pytest.raises(EditorError):
        read_text(project, "outside/hello.py")


def test_invalid_binary_encoding_and_size(project):
    target = project.path / "main.py"
    target.write_bytes(b"\x00a")
    with pytest.raises(EditorError, match="Binary"):
        read_text(project, "main.py")
    target.write_bytes(b"\xff\xfe")
    with pytest.raises(EditorError, match="UTF-8"):
        read_text(project, "main.py")
    target.write_bytes(b"a" * (2 * 1024 * 1024 + 1))
    with pytest.raises(EditorError, match="2 MiB"):
        read_text(project, "main.py")


def test_python_syntax_validation():
    assert validate_python("x = 1\n") == []
    issue = validate_python("def x(:\n")[0]
    assert issue.line == 1
    assert issue.column > 0
    assert "invalid" in issue.message.lower()
    assert validate_python("async def ping():\n    await respond()\n") == []


def test_format_python():
    black = pytest.importorskip("black")
    assert format_python("x=1\n") == "x = 1\n"
    with pytest.raises(EditorError):
        format_python("def f(:\n")


def test_windows_path_validation(project):
    for name in ("foo?.py", "a|b.py", "NUL.txt", "CON.md", "folder /main.py", "a\\b.py"):
        with pytest.raises(EditorError):
            create_file(project, name)
