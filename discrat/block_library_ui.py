"""Project-scoped custom block library editor; Qt-only view layer."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
    QPushButton, QTextEdit, QVBoxLayout, QWidget,
)

from .block_library import (
    KINDS, empty_library, export_library, import_library, load_library,
    new_definition, save_library, validate_definition,
)
from .project_ui import action, text_label
from .projects import Project, ProjectError, ProjectManager
from .visual_core import VisualError, load_workspace


class DefinitionDialog(QDialog):
    def __init__(self, parent=None, definition=None):
        super().__init__(parent)
        self.definition = definition
        self.setWindowTitle("Edit Custom Block" if definition else "Create Custom Block")
        self.setMinimumWidth(425)
        root = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(definition["label"] if definition else "My Reply")
        self.name.setMaxLength(55)
        form.addRow("Block label", self.name)
        self.kind = QComboBox()
        for key, label in (("reply", "Reply in slash command"), ("log", "Print to console"),
                           ("text", "Editable text value"), ("join", "Join two text values")):
            self.kind.addItem(label, key)
        if definition:
            self.kind.setCurrentIndex(KINDS.index(definition["kind"]))
        form.addRow("Recipe", self.kind)
        self.prefix = QLineEdit(definition["text"] if definition else "")
        self.prefix.setMaxLength(500)
        form.addRow("Text / prefix / separator", self.prefix)
        self.private = QCheckBox("Reply is visible only to the command user")
        self.private.setChecked(definition["ephemeral"] if definition else False)
        form.addRow("", self.private)
        root.addLayout(form)
        note = QLabel("Reply and Log add an input for a message. Text adds an editable text field. "
                      "Join adds two text inputs. Blocks use safe built-in recipes; they cannot run arbitrary code.")
        note.setWordWrap(True)
        root.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _accept(self):
        try:
            result = self.result_definition()
        except VisualError as exc:
            QMessageBox.warning(self, "Invalid block", str(exc))
            return
        self._result = result
        self.accept()

    def result_definition(self):
        if self.definition is None:
            return new_definition(self.name.text(), self.kind.currentData(), self.prefix.text(), ephemeral=self.private.isChecked())
        return validate_definition({**self.definition, "label": self.name.text(),
                                    "kind": self.kind.currentData(), "text": self.prefix.text(),
                                    "ephemeral": self.private.isChecked()})


def workspace_uses_type(workspace: dict, block_type: str) -> bool:
    """Check connected blocks and shadow blocks, including nested substatements."""
    def visit(block):
        if not isinstance(block, dict):
            return False
        if block.get("type") == block_type:
            return True
        for conn in block.get("inputs", {}).values():
            if isinstance(conn, dict) and (visit(conn.get("block")) or visit(conn.get("shadow"))):
                return True
        return visit(block.get("next", {}).get("block"))
    return any(visit(block) for block in workspace.get("blocks", {}).get("blocks", []))


class BlockLibraryPage(QWidget):
    changed = Signal(object)
    project_selected = Signal(object)

    def __init__(self, manager: ProjectManager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.project: Project | None = None
        self.document = empty_library()
        self.digest: str | None = None
        self.unsaved_guard = None
        self._build()
        self.refresh_projects()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 21, 24, 18)
        root.setSpacing(12)
        row = QHBoxLayout()
        row.addWidget(text_label("Custom Block Library", "heading"))
        row.addStretch()
        self.picker = QComboBox()
        self.picker.setMinimumWidth(215)
        self.picker.currentIndexChanged.connect(self._select_picker)
        row.addWidget(self.picker)
        root.addLayout(row)
        explainer = text_label(
            "Build reusable blocks for the selected project. Imported libraries are portable JSON, "
            "not executable code. Custom blocks appear in the Advanced Visual Editor toolbox.", "muted", True)
        root.addWidget(explainer)
        panel = QFrame()
        panel.setObjectName("card")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(15, 17, 15, 15)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._update_actions)
        layout.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        self.add_button = action("+ Create Block", self._create, True)
        self.edit_button = action("Edit", self._edit)
        self.delete_button = action("Delete", self._delete)
        self.import_button = action("Import Library…", self._import)
        self.export_button = action("Export Library…", self._export)
        for button in (self.add_button, self.edit_button, self.delete_button,
                       self.import_button, self.export_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        root.addWidget(panel, 1)
        self.note = text_label("Select a project to manage custom blocks.", "muted", True)
        root.addWidget(self.note)
        self._update_actions()

    def _update_actions(self, *_args):
        available = self.project is not None and not self.project.missing
        selected = self.list.currentRow() >= 0
        self.add_button.setEnabled(available)
        self.import_button.setEnabled(available)
        self.export_button.setEnabled(available)
        self.edit_button.setEnabled(available and selected)
        self.delete_button.setEnabled(available and selected)

    def refresh_projects(self):
        project_id = self.project.id if self.project else None
        self.picker.blockSignals(True)
        self.picker.clear()
        self.picker.addItem("Select a project…", None)
        for item in self.manager.list_projects():
            if not item.missing:
                self.picker.addItem(item.name, item.id)
                if item.id == project_id:
                    self.picker.setCurrentIndex(self.picker.count() - 1)
        self.picker.blockSignals(False)
        if project_id and self.picker.currentData() is None:
            self.project = None
            self.document = empty_library()
            self.digest = None
            self._render()

    def _select_picker(self, index):
        project_id = self.picker.itemData(index) if index >= 0 else None
        if project_id:
            try:
                self.set_project(self.manager.get(project_id))
            except (VisualError, ProjectError, OSError) as exc:
                self._error(exc)
        else:
            self.project = None
            self.document = empty_library()
            self.digest = None
            self._render()

    def set_project(self, project: Project):
        document, digest = load_library(project)
        self.project = project
        self.document = document
        self.digest = digest
        self.refresh_projects()
        self._render()
        self.project_selected.emit(project)

    def _render(self):
        self.list.clear()
        for definition in self.document["blocks"]:
            self.list.addItem(f"{definition['label']}    ·    {definition['kind'].capitalize()} recipe")
        self.note.setText(f"{len(self.document['blocks'])}/64 custom blocks in this project's library. "
                          "Create or import blocks to use them in the Advanced Visual Editor.")
        self._update_actions()

    def _error(self, exc):
        QMessageBox.warning(self, "Block Library", str(exc))
        self.note.setText(str(exc))

    def _can_edit(self):
        if not self.project:
            return False
        if self.unsaved_guard and self.unsaved_guard(self.project.id):
            self._error("Save your unsaved visual blocks before changing the library.")
            return False
        return True

    def _save(self, document):
        try:
            digest = save_library(self.project, document, self.digest)
        except (VisualError, OSError) as exc:
            self._error(exc)
            return False
        self.digest = digest
        self.document = document
        self._render()
        self.changed.emit(self.project)
        return True

    def _create(self):
        if not self._can_edit():
            return
        dialog = DefinitionDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            updated = {**self.document, "blocks": [*self.document["blocks"], dialog._result]}
            self._save(updated)

    def _selected(self):
        row = self.list.currentRow()
        if row < 0 or row >= len(self.document["blocks"]):
            return None
        return self.document["blocks"][row]

    def _used(self, definition: dict) -> bool:
        if not self.project:
            return False
        state, _ = load_workspace(self.project)
        return workspace_uses_type(state, "discrat_custom_" + definition["id"])

    def _edit(self):
        definition = self._selected()
        if definition is None or not self._can_edit():
            return
        dialog = DefinitionDialog(self, definition)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            if dialog._result["kind"] != definition["kind"] and self._used(definition):
                raise VisualError("This block is already used. Recipe changes would invalidate existing connections; create a new block instead.")
        except (VisualError, OSError) as exc:
            self._error(exc)
            return
        document = {**self.document, "blocks": [dialog._result if b["id"] == definition["id"] else b for b in self.document["blocks"]]}
        self._save(document)

    def _delete(self):
        definition = self._selected()
        if definition is None or not self._can_edit():
            return
        try:
            if self._used(definition):
                raise VisualError("This block is still used in the saved visual workspace. Remove its instances before deleting the definition.")
        except (VisualError, OSError) as exc:
            self._error(exc)
            return
        if QMessageBox.question(self, "Delete Custom Block", f"Delete '{definition['label']}' from this project's library?") != QMessageBox.StandardButton.Yes:
            return
        document = {**self.document, "blocks": [b for b in self.document["blocks"] if b["id"] != definition["id"]]}
        self._save(document)

    def _import(self):
        if not self._can_edit():
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Import Block Library", "", "Block Library JSON (*.json)")
        if not filename:
            return
        try:
            self.document, self.digest = import_library(self.project, Path(filename), self.digest)
            self._render()
            self.changed.emit(self.project)
        except (VisualError, OSError, ValueError) as exc:
            self._error(exc)

    def _export(self):
        if not self.project:
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Export Block Library", "discrat-blocks.json", "JSON (*.json)")
        if filename:
            try:
                export_library(self.document, Path(filename), self.project)
            except (VisualError, OSError) as exc:
                self._error(exc)
