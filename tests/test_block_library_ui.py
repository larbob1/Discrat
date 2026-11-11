"""GUI smoke test (runs with PySide6 + pytest-qt on Windows/Linux)."""
import pytest
pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from discrat.block_library import new_definition, save_library
from discrat.block_library_ui import BlockLibraryPage
from discrat.projects import ProjectManager


def test_block_library_page_displays_custom_blocks(qtbot, tmp_path):
    manager = ProjectManager(tmp_path / "app", tmp_path / "projects")
    project = manager.create("Library Bot", "Discord Bot Starter")
    page = BlockLibraryPage(manager)
    qtbot.addWidget(page)
    page.set_project(project)
    assert page.add_button.isEnabled()
    assert page.list.count() == 0
    doc = {"schema_version": 1, "blocks": [new_definition("My Log", "log", "LOG ")]}
    save_library(project, doc, None)
    page.set_project(project)
    assert page.list.count() == 1
    assert "My Log" in page.list.item(0).text()
    page.list.setCurrentRow(0)
    assert page.edit_button.isEnabled()
    assert page.delete_button.isEnabled()
