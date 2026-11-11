"""Local Blockly editor embedded in the native Discrat Qt desktop shell."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
    QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from .project_ui import action, text_label
from .block_library import empty_library, load_library
from .projects import Project, ProjectError, ProjectManager
from .visual_core import (
    VisualError, compile_workspace, generate_project_file, load_workspace,
    normalize_workspace, save_workspace, GENERATED_FILE,
)

ASSET_ROOT = Path(__file__).resolve().parent / "assets"
EDITOR_URL = QUrl.fromLocalFile(str(ASSET_ROOT / "visual_editor.html"))


def _canonical(workspace: dict) -> str:
    return json.dumps(workspace, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class _LockedPage(QWebEnginePage):
    """Visual editor can navigate only to its bundled local HTML document."""

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        if is_main_frame and url != EDITOR_URL:
            return False
        return super().acceptNavigationRequest(url, navigation_type, is_main_frame)

    def createWindow(self, window_type):
        return None


class _Bridge(QObject):
    editor_ready = Signal()
    blocks_changed = Signal(str)
    editor_failed = Signal(str)

    @Slot(str)
    def ready(self, _message: str):
        self.editor_ready.emit()

    @Slot(str)
    def changed(self, serialized: str):
        self.blocks_changed.emit(serialized)

    @Slot(str)
    def failed(self, message: str):
        self.editor_failed.emit(message)


class VisualEditorPage(QWidget):
    """A project can be visually edited without replacing handwritten Python."""

    run_requested = Signal(object)
    stop_requested = Signal(object)
    console_requested = Signal(object)
    python_requested = Signal(object)
    project_selected = Signal(object)
    health_requested = Signal(object)

    def __init__(self, manager: ProjectManager, theme: str = "Dark", parent=None, experience: str = "Beginner"):
        super().__init__(parent)
        self.manager = manager
        self.project: Project | None = None
        self.theme = theme
        self.experience = experience
        self.python_guard = None
        self._state: dict = {"blocks": {"languageVersion": 0, "blocks": []}}
        self._saved_state = _canonical(self._state)
        self._file_hash: str | None = None
        self._library: dict = empty_library()
        self._ready = False
        self._dirty = False
        self._latest_code: str | None = None
        self._create_ui()
        self.refresh_projects()

    def _create_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 21, 24, 18)
        root.setSpacing(10)

        heading = QHBoxLayout()
        heading.addWidget(text_label("Visual Editor", "heading"))
        heading.addStretch()
        self.project_picker = QComboBox()
        self.project_picker.setMinimumWidth(200)
        self.project_picker.currentIndexChanged.connect(self._project_changed)
        heading.addWidget(self.project_picker)
        root.addLayout(heading)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.save_button = action("Save Blocks", self.request_save)
        self.generate_button = action("Generate Python", self.generate_python)
        self.open_button = action("Open Generated Python", self.open_python)
        self.run_button = action("▶ Run Visual Bot", self.request_run, True)
        self.stop_button = action("■ Stop", self.request_stop)
        self.console_button = action("Console", self.request_console)
        self.health_button = action("Project Health", self.request_health)
        for button in (self.save_button, self.generate_button, self.open_button, self.health_button):
            toolbar.addWidget(button)
        toolbar.addStretch(1)
        for button in (self.run_button, self.stop_button, self.console_button):
            toolbar.addWidget(button)
        root.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter = splitter
        self.browser = QWebEngineView(self)
        self.browser.setObjectName("visualBlockly")
        self.browser.setMinimumWidth(340)
        settings = self.browser.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        self.browser.setPage(_LockedPage(self.browser))
        self.bridge = _Bridge(self)
        self.channel = QWebChannel(self.browser.page())
        self.channel.registerObject("discratBridge", self.bridge)
        self.browser.page().setWebChannel(self.channel)
        self.bridge.editor_ready.connect(self._on_ready)
        self.bridge.blocks_changed.connect(self._on_changed)
        self.bridge.editor_failed.connect(self._on_failed)
        self.browser.loadFinished.connect(self._on_load)
        splitter.addWidget(self.browser)

        panel = QFrame()
        panel.setObjectName("card")
        side = QVBoxLayout(panel)
        side.setContentsMargins(13, 14, 13, 13)
        side.setSpacing(10)
        side.addWidget(text_label("GENERATED PYTHON — PREVIEW", "eyebrow"))
        self.preview = QPlainTextEdit()
        self.preview.setObjectName("visualPythonPreview")
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.preview.setPlaceholderText("Place blocks on the canvas to preview Python code.")
        side.addWidget(self.preview, 1)
        side.addWidget(text_label(
            "Visual blocks generate visual_bot.py. Your handwritten main.py is never overwritten. "
            "Editing visual_bot.py manually can prevent future regeneration.", "muted", True))
        self.preview_panel = panel
        splitter.addWidget(panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([720, 450])
        root.addWidget(splitter, 1)

        self.status = text_label("Loading local Blockly…", "muted", True)
        root.addWidget(self.status)
        self._update_buttons()
        self._apply_experience_ui()
        self.browser.load(EDITOR_URL)

    def set_experience(self, level: str):
        if level not in ("Beginner", "Intermediate", "Advanced"):
            return
        self.experience = level
        self._apply_experience_ui()
        self._js("setExperience", level)

    def _apply_experience_ui(self):
        beginner = self.experience == "Beginner"
        self.preview_panel.setVisible(not beginner)
        self.generate_button.setVisible(not beginner)
        self.open_button.setVisible(not beginner)
        self.health_button.setToolTip("Check saved files and saved Blockly blocks across this project")
        # Saved project data, existing blocks and generated code are not changed.
        self.save_button.setToolTip("Save your visual bot blocks")
        self.run_button.setToolTip("Save, generate, and run your visual bot")

    def _js(self, function: str, argument):
        if self._ready:
            self.browser.page().runJavaScript(f"window.Discrat.{function}({json.dumps(argument, ensure_ascii=False)});")

    def _on_load(self, success: bool):
        if not success:
            self._on_failed("Could not load the bundled Blockly editor. Verify that the assets folder was included in the installation.")

    def _on_failed(self, message: str):
        self._ready = False
        self.status.setText(f"Blockly unavailable: {message}")
        self._update_buttons()

    def _on_ready(self):
        self._ready = True
        self._js("setTheme", self.theme)
        self._js("setExperience", self.experience)
        self._js("setLibrary", self._library["blocks"])
        self._js("loadState", self._state)
        self._update_buttons()
        self._update_preview()

    def _on_changed(self, serialized: str):
        if not self.project:
            return
        try:
            if len(serialized.encode("utf-8")) > 1024 * 1024:
                raise VisualError("Workspace is too large to display.")
            data = json.loads(serialized)
            normalize_workspace(data)
        except (ValueError, TypeError, VisualError) as exc:
            self._latest_code = None
            self.status.setText(f"Workspace error: {exc}")
            return False
        self._state = data
        self._dirty = _canonical(data) != self._saved_state
        self._update_preview()
        self._update_buttons()
        return True

    def _update_preview(self):
        if self.project is None:
            self._latest_code = None
            self.preview.clear()
            self.status.setText("Select a project to start building a Discord bot.")
            return
        try:
            self._latest_code = compile_workspace(self._state, self._library)
        except VisualError as exc:
            self._latest_code = None
            self.preview.setPlainText(f"# Visual editor needs attention:\n# {exc}")
            self.status.setText(f"{self.project.name}  ·  {exc}" + ("  ·  Unsaved changes" if self._dirty else ""))
        else:
            self.preview.setPlainText(self._latest_code)
            self.status.setText(f"{self.project.name}  ·  Python preview valid" + ("  ·  Unsaved changes" if self._dirty else "  ·  Blocks saved"))

    def _update_buttons(self):
        available = self.project is not None and not self.project.missing
        for button in (self.save_button, self.generate_button, self.open_button, self.run_button, self.health_button):
            button.setEnabled(available and self._ready)
        self.stop_button.setEnabled(available)
        self.console_button.setEnabled(available)

    def refresh_projects(self):
        selected = self.project.id if self.project else None
        self.project_picker.blockSignals(True)
        self.project_picker.clear()
        self.project_picker.addItem("Select a project…", None)
        for project in self.manager.list_projects():
            if not project.missing:
                self.project_picker.addItem(project.name, project.id)
        for index in range(self.project_picker.count()):
            if self.project_picker.itemData(index) == selected:
                self.project_picker.setCurrentIndex(index)
                break
        self.project_picker.blockSignals(False)

    def _project_changed(self, index: int):
        project_id = self.project_picker.itemData(index) if index >= 0 else None
        old_id = self.project.id if self.project else None
        if project_id == old_id:
            return
        if not self.confirm_close():
            self.refresh_projects()
            return
        if project_id is None:
            self.project = None
            self._state = {"blocks": {"languageVersion": 0, "blocks": []}}
            self._dirty = False
            self._saved_state = _canonical(self._state)
            self._file_hash = None
            self._library = empty_library()
            self._js("setLibrary", [])
            self._js("loadState", self._state)
            self._update_preview()
            self._update_buttons()
            return
        try:
            project = self.manager.get(project_id)
        except ProjectError as exc:
            QMessageBox.warning(self, "Project unavailable", str(exc))
            self.refresh_projects()
            return
        self.set_project(project)

    def set_project(self, project: Project) -> bool:
        if self.project is not None and self.project.id == project.id and self.project.path == project.path:
            self.project = project
            self.refresh_projects()
            self.reload_library(project)
            return True
        if not self.confirm_close():
            return False
        try:
            state, digest = load_workspace(project)
            library, _library_digest = load_library(project)
            normalize_workspace(state)
        except (OSError, VisualError) as exc:
            QMessageBox.warning(self, "Visual workspace unavailable", str(exc))
            return False
        self.project = project
        self._state = state
        self._library = library
        self._file_hash = digest
        self._saved_state = _canonical(state)
        self._dirty = False
        self._js("setLibrary", library["blocks"])
        self._js("loadState", state)
        self.refresh_projects()
        self._update_preview()
        self._update_buttons()
        self.project_selected.emit(project)
        return True

    def reload_library(self, project: Project):
        """Update custom recipes after library changes without clearing current blocks."""
        if self.project is None or self.project.id != project.id:
            return
        try:
            document, _digest = load_library(project)
        except (VisualError, OSError) as exc:
            self._warn("Custom block library error", exc)
            return
        self._library = document
        self._js("setLibrary", document["blocks"])
        self._update_preview()

    def _warn(self, title: str, exc):
        QMessageBox.warning(self, title, str(exc))
        self.status.setText(f"{title}: {exc}")

    def _sync_browser_state(self, callback):
        """Read the exact current Blockly state before a write/run action.

        The QWebChannel change listener may be slightly behind fast text edits.
        WebEngine's JavaScript callback resolves that race without blocking Qt.
        """
        if not self._ready:
            return
        current_id = self.project.id if self.project else None
        def received(serialized):
            if not self.project or self.project.id != current_id:
                return
            if not isinstance(serialized, str):
                self._warn("Blockly unavailable", "Could not read the current block state.")
                return
            if self._on_changed(serialized):
                callback()
        self.browser.page().runJavaScript(
            "JSON.stringify(Blockly.serialization.workspaces.save(Blockly.getMainWorkspace()))",
            received,
        )

    def request_save(self):
        self._sync_browser_state(self.save_blocks)

    def save_blocks(self) -> bool:
        if not self.project or not self._ready:
            return False
        try:
            digest = save_workspace(self.project, self._state, self._file_hash)
        except (VisualError, OSError, ValueError) as exc:
            self._warn("Blocks could not be saved", exc)
            return False
        self._file_hash = digest
        self._saved_state = _canonical(self._state)
        self._dirty = False
        self._update_preview()
        return True

    def _generate(self) -> bool:
        if not self.project:
            return False
        if self.python_guard and self.python_guard(self.project):
            self._warn("Unsaved Python changes", "Save or close unsaved Python editor tabs before generating. Your edits will not be overwritten.")
            return False
        if not self._ready:
            self._warn("Blockly not ready", "Wait until the offline Blockly canvas has loaded.")
            return False
        try:
            code = compile_workspace(self._state, self._library)
        except VisualError as exc:
            self._warn("Invalid blocks", exc)
            return False
        if not self.save_blocks():
            return False
        try:
            generate_project_file(self.project, code)
        except (VisualError, OSError) as exc:
            self._warn("Could not generate Python", exc)
            return False
        self.status.setText(f"Generated {GENERATED_FILE} successfully. Existing main.py was preserved.")
        return True

    def generate_python(self):
        self._sync_browser_state(self._generate)

    def request_run(self):
        self._sync_browser_state(self._run_with_current_state)

    def _run_with_current_state(self):
        if not self.project:
            return
        if not self._generate():
            return
        if self.project.template != "Discord Bot Starter":
            QMessageBox.information(self, "Discord dependency", "This project used the Blank Python template. The visual bot needs discord.py installed into its project environment. Add discord.py>=2.4,<3 to requirements.txt and install requirements in Bot Manager if necessary.")
        self.run_requested.emit(self.project)

    def request_health(self):
        if self.project:
            self.health_requested.emit(self.project)

    def request_stop(self):
        if self.project:
            self.stop_requested.emit(self.project)

    def request_console(self):
        if self.project:
            self.console_requested.emit(self.project)

    def open_python(self):
        if self.project:
            self.python_requested.emit(self.project)

    def set_theme(self, theme: str):
        self.theme = theme
        self._js("setTheme", theme)

    def confirm_close(self) -> bool:
        if not self._dirty:
            return True
        choice = QMessageBox.question(
            self, "Unsaved visual blocks", "Save your block workspace before leaving?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if choice == QMessageBox.StandardButton.Cancel:
            return False
        if choice == QMessageBox.StandardButton.Save:
            return self.save_blocks()
        return True

    def has_unsaved_for(self, project_id: str) -> bool:
        return bool(self.project and self.project.id == project_id and self._dirty)
