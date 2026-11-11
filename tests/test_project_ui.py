"""Run with PySide6 + pytest-qt; QT_QPA_PLATFORM=offscreen on headless Linux."""
import pytest
pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QSettings
from discrat.projects import ProjectManager
from discrat.settings import Preferences
from discrat.window import MainWindow, PAGES


def test_projects_ui_refresh_and_recent_dashboard(qtbot, tmp_path):
    prefs = Preferences(QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat))
    manager = ProjectManager(tmp_path / "appdata", tmp_path / "projects")
    window = MainWindow(prefs, manager)
    qtbot.addWidget(window)
    assert len(PAGES) == window.stack.count() == 7
    assert window.project_hub.list.count() == 0
    project = manager.create("First Bot", "Blank Python")
    window.project_hub.refresh()
    assert window.project_hub.list.count() == 1
    assert "1 Project" == window.dashboard.count.text()
    window.project_hub.select_project(project.id)
    assert window.project_hub.project_title.text() == "First Bot"
    assert window.project_hub.tree.topLevelItemCount() >= 3
    window.project_hub.open_selected()
    assert window.current_project.id == project.id
    assert "First Bot" in window.status_label.text()
    assert window.stack.currentIndex() == 1


def test_theme_text_labels_have_no_box_background(qtbot, tmp_path):
    prefs = Preferences(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    manager = ProjectManager(tmp_path / "data", tmp_path / "projects")
    window = MainWindow(prefs, manager)
    qtbot.addWidget(window)
    for theme in ("Dark", "Light"):
        window.theme_select.setCurrentText(theme)
        css = window.styleSheet()
        assert "QLabel { background: transparent; border: none; padding: 0; }" in css
    window.open_page(6)
    assert window.breadcrumb.text() == "Settings"


def test_current_project_status_updates_after_rename_and_trash(qtbot, tmp_path):
    prefs = Preferences(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    manager = ProjectManager(tmp_path / "data", tmp_path / "projects")
    window = MainWindow(prefs, manager)
    qtbot.addWidget(window)
    project = manager.create("Old")
    window.project_hub.refresh()
    window.project_hub.select_project(project.id)
    window.project_hub.open_selected()
    manager.rename(project.id, "New")
    window.project_hub.refresh()
    assert "New" in window.status_label.text()
    manager.move_to_trash(project.id)
    window.project_hub.refresh()
    assert window.current_project is None
    assert "No bot running" in window.status_label.text()
