"""Qt integration tests (run on Linux/Windows with PySide6 + pytest-qt)."""
import pytest
pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QSettings, Qt
from discrat.editor_ui import EditorPage
from discrat.editor_core import create_file
from discrat.projects import ProjectManager
from discrat.window import MainWindow
from discrat.settings import Preferences


def test_editor_opens_entrypoint_and_saves(qtbot, tmp_path):
    manager = ProjectManager(tmp_path / "data", tmp_path / "projects")
    project = manager.create("Test Editor", "Blank Python")
    page = EditorPage(manager)
    qtbot.addWidget(page)
    assert page.set_project(project)
    tab = page._current_tab()
    assert tab.snapshot.relative == "main.py"
    tab.editor.insertPlainText("\nprint('test edit')\n")
    assert page.has_unsaved_for(project.id)
    assert page.save_all()
    assert not page.has_unsaved_for(project.id)
    assert "test edit" in (project.path / "main.py").read_text()
    page.close()


def test_editor_creates_file_and_flags_syntax(qtbot, tmp_path):
    manager = ProjectManager(tmp_path / "data", tmp_path / "projects")
    project = manager.create("Syntax", "Blank Python")
    page = EditorPage(manager)
    qtbot.addWidget(page)
    page.set_project(project)
    snap = create_file(project, "commands/test.py")
    page.refresh_tree()
    assert page.open_file(snap.relative)
    tab = page._current_tab()
    tab.editor.setPlainText("def broken(:\n")
    issues = page.validate_current()
    assert issues and issues[0].line == 1
    assert "Syntax error" in page.message.text()
    page.close()


def test_window_includes_editor_and_project_integrations(qtbot, tmp_path):
    manager = ProjectManager(tmp_path / "data", tmp_path / "projects")
    project = manager.create("Example", "Discord Bot Starter")
    store = QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat)
    window = MainWindow(Preferences(store), manager)
    qtbot.addWidget(window)
    window._on_project_opened(project)
    window.open_page(2)
    assert window.editor.project.id == project.id
    assert window.stack.currentWidget() is window.editor
    assert window.editor.tabs.count() == 1
    window.close()
