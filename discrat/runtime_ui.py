"""Native Qt Widgets runtime control panel, used on Windows and Linux."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog, QFrame, QFormLayout, QHBoxLayout,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QComboBox,
    QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView, QVBoxLayout, QWidget,
)
from PySide6.QtGui import QFont, QTextCursor

from .credentials import TokenVault
from .runtime_config import (
    EnvironmentStore, EnvironmentConfigError, parse_variable_entry,
    validate_variables, validate_token_alias,
)
from .projects import Project, ProjectManager, ProjectError
from .runtime import ACTIVE, RuntimeManager, RuntimeErrorInfo, project_python
from .project_ui import action, text_label
from .log_filter import filtered_logs


class TokenDialog(QDialog):
    def __init__(self, project: Project, vault: TokenVault, parent=None):
        super().__init__(parent)
        self.project = project
        self.vault = vault
        self.setWindowTitle(f"Bot Token — {project.name}")
        self.setMinimumWidth(500)
        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.setContentsMargins(22, 22, 22, 22)
        root.addWidget(text_label("Configure Discord bot token", "subheading"))
        root.addWidget(text_label(
            "Paste the bot token from the Discord Developer Portal. Never share this token or place it in source files.",
            "muted", True,
        ))
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("Paste token here (never displayed or logged)")
        form = QFormLayout()
        form.addRow("Bot token", self.token)
        root.addLayout(form)
        self.info = text_label("", "muted", True)
        root.addWidget(self.info)
        buttons = QHBoxLayout()
        self.remove_button = action("Forget Token", self._delete)
        buttons.addWidget(self.remove_button)
        buttons.addStretch()
        cancel = action("Cancel", self.reject)
        buttons.addWidget(cancel)
        buttons.addWidget(action("Save Token", self._save, True))
        root.addLayout(buttons)
        self._update_info()

    def _update_info(self):
        available = self.vault.get(self.project.id) is not None
        storage = ("The operating system credential store is available."
                   if self.vault.persistent_available else
                   "No supported secure credential store detected. Tokens will be stored in memory only and lost when Discrat exits.")
        self.info.setText(("A token is configured. " if available else "No token configured. ") + storage)
        self.remove_button.setEnabled(available)

    def _save(self):
        try:
            persisted = self.vault.store(self.project.id, self.token.text())
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid token", str(exc))
            return
        self.token.clear()
        if not persisted:
            QMessageBox.information(self, "Session-only token", "No secure system keyring was available. The token will only remain in memory until Discrat closes.")
        self.accept()

    def _delete(self):
        try:
            self.vault.delete(self.project.id)
        except RuntimeError as exc:
            QMessageBox.warning(self, "Token removal failed", str(exc))
            return
        self.token.clear()
        self.accept()


class EnvironmentDialog(QDialog):
    """Edit ordinary variables and the secure Discord token in one place.

    The table is a *list*, not an inline editor: a separate QLineEdit handles
    names containing underscores, and pasted ``NAME=value`` assignments.
    Tokens are persisted exclusively through TokenVault, never EnvironmentStore.
    """

    def __init__(self, project: Project, store: EnvironmentStore, vault: TokenVault, parent=None):
        super().__init__(parent)
        self.project = project
        self.store = store
        self.vault = vault
        self.setWindowTitle(f"Environment Variables — {project.name}")
        self.setMinimumSize(660, 570)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(10)
        layout.addWidget(text_label("Bot environment & credentials", "subheading"))
        layout.addWidget(text_label(
            "Add regular settings such as GUILD_ID. Type a name containing underscores "
            "and its value, or paste GUILD_ID=123456789 in the name field. "
            "The values are passed to your bot when it starts.", "muted", True))

        form = QFormLayout()
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("GUILD_ID or GUILD_ID=123456789")
        self.value_input = QLineEdit()
        self.value_input.setPlaceholderText("123456789")
        form.addRow("Variable name", self.name_input)
        form.addRow("Value", self.value_input)
        layout.addLayout(form)

        row_buttons = QHBoxLayout()
        self.add_button = action("Add / Update Variable", self._add_or_update)
        row_buttons.addWidget(self.add_button)
        row_buttons.addWidget(action("Remove Selected", self._remove_row))
        row_buttons.addStretch()
        layout.addLayout(row_buttons)

        self._editing_row: int | None = None
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Variable name", "Value"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._select_item)
        layout.addWidget(self.table, 1)
        self.name_input.returnPressed.connect(self._add_or_update)
        self.value_input.returnPressed.connect(self._add_or_update)

        layout.addWidget(text_label(
            "Discord bot token (secure). Discrat provides it to your bot as an environment "
            "variable under the name below. The token is NEVER saved in the table or project files.",
            "muted", True))
        secret_form = QFormLayout()
        self.alias = QLineEdit()
        self.alias.setPlaceholderText("DISCORD_TOKEN, BOT_TOKEN, or TOKEN")
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("Leave blank to keep the current token")
        secret_form.addRow("Token variable name", self.alias)
        secret_form.addRow("Discord bot token", self.token)
        layout.addLayout(secret_form)
        self.token_info = text_label("", "muted", True)
        layout.addWidget(self.token_info)

        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(action("Cancel", self.reject))
        buttons.addWidget(action("Save Configuration", self._save, True))
        layout.addLayout(buttons)

        config = store.load(project.id)
        self.alias.setText(config.token_alias)
        for name, value in config.variables.items():
            self._add_row(name, value)
        self._token_status()
        self.name_input.setFocus()

    def _token_status(self):
        configured = self.vault.get(self.project.id) is not None
        location = ("system credential store" if self.vault.persistent_available
                    else "current session only (no supported secure keyring)")
        self.token_info.setText(
            ("Token configured" if configured else "No token configured") +
            f" · Storage: {location}. Leave the token field empty to keep the existing token."
        )

    def _add_row(self, name: str, value: str):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(name))
        self.table.setItem(row, 1, QTableWidgetItem(value))

    def _select_item(self):
        selected = self.table.selectedIndexes()
        if not selected:
            return
        row = selected[0].row()
        self._editing_row = row
        item = self.table.item(row, 0)
        value = self.table.item(row, 1)
        if item:
            self.name_input.setText(item.text())
            self.value_input.setText(value.text() if value else "")

    def _clear_entry(self):
        self._editing_row = None
        self.table.clearSelection()
        self.name_input.clear()
        self.value_input.clear()
        self.name_input.setFocus()

    def _add_or_update(self) -> bool:
        try:
            name, value = parse_variable_entry(self.name_input.text(), self.value_input.text())
            alias = validate_token_alias(self.alias.text().strip())
            if name.upper() in {"DISCORD_TOKEN", "BOT_TOKEN", "TOKEN", alias.upper()}:
                # A pasted TOKEN=value assignment goes to the secure credential
                # field, never the ordinary SQLite-backed variable table.
                if not value:
                    raise EnvironmentConfigError("Enter your Discord token in the secure token field below.")
                if self.token.text() and self.token.text() != value:
                    raise EnvironmentConfigError("Two different token values were entered. Check the secure token field.")
                self.alias.setText(name)
                self.token.setText(value)
                self._clear_entry()
                return True
            validate_variables({name: value}, token_alias=alias)
            selected = self._editing_row if self._editing_row is not None else -1
            rows_with_name = [
                r for r in range(self.table.rowCount())
                if self.table.item(r, 0).text().upper() == name.upper()
            ]
            if rows_with_name and selected not in rows_with_name:
                raise EnvironmentConfigError(f"{name} already exists. Select it to update its value.")
            row = selected if selected >= 0 else (rows_with_name[0] if rows_with_name else -1)
            if row < 0:
                self._add_row(name, value)
            else:
                self.table.item(row, 0).setText(name)
                self.table.item(row, 1).setText(value)
        except EnvironmentConfigError as exc:
            QMessageBox.warning(self, "Invalid environment variable", str(exc))
            return False
        self._clear_entry()
        return True

    def _remove_row(self):
        row = self._editing_row if self._editing_row is not None else -1
        if row >= 0:
            self.table.removeRow(row)
        self._clear_entry()

    def _save(self):
        if self.name_input.text().strip() or self.value_input.text():
            if not self._add_or_update():
                return
        variables = {
            self.table.item(row, 0).text(): self.table.item(row, 1).text()
            for row in range(self.table.rowCount())
        }
        token = self.token.text()
        try:
            alias = validate_token_alias(self.alias.text().strip())
            validate_variables(variables, token_alias=alias)
            # Validate the token before modifying either saved setting.
            if token:
                self.vault.validate_token(token)
            self.store.save(self.project.id, variables, alias)
            if token:
                persisted = self.vault.store(self.project.id, token)
                self.token.clear()
                if not persisted:
                    QMessageBox.information(
                        self, "Session-only token",
                        "No secure system credential store is available. The Discord token "
                        "will only remain in memory until Discrat closes."
                    )
        except (EnvironmentConfigError, ValueError, OSError) as exc:
            QMessageBox.warning(self, "Invalid environment settings", str(exc))
            return
        self.accept()


class BotManagerPage(QWidget):
    """Independent bots, live process logs and explicit environment setup."""
    counts_changed = Signal()
    python_requested = Signal(object)
    visual_requested = Signal(object)
    health_requested = Signal(object)

    def __init__(self, projects: ProjectManager, runtime: RuntimeManager, vault: TokenVault, parent=None):
        super().__init__(parent)
        self.projects = projects
        self.runtime = runtime
        self.vault = vault
        self.environment_store = EnvironmentStore(projects.data_dir)
        self.pre_launch = None
        self._selected_id = None
        self._last_status = None
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 26)
        root.setSpacing(12)
        root.addWidget(text_label("Bot Manager", "heading"))
        root.addWidget(text_label("Run and monitor local Python and Discord bots. Each project uses its own Python environment.", "muted", True))

        toolbar = QHBoxLayout()
        toolbar.addWidget(action("Refresh Projects", self.refresh_projects))
        toolbar.addWidget(text_label("Bots stop when Discrat exits. Discord connectivity requires internet.", "muted", True))
        toolbar.addStretch()
        root.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter = splitter
        left = QFrame()
        left.setObjectName("card")
        l = QVBoxLayout(left)
        l.setContentsMargins(12, 13, 12, 12)
        l.setSpacing(10)
        l.addWidget(text_label("YOUR BOTS", "eyebrow"))
        self.list = QListWidget()
        self.list.setObjectName("botList")
        self.list.currentItemChanged.connect(self._select_changed)
        l.addWidget(self.list, 1)
        splitter.addWidget(left)

        right = QFrame()
        right.setObjectName("card")
        p = QVBoxLayout(right)
        p.setContentsMargins(18, 18, 18, 18)
        p.setSpacing(10)
        self.title = text_label("Select a bot", "subheading")
        p.addWidget(self.title)
        self.path = text_label("Choose a project to configure its runtime.", "muted", True)
        self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        p.addWidget(self.path)
        self.status = text_label("Process: Stopped  ·  Discord connection: Not verified", "muted", True)
        p.addWidget(self.status)
        self.entrypoint_label = text_label("Startup file: none selected", "muted", True)
        p.addWidget(self.entrypoint_label)
        self.environment = text_label("Python environment: not prepared", "muted", True)
        p.addWidget(self.environment)
        self.credential = text_label("Token: not configured", "muted")
        p.addWidget(self.credential)
        self.env_summary = text_label("Variables: none configured", "muted")
        p.addWidget(self.env_summary)

        actions1 = QHBoxLayout()
        self.start_button = action("▶ Start", self.start_bot, True)
        self.stop_button = action("■ Stop", self.stop_bot)
        self.restart_button = action("↻ Restart", self.restart_bot)
        for btn in (self.start_button, self.stop_button, self.restart_button):
            actions1.addWidget(btn)
        actions1.addStretch()
        p.addLayout(actions1)
        actions2 = QHBoxLayout()
        self.prepare_button = action("Prepare Environment", self.prepare)
        self.install_button = action("Install Requirements", self.install)
        self.token_button = action("Bot Token…", self.edit_token)
        self.env_button = action("Environment Variables…", self.edit_environment)
        for btn in (self.prepare_button, self.install_button, self.token_button, self.env_button):
            actions2.addWidget(btn)
        actions2.addStretch()
        p.addLayout(actions2)
        navigation = QHBoxLayout()
        self.edit_python_btn = action("Edit Python", self.edit_python)
        self.edit_visual_btn = action("Visual Blocks", self.edit_visual)
        self.check_project_btn = action("Check Project", self.check_project)
        for button in (self.edit_python_btn, self.edit_visual_btn, self.check_project_btn):
            navigation.addWidget(button)
        navigation.addStretch()
        p.addLayout(navigation)
        p.addSpacing(8)
        console_header = QHBoxLayout()
        console_header.addWidget(text_label("LIVE CONSOLE", "eyebrow"))
        console_header.addStretch()
        self.log_search = QLineEdit()
        self.log_search.setPlaceholderText("Find in logs…")
        self.log_search.setClearButtonEnabled(True)
        self.log_search.setMaximumWidth(240)
        self.log_search.textChanged.connect(self._render_console)
        console_header.addWidget(self.log_search)
        self.log_mode = QComboBox()
        self.log_mode.addItems(["All output", "Errors only"])
        self.log_mode.currentIndexChanged.connect(self._render_console)
        console_header.addWidget(self.log_mode)
        self.log_count = text_label("0 lines", "muted")
        console_header.addWidget(self.log_count)
        self.clear_button = action("Clear Logs", self.clear_logs)
        console_header.addWidget(self.clear_button)
        p.addLayout(console_header)
        self.console = QPlainTextEdit()
        self.console.setObjectName("botConsole")
        self.console.setReadOnly(True)
        self.console.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.console.document().setMaximumBlockCount(1500)
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.console.setFont(font)
        self.console.setPlaceholderText("Live output and errors from this bot appear here…")
        p.addWidget(self.console, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 5)
        splitter.setSizes([300, 830])
        root.addWidget(splitter, 1)

        self.timer = QTimer(self)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self._poll)
        self.timer.start()
        self.refresh_projects()

    def selected_project(self) -> Project | None:
        item = self.list.currentItem()
        if not item:
            return None
        try:
            return self.projects.get(item.data(Qt.ItemDataRole.UserRole))
        except ProjectError:
            return None

    def select_project(self, project_id: str):
        self.refresh_projects(select_id=project_id)

    def refresh_projects(self, select_id: str | None = None):
        selected = select_id or self._selected_id
        self.list.blockSignals(True)
        self.list.clear()
        for project in self.projects.list_projects():
            status = self.runtime.state(project.id).status.title()
            item = QListWidgetItem(f"{project.name}\n{status}" + ("  ·  Missing" if project.missing else ""))
            item.setData(Qt.ItemDataRole.UserRole, project.id)
            self.list.addItem(item)
            if selected == project.id:
                self.list.setCurrentItem(item)
        if self.list.count() and self.list.currentRow() == -1:
            self.list.setCurrentRow(0)
        self.list.blockSignals(False)
        self._select_changed()

    def _select_changed(self, *_):
        project = self.selected_project()
        self._selected_id = project.id if project else None
        self._render_console()
        self._last_status = None
        self._update_details()

    def _update_details(self):
        project = self.selected_project()
        enabled = project is not None and not project.missing
        running = self.runtime.state(project.id).status if project else "stopped"
        busy = running in ACTIVE
        for btn in (self.token_button, self.env_button, self.clear_button,
                    self.edit_python_btn, self.edit_visual_btn, self.check_project_btn):
            btn.setEnabled(enabled)
        self.prepare_button.setEnabled(enabled and not busy and not project_python(project).is_file() if project else False)
        self.install_button.setEnabled(enabled and not busy and project_python(project).is_file() if project else False)
        self.start_button.setEnabled(enabled and not busy and project_python(project).is_file() if project else False)
        self.stop_button.setEnabled(enabled and busy)
        self.restart_button.setEnabled(enabled and running in {"running", "starting", "stopped", "crashed"} and project_python(project).is_file() if project else False)
        if not project:
            self.title.setText("Select a bot")
            self.path.setText("Choose a project to configure its runtime.")
            self.status.setText("Process: Stopped  ·  Discord connection: Not verified")
            self.entrypoint_label.setText("Startup file: none selected")
            self.environment.setText("Python environment: not prepared")
            self.credential.setText("Token: not configured")
            self.env_summary.setText("Variables: none configured")
            return
        state = self.runtime.state(project.id)
        self.title.setText(project.name)
        self.path.setText(str(project.path))
        pid = f"  ·  PID {state.pid}" if state.pid else ""
        self.status.setText(f"Process: {state.status.title()}{pid}  ·  Discord connection: Not verified")
        self.entrypoint_label.setText(f"Startup file: {project.entrypoint}" +
                                      ("  ·  Generated by Visual Editor" if project.entrypoint == "visual_bot.py" else "  ·  Python source"))
        interp = project_python(project)
        self.environment.setText("Python environment: " + (str(interp) if interp.is_file() else "Not prepared"))
        self.credential.setText("Token: " + ("Configured (never displayed)" if self.vault.get(project.id) else "Not configured"))
        config = self.environment_store.load(project.id)
        n = len(config.variables)
        self.env_summary.setText(f"Variables: {n} configured" + (
            f"  ·  Token name: {config.token_alias}" if config.token_alias != "DISCORD_TOKEN" else ""))

    def _operation_error(self, error: Exception):
        QMessageBox.warning(self, "Bot manager", str(error))

    def _run(self, func, *args):
        try:
            func(*args)
        except (RuntimeErrorInfo, ProjectError, OSError) as exc:
            self._operation_error(exc)
        self._update_details()

    def prepare(self):
        project = self.selected_project()
        if project:
            self._run(self.runtime.prepare, project)

    def install(self):
        project = self.selected_project()
        if project:
            if QMessageBox.question(self, "Install dependencies?", "This runs pip for the project's requirements.txt. Packages may be downloaded from the internet and installation scripts may execute locally. Continue?") == QMessageBox.StandardButton.Yes:
                self._run(self.runtime.install_requirements, project)

    def start_bot(self):
        project = self.selected_project()
        if project and (self.pre_launch is None or self.pre_launch(project)):
            config = self.environment_store.load(project.id)
            self._run(self.runtime.start, project, self.vault.get(project.id), config.variables, config.token_alias)

    def stop_bot(self):
        project = self.selected_project()
        if project:
            self._run(self.runtime.stop, project.id)

    def restart_bot(self):
        project = self.selected_project()
        if project and (self.pre_launch is None or self.pre_launch(project)):
            config = self.environment_store.load(project.id)
            self._run(self.runtime.restart, project, self.vault.get(project.id), config.variables, config.token_alias)

    def edit_token(self):
        project = self.selected_project()
        if project:
            TokenDialog(project, self.vault, self).exec()
            self._update_details()

    def edit_environment(self):
        project = self.selected_project()
        if project:
            EnvironmentDialog(project, self.environment_store, self.vault, self).exec()
            self._update_details()

    def edit_python(self):
        project = self.selected_project()
        if project:
            self.python_requested.emit(project)

    def edit_visual(self):
        project = self.selected_project()
        if project:
            self.visual_requested.emit(project)

    def check_project(self):
        project = self.selected_project()
        if project:
            self.health_requested.emit(project)

    def _render_console(self, *_):
        project = self.selected_project()
        if project is None:
            self.console.clear()
            self.log_count.setText("0 lines")
            return
        logs = self.runtime.log_history(project.id)
        displayed = filtered_logs(logs, self.log_search.text(), self.log_mode.currentIndex() == 1)
        self.console.setPlainText("\n".join(displayed))
        self.log_count.setText(f"{len(displayed)} / {len(logs)} lines")
        self.console.moveCursor(QTextCursor.MoveOperation.End)

    def clear_logs(self):
        project = self.selected_project()
        if project:
            self.runtime.clear_logs(project.id)
            self._render_console()

    def _poll(self):
        changed = False
        console_changed = False
        for event in self.runtime.poll_events():
            if event.project_id == self._selected_id and event.kind in {"log", "status"}:
                console_changed = True
                if filtered_logs([event.message], self.log_search.text(), self.log_mode.currentIndex() == 1):
                    self.console.appendPlainText(event.message)
            if event.kind == "status":
                changed = True
        if console_changed and self._selected_id:
            lines = self.runtime.log_history(self._selected_id)
            shown = filtered_logs(lines, self.log_search.text(), self.log_mode.currentIndex() == 1)
            self.log_count.setText(f"{len(shown)} / {len(lines)} lines")
        if changed:
            self._update_details()
            for i in range(self.list.count()):
                item = self.list.item(i)
                pid = item.data(Qt.ItemDataRole.UserRole)
                try:
                    name = self.projects.get(pid).name
                except ProjectError:
                    continue
                status = self.runtime.state(pid).status.title()
                item.setText(f"{name}\n{status}")
            self.counts_changed.emit()
