"""Qt GUI integration tests (skipped in headless build-only environment)."""
import pytest
pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QSettings
from discrat.projects import ProjectManager
from discrat.health_ui import ProjectHealthDialog
from discrat.settings import Preferences
from discrat.window import MainWindow


def test_project_health_dialog_displays_errors(qtbot, tmp_path):
    manager = ProjectManager(tmp_path / "db", tmp_path / "projects")
    project = manager.create("Health", "Blank Python")
    (project.path / "main.py").write_text("def broken(:\n")
    dialog = ProjectHealthDialog(project)
    qtbot.addWidget(dialog)
    assert "1 error" in dialog.summary.text()
    assert dialog.results.topLevelItemCount() == 1
    assert dialog.results.topLevelItem(0).text(1) == "main.py"


def test_window_integrated_navigation_and_log_search(qtbot, tmp_path):
    manager = ProjectManager(tmp_path / "data", tmp_path / "projects")
    project = manager.create("Integrated", "Blank Python")
    prefs = Preferences(QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat))
    prefs.experience = "Intermediate"
    window = MainWindow(prefs, manager)
    qtbot.addWidget(window)
    window._open_python_project(project)
    assert window.stack.currentIndex() == 2
    window._open_runtime_project(project)
    assert window.stack.currentIndex() == 3
    window.runtime._emit(project.id, "log", "Hello server")
    window.runtime._emit(project.id, "log", "RuntimeError: bad config")
    window.bot_manager._poll()
    window.bot_manager.log_search.setText("bad config")
    assert "bad config" in window.bot_manager.console.toPlainText()
    assert "Hello server" not in window.bot_manager.console.toPlainText()
    window.close()
