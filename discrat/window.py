"""Main desktop window. Qt Widgets shell, no Flask server or web browser."""
from __future__ import annotations

from pathlib import Path
from PySide6.QtCore import Qt, QStandardPaths
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox,
    QComboBox, QMainWindow, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)
from . import __version__
from .projects import ProjectManager, Project, ProjectError
from .project_ui import ProjectDashboard, ProjectHub
from .runtime import RuntimeManager, ACTIVE
from .python_runtime import discover_python, inspect_python, PythonRuntimeError
from .runtime_ui import BotManagerPage
from .editor_ui import EditorPage
from .visual_ui import VisualEditorPage
from .block_library_ui import BlockLibraryPage
from .visual_core import GENERATED_FILE, VisualError
from .health_ui import ProjectHealthDialog
from .credentials import TokenVault
from .settings import Preferences, LEVELS, THEMES
from .theme import stylesheet

PAGES = [
    ("Dashboard", "▦"),
    ("Projects", "▤"),
    ("Editor", "⌘"),
    ("Bot Manager", "▷"),
    ("Visual Editor", "◈"),
    ("Block Library", "▧"),
    ("Settings", "⚙"),
]


def label(text, style=None, wrap=False):
    item = QLabel(text)
    if style:
        item.setObjectName(style)
    item.setWordWrap(wrap)
    return item


def card(title, description, detail=None):
    frame = QFrame()
    frame.setObjectName("card")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(20, 19, 20, 19)
    outer.setSpacing(10)
    outer.addWidget(label(title, "subheading"))
    outer.addWidget(label(description, "muted", True))
    if detail:
        outer.addSpacing(12)
        outer.addWidget(label(detail, "muted", True))
    return frame


