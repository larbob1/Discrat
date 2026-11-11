"""Qt UI integration checks (require PySide6 and pytest-qt)."""
import pytest
pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QLineEdit
from discrat.projects import ProjectManager
from discrat.settings import Preferences
from discrat.window import MainWindow
from discrat.runtime_ui import TokenDialog
from discrat.credentials import TokenVault


def test_bot_page_lists_projects_and_is_disabled_until_prepared(qtbot, tmp_path):
    store = QSettings(str(tmp_path / "preferences.ini"), QSettings.Format.IniFormat)
    manager = ProjectManager(tmp_path / "data", tmp_path / "projects")
    project = manager.create("Example Bot", "Discord Bot Starter")
    window = MainWindow(Preferences(store), manager)
    qtbot.addWidget(window)
    window.open_page(3)
    assert window.bot_manager.list.count() == 1
    assert window.bot_manager.selected_project().id == project.id
    assert not window.bot_manager.start_button.isEnabled()
    assert window.bot_manager.prepare_button.isEnabled()
    assert "Not verified" in window.bot_manager.status.text()
    window.close()


def test_bot_token_dialog_never_displays_saved_secret(qtbot, tmp_path):
    pm = ProjectManager(tmp_path / "db", tmp_path / "projects")
    project = pm.create("New")
    vault = TokenVault()
    vault._persistent = None
    assert not vault.store(project.id, "sample.secret.token")
    dialog = TokenDialog(project, vault)
    qtbot.addWidget(dialog)
    assert dialog.token.echoMode() == QLineEdit.EchoMode.Password
    assert dialog.token.text() == ""
    assert "sample.secret.token" not in dialog.info.text()
    dialog.close()
