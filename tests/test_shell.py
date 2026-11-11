import pytest
pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from discrat.settings import Preferences, LEVELS, THEMES
from discrat.window import MainWindow, PAGES


def test_preferences_roundtrip(tmp_path):
    from PySide6.QtCore import QSettings
    store = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    prefs = Preferences(store)
    prefs.theme = "Light"
    prefs.experience = "Advanced"
    prefs.bot_python = "/test/runtime/python"
    assert prefs.bot_python == "/test/runtime/python"
    assert prefs.theme == "Light"
    assert prefs.experience == "Advanced"


def test_invalid_preferences(tmp_path):
    import pytest
    from PySide6.QtCore import QSettings
    prefs = Preferences(QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat))
    with pytest.raises(ValueError):
        prefs.theme = "Neon"
    with pytest.raises(ValueError):
        prefs.experience = "Impossible"


def test_window_navigation(qtbot, tmp_path):
    from PySide6.QtCore import QSettings
    prefs = Preferences(QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat))
    window = MainWindow(prefs)
    qtbot.addWidget(window)
    assert window.stack.count() == len(PAGES)
    window.open_page(6)
    assert window.breadcrumb.text() == "Settings"
    window.theme_select.setCurrentText("Light")
    window.level_select.setCurrentText("Intermediate")
    assert prefs.theme == "Light"
    assert prefs.experience == "Intermediate"
    assert window.level_status.text() == "Intermediate mode"


def test_layout_preferences_roundtrip(tmp_path):
    from PySide6.QtCore import QByteArray, QSettings
    prefs = Preferences(QSettings(str(tmp_path / "layout.ini"), QSettings.Format.IniFormat))
    assert not prefs.sidebar_collapsed
    prefs.sidebar_collapsed = True
    payload = QByteArray(b"saved splitter geometry")
    prefs.save_layout("projects", payload)
    assert prefs.sidebar_collapsed
    assert prefs.load_layout("projects") == payload
    prefs.reset_layout()
    assert not prefs.sidebar_collapsed
    assert prefs.load_layout("projects").isEmpty()
    with pytest.raises(ValueError):
        prefs.load_layout("unknown")


def test_compact_project_actions_and_sidebar_toggle(qtbot, tmp_path):
    from PySide6.QtCore import QSettings
    from discrat.projects import ProjectManager
    prefs = Preferences(QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat))
    projects = ProjectManager(tmp_path / "data", tmp_path / "projects")
    project = projects.create("Polish Test")
    window = MainWindow(prefs, projects)
    qtbot.addWidget(window)
    window.project_hub.select_project(project.id)
    assert window.project_hub.manage_button.isEnabled()
    assert window.project_hub.manage_actions["Create Backup"].isEnabled()
    assert len(window.project_hub.quick_buttons) == 4
    window._toggle_sidebar()
    assert prefs.sidebar_collapsed
    assert window.nav_buttons[0].text() == "▦"
    window.close()
    next_window = MainWindow(prefs, projects)
    qtbot.addWidget(next_window)
    assert next_window.sidebar.width() == 64
    next_window._reset_layout_ui()
    assert next_window.sidebar.width() == 198
    next_window.close()