class MainWindow(QMainWindow):
    def __init__(self, preferences=None, project_manager=None):
        super().__init__()
        self.preferences = preferences if preferences is not None else Preferences()
        if project_manager is None:
            writable = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
            app_data = Path(writable) if writable else (Path.home() / ".local" / "share" / "Discrat")
            project_manager = ProjectManager(app_data, self.preferences.projects_root)
        self.projects = project_manager
        self.current_project: Project | None = None
        self.runtime = RuntimeManager(python_executable=self.preferences.bot_python)
        self.tokens = TokenVault()
        self.setWindowTitle(f"Discrat — v{__version__}")
        self.resize(1250, 790)
        self.setMinimumSize(870, 590)
        self.nav_buttons = []
        self._build_ui()
        self._restore_layout()
        self._bind_shortcuts()
        self.apply_theme()
        self._apply_experience()
        self.open_page(0)

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer.addLayout(body, 1)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(198)
        self.sidebar = sidebar
        nav = QVBoxLayout(sidebar)
        nav.setContentsMargins(12, 23, 12, 16)
        nav.setSpacing(6)
        self.brand_label = label("◆  DISCRAT", "brand")
        self.version_label = label(f"DESKTOP  •  v{__version__}", "muted")
        nav.addWidget(self.brand_label)
        nav.addWidget(self.version_label)
        nav.addSpacing(26)
        for index, (name, symbol) in enumerate(PAGES):
            if index == 6:
                nav.addStretch(1)
            button = QPushButton(f"{symbol}    {name}")
            button.setObjectName("nav")
            button.setAccessibleName(name)
            button.setToolTip(f"{name} (Alt+{index + 1})")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, i=index: self.open_page(i))
            nav.addWidget(button)
            self.nav_buttons.append(button)
        body.addWidget(sidebar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        top = QFrame()
        top.setObjectName("topbar")
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(17, 8, 27, 8)
        self.sidebar_toggle = QPushButton("☰")
        self.sidebar_toggle.setObjectName("sidebarToggle")
        self.sidebar_toggle.setFixedSize(32, 32)
        self.sidebar_toggle.setToolTip("Expand or collapse navigation (Ctrl+B)")
        self.sidebar_toggle.setAccessibleName("Toggle sidebar")
        self.sidebar_toggle.clicked.connect(self._toggle_sidebar)
        top_layout.addWidget(self.sidebar_toggle)
        self.breadcrumb = label("Dashboard")
        top_layout.addWidget(self.breadcrumb)
        top_layout.addStretch()
        top_layout.addWidget(label("LOCAL DESKTOP", "muted"))
        content_layout.addWidget(top)

        self.stack = QStackedWidget()
        self.dashboard = ProjectDashboard(self.projects)
        self.project_hub = ProjectHub(self.projects)
        self.stack.addWidget(self.dashboard)
        self.stack.addWidget(self.project_hub)
        self.editor = EditorPage(self.projects, self.preferences.theme)
        self.stack.addWidget(self.editor)
        self.bot_manager = BotManagerPage(self.projects, self.runtime, self.tokens)
        self.stack.addWidget(self.bot_manager)
        self.visual_editor = VisualEditorPage(self.projects, self.preferences.theme, experience=self.preferences.experience)
        self.stack.addWidget(self.visual_editor)
        self.block_library = BlockLibraryPage(self.projects)
        self.stack.addWidget(self.block_library)
        self.stack.addWidget(self._settings())
        content_layout.addWidget(self.stack, 1)
        body.addWidget(content, 1)

        status = QFrame()
        status.setObjectName("statusbar")
        status_layout = QHBoxLayout(status)
        status_layout.setContentsMargins(15, 7, 15, 7)
        self.status_label = label("●  Ready  •  No bot running", "muted")
        status_layout.addWidget(self.status_label)
        status_layout.addStretch()
        self.level_status = label(self.preferences.experience + " mode", "muted")
        status_layout.addWidget(self.level_status)
        outer.addWidget(status)

        self.project_hub.changed.connect(self.dashboard.refresh)
        self.dashboard.import_requested.connect(lambda: (self.open_page(1), self.project_hub.import_bot_dialog()))
        self.project_hub.changed.connect(self._sync_current_project)
        self.project_hub.opened.connect(self._on_project_opened)
        self.dashboard.new_requested.connect(self._create_project)
        self.dashboard.open_requested.connect(self._open_project_folder)
        self.dashboard.manage_requested.connect(lambda: self.open_page(1))
        self.dashboard.project_open_requested.connect(self._open_project_by_id)
        self.project_hub.changed.connect(self.bot_manager.refresh_projects)
        self.project_hub.changed.connect(self.editor.refresh_projects)
        self.project_hub.changed.connect(self.visual_editor.refresh_projects)
        self.bot_manager.counts_changed.connect(self._update_runtime_status)
        self.project_hub.runtime_guard = self.runtime.is_active
        self.project_hub.editor_guard = lambda project_id: (self.editor.has_unsaved_for(project_id) or self.visual_editor.has_unsaved_for(project_id))
        self.visual_editor.python_guard = self.editor.has_unsaved_for
        self.block_library.unsaved_guard = self.visual_editor.has_unsaved_for
        self.block_library.changed.connect(self.visual_editor.reload_library)
        self.block_library.project_selected.connect(self._editor_project_selected)
        self.project_hub.changed.connect(self.block_library.refresh_projects)
        self.bot_manager.pre_launch = self._prepare_launch
        self.bot_manager.python_requested.connect(self._open_python_project)
        self.bot_manager.visual_requested.connect(self._open_visual_project)
        self.bot_manager.health_requested.connect(self._show_project_health)
        self.editor.health_requested.connect(self._show_project_health)
        self.visual_editor.health_requested.connect(self._show_project_health)
        self.project_hub.python_requested.connect(self._open_python_project)
        self.project_hub.visual_requested.connect(self._open_visual_project)
        self.project_hub.runtime_requested.connect(self._open_runtime_project)
        self.project_hub.health_requested.connect(self._show_project_health)
        self.editor.run_requested.connect(self._editor_run)
        self.editor.stop_requested.connect(self._editor_stop)
        self.editor.console_requested.connect(self._editor_console)
        self.editor.project_selected.connect(self._editor_project_selected)
        self.visual_editor.project_selected.connect(self._editor_project_selected)
        self.visual_editor.run_requested.connect(self._visual_run)
        self.visual_editor.stop_requested.connect(self._editor_stop)
        self.visual_editor.console_requested.connect(self._editor_console)
        self.visual_editor.python_requested.connect(self._visual_open_python)

    def _bind_shortcuts(self):
        self.new_shortcut = QShortcut(QKeySequence.StandardKey.New, self)
        self.new_shortcut.activated.connect(self._new_shortcut_action)
        self.save_shortcut = QShortcut(QKeySequence.StandardKey.Save, self)
        self.save_shortcut.activated.connect(lambda:
            self.editor.save_current() if self.stack.currentIndex() == 2 else
            self.visual_editor.request_save() if self.stack.currentIndex() == 4 else None)
        self.find_shortcut = QShortcut(QKeySequence.StandardKey.Find, self)
        self.find_shortcut.activated.connect(lambda: self.editor.toggle_find() if self.stack.currentIndex() == 2 else None)
        self.run_shortcut = QShortcut(QKeySequence(Qt.Key.Key_F5), self)
        self.run_shortcut.activated.connect(lambda:
            self.editor.request_run() if self.stack.currentIndex() == 2 else
            self.visual_editor.request_run() if self.stack.currentIndex() == 4 else None)
        self.open_shortcut = QShortcut(QKeySequence.StandardKey.Open, self)
        self.open_shortcut.activated.connect(self._open_project_folder)
        self.sidebar_shortcut = QShortcut(QKeySequence("Ctrl+B"), self)
        self.sidebar_shortcut.activated.connect(self._toggle_sidebar)
        self.page_shortcuts = []
        for index in range(len(PAGES)):
            shortcut = QShortcut(QKeySequence(f"Alt+{index + 1}"), self)
            shortcut.activated.connect(lambda i=index: self._navigate_shortcut(i))
            self.page_shortcuts.append(shortcut)

    def _navigate_shortcut(self, index: int) -> None:
        # Experience levels are presentation preferences, not a security feature.
        if not self.nav_buttons[index].isHidden():
            self.open_page(index)

    def _set_sidebar_collapsed(self, collapsed: bool, *, persist: bool = True) -> None:
        self.sidebar.setFixedWidth(64 if collapsed else 198)
        self.brand_label.setText("◆" if collapsed else "◆  DISCRAT")
        self.brand_label.setAlignment(Qt.AlignmentFlag.AlignHCenter if collapsed else Qt.AlignmentFlag.AlignLeft)
        self.version_label.setVisible(not collapsed)
        for index, (name, symbol) in enumerate(PAGES):
            self.nav_buttons[index].setText(symbol if collapsed else f"{symbol}    {name}")
            self.nav_buttons[index].setToolTip(f"{name} (Alt+{index + 1})")
        if persist:
            self.preferences.sidebar_collapsed = collapsed

    def _toggle_sidebar(self) -> None:
        self._set_sidebar_collapsed(self.sidebar.width() > 100)

    def _layout_splitters(self):
        return (
            ("projects", self.project_hub.splitter, [345, 540]),
            ("editor", self.editor.splitter, [240, 800]),
            ("runtime", self.bot_manager.splitter, [300, 830]),
            ("visual", self.visual_editor.splitter, [720, 450]),
        )

    def _restore_layout(self) -> None:
        geometry = self.preferences.load_layout("window")
        if not geometry.isEmpty():
            self.restoreGeometry(geometry)
        for name, splitter, _sizes in self._layout_splitters():
            state = self.preferences.load_layout(name)
            if not state.isEmpty():
                splitter.restoreState(state)
        self._set_sidebar_collapsed(self.preferences.sidebar_collapsed, persist=False)

    def _save_layout(self) -> None:
        self.preferences.save_layout("window", self.saveGeometry())
        for name, splitter, _sizes in self._layout_splitters():
            self.preferences.save_layout(name, splitter.saveState())

    def _reset_layout_ui(self) -> None:
        self.preferences.reset_layout()
        self.resize(1250, 790)
        self._set_sidebar_collapsed(False, persist=False)
        for _name, splitter, sizes in self._layout_splitters():
            splitter.setSizes(sizes)
        self.status_label.setText("Workspace layout restored to defaults")

    def _new_shortcut_action(self):
        if self.stack.currentIndex() == 2:
            self.editor.create_new_file()
        else:
            self._create_project()

    def _page(self, title, subtitle):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(36, 34, 36, 30)
        layout.setSpacing(15)
        layout.addWidget(label(title, "heading"))
        layout.addWidget(label(subtitle, "muted", True))
        layout.addSpacing(12)
        return page, layout

    def _placeholder(self, title, subtitle):
        page, layout = self._page(title, subtitle)
        layout.addWidget(card("Coming in a future milestone", "This feature is scheduled for a later milestone and is not implemented yet."))
        layout.addStretch(1)
        return page

    def _settings(self):
        page, layout = self._page("Settings", "Preferences are stored locally and persist across launches.")
        panel = QFrame()
        panel.setObjectName("card")
        inner = QVBoxLayout(panel)
        inner.setContentsMargins(22, 22, 22, 22)
        inner.setSpacing(13)
        inner.addWidget(label("Appearance", "subheading"))
        inner.addWidget(label("Application theme", "muted"))
        self.theme_select = QComboBox()
        self.theme_select.addItems(THEMES)
        self.theme_select.setCurrentText(self.preferences.theme)
        self.theme_select.currentTextChanged.connect(self._change_theme)
        inner.addWidget(self.theme_select, alignment=Qt.AlignmentFlag.AlignLeft)
        inner.addSpacing(15)
        inner.addWidget(label("Experience level", "subheading"))
        inner.addWidget(label("Beginner shows essential visual blocks and controls. Intermediate enables Python editing and more blocks. Advanced shows the entire available toolbox. Changing levels never deletes project data.", "muted", True))
        self.level_select = QComboBox()
        self.level_select.addItems(LEVELS)
        self.level_select.setCurrentText(self.preferences.experience)
        self.level_select.currentTextChanged.connect(self._change_level)
        inner.addWidget(self.level_select, alignment=Qt.AlignmentFlag.AlignLeft)
        inner.addSpacing(15)
        inner.addWidget(label("Default project location", "subheading"))
        inner.addWidget(label("New projects will be placed here unless you choose another folder during creation.", "muted", True))
        location = QHBoxLayout()
        self.project_root_edit = QLineEdit(str(self.preferences.projects_root))
        self.project_root_edit.setReadOnly(True)
        location.addWidget(self.project_root_edit, 1)
        browse = QPushButton("Change…")
        browse.clicked.connect(self._choose_project_root)
        location.addWidget(browse)
        inner.addLayout(location)
        inner.addSpacing(15)
        inner.addWidget(label("Bot Python Runtime", "subheading"))
        inner.addWidget(label(
            "Discrat can use an installed Python 3.12–3.14 to create isolated bot environments. "
            "A packaged Discrat executable is not itself a Python interpreter.", "muted", True))
        interpreter_row = QHBoxLayout()
        self.python_runtime_edit = QLineEdit(self.preferences.bot_python)
        self.python_runtime_edit.setReadOnly(True)
        self.python_runtime_edit.setPlaceholderText("Auto-detect Python 3.12–3.14")
        interpreter_row.addWidget(self.python_runtime_edit, 1)
        use_python = QPushButton("Browse…")
        use_python.clicked.connect(self._choose_bot_python)
        interpreter_row.addWidget(use_python)
        automatic = QPushButton("Auto")
        automatic.clicked.connect(self._reset_bot_python)
        interpreter_row.addWidget(automatic)
        inner.addLayout(interpreter_row)
        self.python_status = label("", "muted", True)
        inner.addWidget(self.python_status)
        self._update_python_status()
        reset = QPushButton("Reset workspace layout")
        reset.setToolTip("Restore default window, panel, and sidebar sizes")
        reset.clicked.connect(self._reset_layout_ui)
        inner.addSpacing(14)
        inner.addWidget(label("Workspace layout", "subheading"))
        inner.addWidget(label("Navigation and panel sizes are restored when Discrat starts.", "muted", True))
        inner.addWidget(reset, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(panel)
        layout.addStretch(1)
        # Settings has several sections; it must scroll on smaller laptop windows.
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        return scroll

    def _update_python_status(self):
        runtime = self.runtime.python_executable
        self.python_status.setText(
            f"Bot runtime: {runtime}" if runtime else
            "No supported interpreter detected. Existing bot environments can run, "
            "but preparing a new one requires Python 3.12–3.14."
        )

    def _choose_bot_python(self):
        if any(state.status in ACTIVE for state in self.runtime.all_states().values()):
            QMessageBox.warning(self, "Bot runtime busy", "Stop running bots before changing the Python runtime.")
            return
        selected, _ = QFileDialog.getOpenFileName(self, "Select Python executable", str(Path.home()))
        if not selected:
            return
        try:
            version = inspect_python(selected)
        except PythonRuntimeError as exc:
            QMessageBox.warning(self, "Invalid Python runtime", str(exc))
            return
        self.preferences.bot_python = selected
        self.runtime.python_executable = str(Path(selected).resolve())
        self.python_runtime_edit.setText(selected)
        self._update_python_status()
        QMessageBox.information(self, "Python runtime selected", f"Using Python {'.'.join(map(str, version))} for new bot environments.")

    def _reset_bot_python(self):
        if any(state.status in ACTIVE for state in self.runtime.all_states().values()):
            QMessageBox.warning(self, "Bot runtime busy", "Stop running bots before changing the Python runtime.")
            return
        self.preferences.bot_python = ""
        self.runtime.python_executable = discover_python()
        self.python_runtime_edit.clear()
        self._update_python_status()

    def _change_theme(self, theme):
        self.preferences.theme = theme
        self.apply_theme()

    def _change_level(self, level):
        self.preferences.experience = level
        self._apply_experience()

    def _apply_experience(self):
        level = self.preferences.experience
        self.level_status.setText(level + " mode")
        self.visual_editor.set_experience(level)
        self.dashboard.set_experience(level)
        # Even in Beginner mode the full project format stays intact.
        self.nav_buttons[2].setVisible(level != "Beginner")
        self.nav_buttons[5].setVisible(level == "Advanced")
        if (level != "Advanced" and self.stack.currentIndex() == 5) or (level == "Beginner" and self.stack.currentIndex() == 2):
            self.open_page(0)

    def _choose_project_root(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose default project folder", str(self.preferences.projects_root))
        if folder:
            self.preferences.projects_root = Path(folder)
            self.projects.default_project_dir = Path(folder).resolve()
            self.project_root_edit.setText(str(self.preferences.projects_root))

    def _create_project(self):
        self.open_page(1)
        self.project_hub.create_dialog()

    def _open_project_folder(self):
        self.open_page(1)
        self.project_hub.open_folder_dialog()

    def _open_project_by_id(self, project_id: str):
        self.open_page(1)
        self.project_hub.select_project(project_id)
        self.project_hub.open_selected()

    def _sync_current_project(self):
        if self.current_project is None:
            return
        try:
            updated = self.projects.get(self.current_project.id)
        except ProjectError:
            self.current_project = None
            self.editor._reset_project()
            self.editor.refresh_projects()
            self._update_runtime_status()
            return
        if updated.missing:
            self.current_project = None
            self.editor._reset_project()
            self.editor.refresh_projects()
            self._update_runtime_status()
        else:
            self.current_project = updated
            if self.editor.project is not None and self.editor.project.id == updated.id:
                self.editor.set_project(updated)
            self._update_runtime_status()

    def _on_project_opened(self, project: Project):
        if not self.editor.set_project(project):
            return
        self.current_project = project
        self._update_runtime_status()
        self.bot_manager.select_project(project.id)
        self.block_library.set_project(project)
        self.open_page(1)

    def _editor_project_selected(self, project: Project):
        self.current_project = project
        self.bot_manager.select_project(project.id)
        self._update_runtime_status()

    def _prepare_launch(self, project: Project) -> bool:
        if self.editor.has_unsaved_for(project.id) and not self.editor.save_all():
            return False
        if project.entrypoint == GENERATED_FILE and self.visual_editor.has_unsaved_for(project.id):
            QMessageBox.information(
                self, "Unsaved visual changes",
                "This bot is configured to run visual_bot.py, but its Blockly workspace has unsaved changes. "
                "Open Visual Editor and choose Run Visual Bot to save, generate, and launch the latest blocks."
            )
            return False
        return True

    def _open_python_project(self, project: Project, filename: str | None = None,
                             line: int = 1, col: int = 1):
        if self.preferences.experience == "Beginner":
            QMessageBox.information(self, "Python Editor", "Switch to Intermediate or Advanced in Settings to edit Python files.")
            return
        if not self.editor.set_project(project):
            return
        self.current_project = project
        if filename:
            if not self.editor.open_file(filename):
                return
            tab = self.editor._current_tab()
            if tab is not None:
                tab.editor.go_to(line, col)
        self.open_page(2)

    def _open_visual_project(self, project: Project):
        if self.visual_editor.set_project(project):
            self.current_project = project
            self.open_page(4)

    def _open_runtime_project(self, project: Project):
        self.current_project = project
        self.bot_manager.select_project(project.id)
        self.open_page(3)

    def _show_project_health(self, project: Project):
        dialog = ProjectHealthDialog(project, self)
        dialog.open_file_requested.connect(
            lambda filename, line, col: self._open_python_project(project, filename, line, col)
        )
        dialog.exec()

    def _editor_run(self, project: Project):
        self.bot_manager.select_project(project.id)
        if self.runtime.is_active(project.id):
            if self.runtime.state(project.id).status != "running":
                QMessageBox.information(self, "Bot busy", "Wait for the current environment operation to finish before running this project.")
                return
            result = QMessageBox.question(self, "Restart running bot?", "This bot is running. Restart it using the saved source files?")
            if result != QMessageBox.StandardButton.Yes:
                return
            self.bot_manager.restart_bot()
        else:
            self.bot_manager.start_bot()
        self.open_page(3)

    def _visual_run(self, project: Project):
        # Generated source lives beside the handwritten entry point. Run Visual Bot
        # deliberately switches the project's selected entry point to the generated file.
        if self.runtime.is_active(project.id):
            if self.runtime.state(project.id).status != "running":
                QMessageBox.information(self, "Bot busy", "Wait for the current environment operation to finish.")
                return
            answer = QMessageBox.question(self, "Restart running bot?", "Restart the running bot with the newly generated visual code?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            updated = self.projects.get(project.id)
            if updated.entrypoint != GENERATED_FILE:
                updated = self.projects.update_settings(updated.id, updated.description, GENERATED_FILE)
        except (ProjectError, OSError) as exc:
            QMessageBox.warning(self, "Visual bot could not start", str(exc))
            return
        self.current_project = updated
        self.visual_editor.project = updated
        self.bot_manager.select_project(updated.id)
        if self.runtime.is_active(updated.id):
            self.bot_manager.restart_bot()
        else:
            self.bot_manager.start_bot()
        self.open_page(3)

    def _visual_open_python(self, project: Project):
        if not (project.path / GENERATED_FILE).is_file():
            QMessageBox.information(self, "Generate Python first", "Click Generate Python to create visual_bot.py, then open it in the Python Editor.")
            return
        if self.editor.set_project(project):
            self.editor.refresh_tree()
            self.editor.open_file(GENERATED_FILE)
            self.open_page(2)

    def _editor_stop(self, project: Project):
        self.bot_manager.select_project(project.id)
        self.bot_manager.stop_bot()
        self.open_page(3)

    def _editor_console(self, project: Project):
        self.bot_manager.select_project(project.id)
        self.open_page(3)

    def _update_runtime_status(self):
        active = sum(1 for state in self.runtime.all_states().values() if state.status == "running")
        name = f"  •  Project: {self.current_project.name}" if self.current_project else ""
        bot_status = f"{active} running bot process{'es' if active != 1 else ''}" if active else "No bot running"
        self.status_label.setText(f"●  Ready{name}  •  {bot_status}")

    def closeEvent(self, event):
        states = self.runtime.all_states()
        active = sum(1 for state in states.values() if state.status in ACTIVE)
        if active:
            decision = QMessageBox.question(
                self, "Exit Discrat?",
                f"{active} bot or environment operation(s) are active.\n\n"
                "Exiting will stop all managed processes. Exit and stop them?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if decision != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        if not self.editor.confirm_close() or not self.visual_editor.confirm_close():
            event.ignore()
            return
        self._save_layout()
        self.bot_manager.timer.stop()
        self.runtime.shutdown()
        event.accept()

    def apply_theme(self):
        self.setStyleSheet(stylesheet(self.preferences.theme))
        self.editor.set_theme(self.preferences.theme)
        self.visual_editor.set_theme(self.preferences.theme)

    def open_page(self, index):
        self.stack.setCurrentIndex(index)
        if index == 0:
            self.dashboard.refresh()
        if index == 2:
            self.editor.refresh_projects()
        if index == 3:
            self.bot_manager.refresh_projects()
        if index == 4:
            self.visual_editor.refresh_projects()
            if self.current_project is not None:
                self.visual_editor.set_project(self.current_project)
        if index == 5:
            self.block_library.refresh_projects()
            if self.current_project is not None:
                try:
                    self.block_library.set_project(self.current_project)
                except (OSError, ValueError, VisualError, ProjectError) as exc:
                    QMessageBox.warning(self, "Block Library unavailable", str(exc))
        project_pages = {1, 2, 3, 4, 5}
        self.breadcrumb.setText(PAGES[index][0] + (
            f"  /  {self.current_project.name}" if index in project_pages and self.current_project else ""
        ))
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)
