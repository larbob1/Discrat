"""Native Qt project dashboard and manager UI for Discrat v0.2.0."""
from __future__ import annotations

from datetime import datetime
import os
import zipfile
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMenu,
    QListWidgetItem, QMessageBox, QPushButton, QPlainTextEdit, QSplitter,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QInputDialog,
)

from .projects import Project, ProjectError, ProjectManager, NEW_PROJECT_TEMPLATES, EXCLUDE_DIRS
from .bot_import import inspect_bot, import_bot, ImportPreview


def text_label(text: str = "", style: str = "", wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    widget.setWordWrap(wrap)
    if style:
        widget.setObjectName(style)
    return widget


def pretty_date(value: str) -> str:
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%b %d, %Y  %I:%M %p")
    except ValueError:
        return "Unknown"


def action(text: str, callback, primary: bool = False) -> QPushButton:
    btn = QPushButton(text)
    if primary:
        btn.setObjectName("primary")
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.clicked.connect(callback)
    return btn


class NewProjectDialog(QDialog):
    def __init__(self, initial_folder: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create Project")
        self.setMinimumWidth(510)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(14)
        layout.addWidget(text_label("Create a new bot project", "subheading"))
        layout.addWidget(text_label("Projects are saved as normal folders you can move or open in other editors.", "muted", True))
        form = QFormLayout()
        form.setSpacing(12)
        self.name = QLineEdit()
        self.name.setPlaceholderText("My Discord Bot")
        self.name.setMaxLength(64)
        form.addRow("Project name", self.name)
        self.template = QComboBox()
        self.template.addItems(NEW_PROJECT_TEMPLATES)
        form.addRow("Template", self.template)
        folder_row = QHBoxLayout()
        self.folder = QLineEdit(str(initial_folder))
        self.folder.setReadOnly(True)
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(action("Browse…", self._browse))
        form.addRow("Save in", folder_row)
        layout.addLayout(form)
        layout.addWidget(text_label("Discord Bot Starter provides example Python code. Use Bot Manager to prepare an environment and run the bot.", "muted", True))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Create Project")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.name.setFocus()

    def _browse(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose project location", self.folder.text())
        if folder:
            self.folder.setText(folder)


class ImportBotDialog(QDialog):
    """Bring an existing Python bot into Discrat without changing its source."""
    def __init__(self, initial_folder: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import Existing Python Bot")
        self.setMinimumWidth(600)
        self.preview: ImportPreview | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(12)
        layout.addWidget(text_label("Import an existing bot", "subheading"))
        layout.addWidget(text_label(
            "Choose a Python bot folder or ZIP. Discrat makes a NEW copy; your original files are never edited or run during import.",
            "muted", True))
        form = QFormLayout()
        self.source_kind = QComboBox()
        self.source_kind.addItems(["Folder", "ZIP file"])
        self.source_kind.currentIndexChanged.connect(self._source_changed)
        form.addRow("Source type", self.source_kind)
        source_row = QHBoxLayout()
        self.source_path = QLineEdit()
        self.source_path.setReadOnly(True)
        source_row.addWidget(self.source_path, 1)
        source_row.addWidget(action("Browse…", self._browse_source))
        form.addRow("Import from", source_row)
        self.name = QLineEdit()
        self.name.setMaxLength(64)
        self.name.setPlaceholderText("Imported Bot")
        form.addRow("Project name", self.name)
        self.entrypoint = QComboBox()
        self.entrypoint.setEnabled(False)
        form.addRow("Startup file", self.entrypoint)
        folder_row = QHBoxLayout()
        self.destination = QLineEdit(str(initial_folder))
        self.destination.setReadOnly(True)
        folder_row.addWidget(self.destination, 1)
        folder_row.addWidget(action("Browse…", self._browse_destination))
        form.addRow("Save copy in", folder_row)
        layout.addLayout(form)
        self.summary = text_label("Choose a source to inspect Python files and select a startup script.", "muted", True)
        layout.addWidget(self.summary)
        layout.addWidget(text_label(
            "For safety, virtual environments, .env credentials, keys, caches, and logs are not imported. "
            "Review the code and requirements before running it. Custom bots should read DISCORD_TOKEN from the environment.",
            "muted", True))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.confirm_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.confirm_button.setText("Import Bot")
        self.confirm_button.setEnabled(False)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _source_changed(self):
        self.source_path.clear()
        self.preview = None
        self.entrypoint.clear()
        self.entrypoint.setEnabled(False)
        self.confirm_button.setEnabled(False)
        self.summary.setText("Choose a source to inspect.")

    def _browse_source(self):
        if self.source_kind.currentIndex() == 0:
            chosen = QFileDialog.getExistingDirectory(self, "Choose Python bot folder", str(Path.home()))
        else:
            chosen, _ = QFileDialog.getOpenFileName(self, "Choose Python bot ZIP", str(Path.home()), "ZIP archives (*.zip)")
        if not chosen:
            return
        self.source_path.setText(chosen)
        self.preview = None
        self.entrypoint.clear()
        self.confirm_button.setEnabled(False)
        try:
            preview = inspect_bot(Path(chosen))
        except (ProjectError, OSError, ValueError) as exc:
            self.summary.setText(f"Cannot import this source: {exc}")
            QMessageBox.warning(self, "Bot source unavailable", str(exc))
            return
        self.preview = preview
        self.entrypoint.addItems(list(preview.entrypoints))
        self.entrypoint.setEnabled(True)
        proposed = preview.wrapper or Path(chosen).stem
        if not self.name.text().strip():
            self.name.setText(proposed[:64])
        self.summary.setText(
            f"Found {len(preview.files)} files ({preview.total_bytes / 1024 / 1024:.1f} MiB), "
            f"{len(preview.entrypoints)} possible startup scripts; "
            f"{len(preview.skipped)} ignored files or folders. Import does not execute Python code."
        )
        self.confirm_button.setEnabled(True)

    def _browse_destination(self):
        chosen = QFileDialog.getExistingDirectory(self, "Where should the imported project be saved?", self.destination.text())
        if chosen:
            self.destination.setText(chosen)

    def _validate(self):
        if not self.preview or not self.entrypoint.currentText():
            QMessageBox.warning(self, "Choose a bot", "Select and inspect a source folder or ZIP first.")
            return
        try:
            from .projects import validate_name
            validate_name(self.name.text())
        except ProjectError as exc:
            QMessageBox.warning(self, "Invalid name", str(exc))
            return
        self.accept()


class ProjectSettingsDialog(QDialog):
    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Settings — {project.name}")
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(12)
        layout.addWidget(text_label("Project settings", "subheading"))
        layout.addWidget(text_label("Stored in discrat.json inside this project folder.", "muted"))
        form = QFormLayout()
        self.description = QPlainTextEdit()
        self.description.setPlaceholderText("Describe your bot's purpose…")
        self.description.setPlainText(project.description)
        self.description.setFixedHeight(85)
        form.addRow("Description", self.description)
        self.entrypoint = QComboBox()
        candidates = []
        for parent, dirs, files in os.walk(project.path, followlinks=False):
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS and not (Path(parent) / d).is_symlink()]
            for name in files:
                path = Path(parent) / name
                if path.suffix == ".py" and not path.is_symlink():
                    candidates.append(path.relative_to(project.path).as_posix())
                if len(candidates) >= 200:
                    break
            if len(candidates) >= 200:
                break
        self.entrypoint.addItems(sorted(candidates))
        if project.entrypoint not in candidates:
            self.entrypoint.addItem(project.entrypoint)
        self.entrypoint.setCurrentText(project.entrypoint)
        form.addRow("Startup file", self.entrypoint)
        layout.addLayout(form)
        layout.addWidget(text_label("The startup file will be executed by the local bot runtime.", "muted", True))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate_and_accept(self):
        if len(self.description.toPlainText()) > 2000:
            QMessageBox.warning(self, "Description too long", "Use 2,000 characters or fewer.")
            return
        self.accept()


class ProjectHub(QWidget):
    """Projects screen with real CRUD operations and recoverable deletion."""
    changed = Signal()
    opened = Signal(object)
    python_requested = Signal(object)
    visual_requested = Signal(object)
    runtime_requested = Signal(object)
    health_requested = Signal(object)

    def __init__(self, manager: ProjectManager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.runtime_guard = None
        self.editor_guard = None
        root = QVBoxLayout(self)
        root.setContentsMargins(33, 29, 33, 26)
        root.setSpacing(13)
        root.addWidget(text_label("Projects", "heading"))
        root.addWidget(text_label("Create, organize, and back up your local Discord bot projects.", "muted"))
        toolbar = QHBoxLayout()
        toolbar.setSpacing(9)
        toolbar.addWidget(action("+ New Project", self.create_dialog, True))
        toolbar.addWidget(action("Import Bot…", self.import_bot_dialog))
        toolbar.addWidget(action("Open Folder…", self.open_folder_dialog))
        toolbar.addWidget(action("Restore Deleted…", self.restore_trashed_dialog))
        toolbar.addStretch(1)
        toolbar.addWidget(action("Refresh", self.refresh))
        root.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter = splitter
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search projects…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_list)
        left = QFrame()
        left.setObjectName("card")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(12, 13, 12, 12)
        left_layout.setSpacing(10)
        left_layout.addWidget(text_label("YOUR PROJECTS", "eyebrow"))
        left_layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.setObjectName("projectsList")
        self.list.currentItemChanged.connect(self._show_selected)
        self.list.itemDoubleClicked.connect(lambda _item: self.open_selected())
        left_layout.addWidget(self.list)
        splitter.addWidget(left)

        right = QFrame()
        right.setObjectName("card")
        panel = QVBoxLayout(right)
        panel.setContentsMargins(19, 18, 19, 18)
        panel.setSpacing(9)
        self.project_title = text_label("Select a project", "subheading")
        panel.addWidget(self.project_title)
        self.project_description = text_label("Choose a project on the left to see its files and available actions.", "muted", True)
        panel.addWidget(self.project_description)
        self.project_path = text_label("", "muted", True)
        self.project_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        panel.addWidget(self.project_path)
        self.project_meta = text_label("", "muted", True)
        panel.addWidget(self.project_meta)
        panel.addSpacing(4)
        self.tree = QTreeWidget()
        self.tree.setObjectName("projectFiles")
        self.tree.setHeaderLabels(["Project files"])
        self.tree.setRootIsDecorated(True)
        self.tree.setAlternatingRowColors(False)
        panel.addWidget(self.tree, 1)
        # Keep the primary project workflow visible. Secondary operations live in
        # a menu, instead of overwhelming the details pane with nine buttons.
        main_actions = QHBoxLayout()
        main_actions.setSpacing(8)
        self.open_button = action("Open Project", self.open_selected, True)
        self.folder_button = action("Show Folder", self.show_folder)
        self.manage_button = QPushButton("Manage ▾")
        self.manage_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.manage_button.setToolTip("Rename, duplicate, back up, restore, or remove this project")
        self.manage_menu = QMenu(self.manage_button)
        self.manage_actions = {}
        for caption, handler in (
            ("Rename Project", self.rename_selected),
            ("Duplicate Project", self.duplicate_selected),
            ("Project Settings", self.settings_selected),
            ("Create Backup", self.backup_selected),
            ("Restore Backup", self.restore_backup_dialog),
            ("Remove from List", self.remove_selected),
            ("Move to Trash", self.trash_selected),
        ):
            if caption in ("Create Backup", "Remove from List"):
                self.manage_menu.addSeparator()
            menu_action = self.manage_menu.addAction(caption)
            menu_action.triggered.connect(handler)
            self.manage_actions[caption] = menu_action
        self.manage_button.setMenu(self.manage_menu)
        self.detail_buttons = [self.open_button, self.folder_button, self.manage_button]
        main_actions.addWidget(self.open_button)
        main_actions.addWidget(self.folder_button)
        main_actions.addWidget(self.manage_button)
        main_actions.addStretch()
        panel.addLayout(main_actions)
        quick = QGridLayout()
        quick.setHorizontalSpacing(8)
        quick.setVerticalSpacing(8)
        self.quick_buttons = [
            action("Edit Python", lambda: self._route_selected(self.python_requested)),
            action("Visual Blocks", lambda: self._route_selected(self.visual_requested)),
            action("Bot Manager", lambda: self._route_selected(self.runtime_requested)),
            action("Project Health", lambda: self._route_selected(self.health_requested)),
        ]
        for i, btn in enumerate(self.quick_buttons):
            quick.addWidget(btn, i // 2, i % 2)
        panel.addLayout(quick)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([345, 540])
        root.addWidget(splitter, 1)
        self.refresh()

    def _route_selected(self, signal):
        project = self._selected()
        if project and not project.missing:
            signal.emit(project)

    def _error(self, action_name: str, exc: Exception):
        QMessageBox.warning(self, f"Could not {action_name}", str(exc))

    def _selected_id(self) -> str | None:
        current = self.list.currentItem()
        return current.data(Qt.ItemDataRole.UserRole) if current else None

    def _selected(self) -> Project | None:
        project_id = self._selected_id()
        if not project_id:
            return None
        try:
            return self.manager.get(project_id)
        except (ProjectError, OSError) as exc:
            self._error("read project", exc)
            return None

    def refresh(self):
        current_id = self._selected_id()
        self.list.blockSignals(True)
        self.list.clear()
        for project in self.manager.list_projects():
            state = "  ·  Missing / needs relinking" if project.missing else ""
            item = QListWidgetItem(f"{project.name}\n{project.template}{state}")
            item.setData(Qt.ItemDataRole.UserRole, project.id)
            item.setToolTip(str(project.path))
            self.list.addItem(item)
        self.list.blockSignals(False)
        self._filter_list()
        self.select_project(current_id)
        self.changed.emit()

    def select_project(self, project_id: str | None):
        if project_id:
            for index in range(self.list.count()):
                item = self.list.item(index)
                if item.data(Qt.ItemDataRole.UserRole) == project_id:
                    self.list.setCurrentItem(item)
                    return
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.list.setCurrentRow(-1)
            self._show_selected()

    def _filter_list(self):
        phrase = self.search.text().casefold().strip()
        for index in range(self.list.count()):
            item = self.list.item(index)
            item.setHidden(phrase not in (item.text() + " " + item.toolTip()).casefold())

    def _show_selected(self, *_args):
        project = self._selected()
        if project is None:
            self.project_title.setText("No project selected")
            self.project_description.setText("Create a new project or open an existing Discrat project folder.")
            self.project_path.clear()
            self.project_meta.clear()
            self.tree.clear()
            for button in self.detail_buttons + self.quick_buttons:
                button.setEnabled(False)
            for menu_action in self.manage_actions.values():
                menu_action.setEnabled(False)
            return
        self.project_title.setText(project.name)
        self.project_description.setText(project.description or "No description yet. Use Project Settings to add one.")
        self.project_path.setText(str(project.path))
        self.project_meta.setText(f"{project.template}  ·  Last opened {pretty_date(project.last_opened)}" + ("  ·  MISSING OR INVALID" if project.missing else ""))
        for button in (self.open_button, self.folder_button, *self.quick_buttons):
            button.setEnabled(not project.missing)
        for name, menu_action in self.manage_actions.items():
            menu_action.setEnabled(not project.missing or name == "Remove from List")
        self.manage_button.setEnabled(True)
        self._populate_tree(project)

    def _populate_tree(self, project: Project):
        self.tree.clear()
        if project.missing:
            return
        limit = [0]

        def add_files(folder: Path, parent=None, depth=0):
            if depth > 5 or limit[0] >= 400:
                return
            try:
                entries = sorted(folder.iterdir(), key=lambda p: (p.is_file(), p.name.casefold()))
            except OSError:
                return
            for item in entries:
                if limit[0] >= 400:
                    break
                if item.name in EXCLUDE_DIRS or item.name == ".env" or item.name.startswith(".env.") or item.is_symlink():
                    continue
                child = QTreeWidgetItem([item.name])
                if parent is None:
                    self.tree.addTopLevelItem(child)
                else:
                    parent.addChild(child)
                limit[0] += 1
                if item.is_dir():
                    add_files(item, child, depth + 1)

        add_files(project.path)
        self.tree.expandToDepth(0)

    def create_dialog(self):
        dialog = NewProjectDialog(self.manager.default_project_dir, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            project = self.manager.create(dialog.name.text(), dialog.template.currentText(), Path(dialog.folder.text()))
        except (ProjectError, OSError) as exc:
            self._error("create project", exc)
            return
        self.refresh()
        self.select_project(project.id)
        self.opened.emit(project)

    def import_bot_dialog(self):
        dialog = ImportBotDialog(self.manager.default_project_dir, self)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.preview is None:
            return
        try:
            project = import_bot(
                self.manager, dialog.preview.source, dialog.name.text().strip(),
                dialog.entrypoint.currentText(), Path(dialog.destination.text()),
            )
        except (ProjectError, OSError, ValueError) as exc:
            self._error("import bot", exc)
            return
        self.refresh()
        self.select_project(project.id)
        self.opened.emit(project)
        QMessageBox.information(
            self, "Bot imported",
            f"Imported '{project.name}' into a new Discrat project.\n\n"
            "Before running:\n"
            "1. Open the Python Editor and review the startup file.\n"
            "2. Check requirements.txt and install dependencies in Bot Manager.\n"
            "3. Configure the bot token and its variable name in Bot Manager.\n"
            "4. If you are in Beginner mode, select Intermediate in Settings to use the Python Editor.\n\n"
            "Your original folder or ZIP was not changed.",
        )

    def open_folder_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "Open an existing Discrat project", str(self.manager.default_project_dir))
        if not folder:
            return
        try:
            project = self.manager.open(Path(folder))
        except (ProjectError, OSError) as exc:
            self._error("open project", exc)
            return
        self.refresh()
        self.select_project(project.id)
        self.opened.emit(project)

    def open_selected(self):
        project = self._selected()
        if not project:
            return
        try:
            project = self.manager.open(project.path)
        except (ProjectError, OSError) as exc:
            self._error("open project", exc)
            return
        self.refresh()
        self.select_project(project.id)
        self.opened.emit(project)

    def show_folder(self):
        project = self._selected()
        if project and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(project.path))):
            QMessageBox.information(self, "Project folder", f"Open this location in your file manager:\n{project.path}")

    def rename_selected(self):
        project = self._selected()
        if not project:
            return
        new_name, okay = QInputDialog.getText(self, "Rename Project", "Project display name (folder path stays the same):", text=project.name)
        if not okay:
            return
        try:
            self.manager.rename(project.id, new_name)
        except (ProjectError, OSError) as exc:
            self._error("rename project", exc)
            return
        self.refresh()
        self.select_project(project.id)

    def duplicate_selected(self):
        project = self._selected()
        if not project:
            return
        new_name, okay = QInputDialog.getText(self, "Duplicate Project", "Name for copied project:", text=project.name + " Copy")
        if not okay:
            return
        try:
            duplicate = self.manager.duplicate(project.id, new_name)
        except (ProjectError, OSError) as exc:
            self._error("duplicate project", exc)
            return
        self.refresh()
        self.select_project(duplicate.id)
        self.opened.emit(duplicate)

    def settings_selected(self):
        project = self._selected()
        if not project:
            return
        dialog = ProjectSettingsDialog(project, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.manager.update_settings(project.id, dialog.description.toPlainText(), dialog.entrypoint.currentText())
        except (ProjectError, OSError) as exc:
            self._error("save project settings", exc)
            return
        self.refresh()
        self.select_project(project.id)

    def backup_selected(self):
        project = self._selected()
        if not project:
            return
        try:
            path = self.manager.create_backup(project.id)
        except (ProjectError, OSError) as exc:
            self._error("back up project", exc)
            return
        QMessageBox.information(self, "Backup created", f"Your project backup is saved locally:\n{path}\n\nSensitive .env files are excluded.")

    def _block_active(self, project: Project) -> bool:
        if self.editor_guard is not None and self.editor_guard(project.id):
            QMessageBox.warning(self, "Unsaved editor changes", "Save or close the unsaved editor tabs for this project before restoring, deleting, or removing it.")
            return True
        if self.runtime_guard is not None and self.runtime_guard(project.id):
            QMessageBox.warning(self, "Bot is running", "Stop this bot or its environment operation in Bot Manager before changing or removing its project files.")
            return True
        return False

    def restore_backup_dialog(self):
        project = self._selected()
        if not project or self._block_active(project):
            return
        backups = self.manager.list_backups(project.id)
        if not backups:
            QMessageBox.information(self, "No backups", "Create a backup first to enable restore.")
            return
        names = [p.name for p in backups]
        chosen, okay = QInputDialog.getItem(self, "Restore Project Backup", "Choose a saved backup:", names, 0, False)
        if not okay:
            return
        if QMessageBox.question(self, "Restore backup?", "Restore this backup? Discrat will save a backup of the current project first.") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.manager.restore_backup(project.id, backups[names.index(chosen)])
        except (ProjectError, OSError, ValueError, zipfile.BadZipFile) as exc:
            self._error("restore project backup", exc)
            return
        self.refresh()
        self.select_project(project.id)
        QMessageBox.information(self, "Project restored", "The selected backup was restored successfully.")

    def remove_selected(self):
        project = self._selected()
        if not project or self._block_active(project):
            return
        if QMessageBox.question(self, "Remove from Discrat?", f"Remove '{project.name}' from the project list?\n\nIts files will remain untouched at:\n{project.path}") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.manager.remove_from_list(project.id)
        except (ProjectError, OSError) as exc:
            self._error("remove project from list", exc)
            return
        self.refresh()

    def trash_selected(self):
        project = self._selected()
        if not project or self._block_active(project):
            return
        if QMessageBox.warning(self, "Move project to trash?", f"Move '{project.name}' and its project files into Discrat's recoverable trash?\n\n{project.path}\n\nYou can restore it from the Projects page.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.manager.move_to_trash(project.id)
        except (ProjectError, OSError) as exc:
            self._error("move project to trash", exc)
            return
        self.refresh()

    def restore_trashed_dialog(self):
        trash = self.manager.list_trash()
        if not trash:
            QMessageBox.information(self, "Trash is empty", "There are no deleted projects to restore.")
            return
        entries = [f"{p.name} — {p.original_path}  ({p.id[:8]})" for p in trash]
        chosen, okay = QInputDialog.getItem(self, "Restore Deleted Project", "Project to restore:", entries, 0, False)
        if not okay:
            return
        try:
            project = self.manager.restore_from_trash(trash[entries.index(chosen)].id)
        except (ProjectError, OSError) as exc:
            self._error("restore deleted project", exc)
            return
        self.refresh()
        self.select_project(project.id)
        self.opened.emit(project)


class ProjectDashboard(QWidget):
    """Home dashboard shows real recent project data, rather than hard-coded counts."""
    new_requested = Signal()
    open_requested = Signal()
    manage_requested = Signal()
    import_requested = Signal()
    project_open_requested = Signal(str)

    def __init__(self, manager: ProjectManager, parent=None):
        super().__init__(parent)
        self.manager = manager
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 34, 36, 30)
        layout.setSpacing(13)
        layout.addWidget(text_label("Welcome to Discrat", "heading"))
        layout.addWidget(text_label("Your local workspace for creating, editing, and managing Discord bots.", "muted"))
        stats = QHBoxLayout()
        stats.setSpacing(14)
        projects_card = QFrame()
        projects_card.setObjectName("card")
        v = QVBoxLayout(projects_card)
        v.setContentsMargins(20, 17, 20, 17)
        self.count = text_label("0 Projects", "subheading")
        v.addWidget(self.count)
        v.addWidget(text_label("Local bot projects saved in Discrat", "muted"))
        stats.addWidget(projects_card, 1)
        running_card = QFrame()
        running_card.setObjectName("card")
        v = QVBoxLayout(running_card)
        v.setContentsMargins(20, 17, 20, 17)
        v.addWidget(text_label("Bot runtime · v0.3.0", "subheading"))
        v.addWidget(text_label("Start, stop and monitor bots in the next milestone.", "muted"))
        stats.addWidget(running_card, 1)
        layout.addLayout(stats)
        guide = QFrame()
        guide.setObjectName("card")
        guide_layout = QVBoxLayout(guide)
        guide_layout.setContentsMargins(19, 15, 19, 15)
        guide_layout.setSpacing(7)
        self.guide_title = text_label("Start with a bot", "subheading")
        self.guide_text = text_label("", "muted", True)
        guide_layout.addWidget(self.guide_title)
        guide_layout.addWidget(self.guide_text)
        layout.addWidget(guide)
        self.set_experience("Beginner")
        shortcuts = QHBoxLayout()
        shortcuts.setSpacing(9)
        shortcuts.addWidget(action("+ Create Project", lambda: self.new_requested.emit(), True))
        shortcuts.addWidget(action("Open Existing Folder…", lambda: self.open_requested.emit()))
        shortcuts.addWidget(action("Import Bot…", lambda: self.import_requested.emit()))
        shortcuts.addWidget(action("Manage Projects", lambda: self.manage_requested.emit()))
        shortcuts.addStretch()
        layout.addLayout(shortcuts)
        layout.addSpacing(10)
        layout.addWidget(text_label("Recent projects", "subheading"))
        self.recent = QListWidget()
        self.recent.setObjectName("recentProjects")
        self.recent.itemDoubleClicked.connect(self._open_recent)
        layout.addWidget(self.recent, 1)
        layout.addWidget(text_label("Tip: Double-click a recent project to open it. Projects stay on your computer.", "muted"))
        self.refresh()

    def set_experience(self, level: str):
        guides = {
            "Beginner": (
                "Your first Discord bot — 4 easy steps",
                "1. Create a Discord Bot Starter project.  2. Configure your token and install dependencies in Bot Manager.  "
                "3. Build a command in Visual Editor.  4. Run your bot. Import Bot lets you test existing Python bots too."
            ),
            "Intermediate": (
                "Build on your existing projects",
                "Open the Python Editor for custom scripts, or use Visual Editor for commands and events. "
                "Use Import Bot to bring in a local Python bot folder or ZIP."
            ),
            "Advanced": (
                "Full development workspace",
                "All currently supported blocks and source editing controls are visible. "
                "Manage dependencies, imports, code, process logs and runtime settings from Discrat."
            ),
        }
        title, description = guides.get(level, guides["Beginner"])
        self.guide_title.setText(title)
        self.guide_text.setText(description)

    def refresh(self):
        projects = self.manager.list_projects()
        healthy = [p for p in projects if not p.missing]
        self.count.setText(f"{len(healthy)} Project{'s' if len(healthy) != 1 else ''}")
        self.recent.clear()
        for project in projects[:12]:
            suffix = " · Missing" if project.missing else ""
            item = QListWidgetItem(f"{project.name}{suffix}   ·   {project.template}\n{project.path}")
            item.setData(Qt.ItemDataRole.UserRole, project.id)
            self.recent.addItem(item)
        if not projects:
            self.recent.addItem("No projects yet. Create your first project to get started.")
            self.recent.item(0).setFlags(Qt.ItemFlag.NoItemFlags)

    def _open_recent(self, item: QListWidgetItem):
        project_id = item.data(Qt.ItemDataRole.UserRole)
        if project_id:
            self.project_open_requested.emit(project_id)
