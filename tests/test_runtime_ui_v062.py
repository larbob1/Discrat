"""Qt behavior tests for the v0.6.2 editable environment form.

These run on a workstation with PySide6 and pytest-qt installed; the headless
CI environment may skip this suite.
"""
import pytest
pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QMessageBox

from discrat.credentials import TokenVault
from discrat.projects import ProjectManager
from discrat.runtime_config import EnvironmentStore
from discrat.runtime_ui import EnvironmentDialog


class TestKeyring:
    def __init__(self):
        self.values = {}

    def set_password(self, service, user, password):
        self.values[(service, user)] = password

    def get_password(self, service, user):
        return self.values.get((service, user))

    def delete_password(self, service, user):
        self.values.pop((service, user), None)


def test_underscore_name_edit_and_token_saved_separately(qtbot, tmp_path, monkeypatch):
    pm = ProjectManager(tmp_path / "data", tmp_path / "projects")
    project = pm.create("Imported Custom Bot")
    store = EnvironmentStore(pm.data_dir)
    vault = TokenVault(backend=TestKeyring())
    dialog = EnvironmentDialog(project, store, vault)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.name_input.setFocus()
    qtbot.keyClicks(dialog.name_input, "GUILD_ID")
    qtbot.keyClicks(dialog.value_input, "123456789")
    assert dialog.name_input.text() == "GUILD_ID"
    qtbot.mouseClick(dialog.add_button, Qt.MouseButton.LeftButton)
    assert dialog.table.item(0, 0).text() == "GUILD_ID"
    assert dialog.table.item(0, 1).text() == "123456789"
    # A second variable must append, not overwrite a stale table current row.
    dialog.name_input.setText("SECOND_ID")
    dialog.value_input.setText("22")
    assert dialog._add_or_update() is True
    assert dialog.table.rowCount() == 2
    assert dialog.table.item(0, 0).text() == "GUILD_ID"
    assert dialog.table.item(1, 0).text() == "SECOND_ID"
    dialog.alias.setText("BOT_TOKEN")
    dialog.token.setText("safely.stored.sample")
    assert dialog.token.echoMode() == QLineEdit.EchoMode.Password
    dialog._save()
    assert store.load(project.id).variables == {"GUILD_ID": "123456789", "SECOND_ID": "22"}
    assert store.load(project.id).token_alias == "BOT_TOKEN"
    assert vault.get(project.id) == "safely.stored.sample"
    assert b"safely.stored.sample" not in store.db_path.read_bytes()


def test_paste_token_assignment_goes_to_password_field(qtbot, tmp_path):
    pm = ProjectManager(tmp_path / "data", tmp_path / "projects")
    project = pm.create("Custom Bot")
    store = EnvironmentStore(pm.data_dir)
    vault = TokenVault(backend=TestKeyring())
    dialog = EnvironmentDialog(project, store, vault)
    qtbot.addWidget(dialog)
    dialog.name_input.setText("TOKEN=fake.token.test")
    assert dialog._add_or_update() is True
    assert dialog.table.rowCount() == 0
    assert dialog.token.text() == "fake.token.test"
    assert dialog.alias.text() == "TOKEN"
    dialog._save()
    assert store.load(project.id).token_alias == "TOKEN"
    assert vault.get(project.id) == "fake.token.test"
    assert b"fake.token.test" not in store.db_path.read_bytes()
