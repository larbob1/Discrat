"""v0.8.0: read-only, project-wide diagnostics and log filters."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from discrat.project_health import check_project
from discrat.log_filter import filtered_logs
from discrat.projects import ProjectManager
from discrat.visual_core import (
    default_workspace, save_workspace, compile_workspace, generate_project_file,
)


@pytest.fixture
def project(tmp_path):
    manager = ProjectManager(tmp_path / "db", tmp_path / "projects")
    return manager.create("Check Me", "Discord Bot Starter")


def test_valid_project_has_no_errors_and_does_not_execute_source(project):
    (project.path / "never_run.py").write_text('raise RuntimeError("would run if imported")\n')
    report = check_project(project)
    assert report.errors == 0
    assert report.files_checked == 2


def test_all_python_files_checked_and_locations_reported(project):
    nested = project.path / "commands"
    nested.mkdir()
    (nested / "bad.py").write_text("def no(:\n")
    report = check_project(project)
    matches = [issue for issue in report.issues if issue.code == "syntax"]
    assert len(matches) == 1
    assert matches[0].path == "commands/bad.py"
    assert matches[0].line == 1
    assert report.errors == 1


def test_missing_entrypoint_and_broken_workspace_are_reported(project):
    (project.path / "main.py").unlink()
    folder = project.path / ".discrat"
    folder.mkdir()
    (folder / "visual-workspace.json").write_text('{"blocks":[]}', encoding="utf-8")
    report = check_project(project)
    assert "entrypoint" in {issue.code for issue in report.issues}
    assert "visual-workspace" in {issue.code for issue in report.issues}


def test_valid_saved_visual_blocks_remind_user_to_generate(project):
    saved = default_workspace()
    save_workspace(project, saved, None)
    report = check_project(project)
    assert report.errors == 0
    assert "visual-not-generated" in {issue.code for issue in report.issues}


def test_generated_file_is_verified_without_changing_it(project):
    state = default_workspace()
    save_workspace(project, state, None)
    generated = generate_project_file(project, compile_workspace(state))
    initial = check_project(project)
    assert not any(issue.code.startswith("visual-") for issue in initial.issues)
    with generated.open("a") as handle:
        handle.write("\n# manually edited\n")
    after = check_project(project)
    assert any(issue.code == "visual-modified" for issue in after.issues)
    assert "# manually edited" in generated.read_text()


def test_broken_manifest_does_not_crash_health_check(project):
    state = default_workspace()
    save_workspace(project, state, None)
    generate_project_file(project, compile_workspace(state))
    (project.path / ".discrat" / "visual-manifest.json").write_text("broken")
    report = check_project(project)
    assert any(issue.code == "visual-manifest" for issue in report.issues)


def test_no_symlinks_followed_and_secrets_not_inspected(project, tmp_path):
    private = tmp_path / "external"
    private.mkdir()
    (private / "bad.py").write_text("def broken(:\n")
    (project.path / "external").symlink_to(private, target_is_directory=True)
    (project.path / "linked.py").symlink_to(private / "bad.py")
    (project.path / ".env").write_text("PRIVATE_BOT_TOKEN=do_not_show")
    report = check_project(project)
    assert report.errors == 0
    assert any(issue.code == "symlink" for issue in report.issues)
    assert all("do_not_show" not in issue.message for issue in report.issues)
    assert all("external/bad.py" != issue.path for issue in report.issues)


def test_large_scan_is_bounded(project):
    folder = project.path / "many"
    folder.mkdir()
    for i in range(270):
        (folder / f"file{i:03}.py").write_text("pass\n")
    report = check_project(project)
    assert report.files_checked == 250
    assert any(issue.code == "scan-limit" for issue in report.issues)


def test_logs_filter_case_insensitive_and_error_only():
    history = [
        "[10:00:00] Bot connected", "[10:00:01] Traceback (most recent call last):",
        "[10:00:02] RuntimeError: guild id missing", "[10:00:03] Running normally",
    ]
    assert filtered_logs(history, "BOT") == history[:1]
    assert filtered_logs(history, errors_only=True) == history[1:3]
    assert filtered_logs(history, "runtime", True) == history[2:3]
    assert filtered_logs(history, "Nothing") == []
    assert history[1] == "[10:00:01] Traceback (most recent call last):"
