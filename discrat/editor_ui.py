"""Native, multi-tab Python project editor for Discrat v0.4.0.

The GUI uses Qt Widgets rather than a web server or an embedded webpage.
"""
from __future__ import annotations

from pathlib import Path
import re

from PySide6.QtCore import Qt, QTimer, Signal, QRect, QSize
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QShortcut, QSyntaxHighlighter, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QTextEdit,
)

from .editor_core import (
    Diagnostic, EditorError, ExternalModificationError, FileSnapshot,
    create_file, format_python, list_editable_files, read_text, save_text, validate_python,
)
from .projects import Project, ProjectManager, ProjectError
from .project_ui import action, text_label


class PythonHighlighter(QSyntaxHighlighter):
    """Lightweight syntax coloring; syntax validity is checked by ast.parse."""

    def __init__(self, document, theme: str = "Dark"):
        super().__init__(document)
        self._rules: list[tuple[re.Pattern, str, int]] = []
        self.set_theme(theme)

    def set_theme(self, theme: str) -> None:
        dark = theme == "Dark"
        palette = {
            "keyword": "#c69cf4" if dark else "#7c3fb2",
            "string": "#b7d89b" if dark else "#317a42",
            "comment": "#8492a5" if dark else "#6f7d89",
            "number": "#e0b47c" if dark else "#9b5c1b",
            "decorator": "#8abcf7" if dark else "#1b65b6",
            "function": "#85c7e8" if dark else "#20719a",
        }
        self.colors = palette
        self._rules = [
            (re.compile(r"\b(?:False|None|True|and|as|assert|async|await|break|class|continue|def|del|elif|else|except|finally|for|from|global|if|import|in|is|lambda|nonlocal|not|or|pass|raise|return|try|while|with|yield)\b"), "keyword", 0),
            (re.compile(r"\b\d+(?:\.\d+)?\b"), "number", 0),
            (re.compile(r"\b(?:def|class)\s+([A-Za-z_]\w*)"), "function", 1),
            (re.compile(r"^\s*@[\w.]+", re.M), "decorator", 0),
            (re.compile(r"(?:\b[rRbBuUfF]{0,2})?(?:\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"), "string", 0),
            (re.compile(r"#.*$"), "comment", 0),
        ]
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        for regex, color_name, group in self._rules:
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(self.colors[color_name]))
            if color_name == "keyword":
                fmt.setFontWeight(QFont.Weight.DemiBold)
            for match in regex.finditer(text):
                begin, end = match.span(group)
                if begin >= 0:
                    self.setFormat(begin, end - begin, fmt)


class _LineNumberArea(QWidget):
    def __init__(self, editor: "CodeEdit"):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.editor.line_number_width(), 0)

    def paintEvent(self, event) -> None:
        self.editor.paint_line_numbers(event)


class CodeEdit(QPlainTextEdit):
    """Qt editor with a native line-number gutter and 4-space indentation."""

    def __init__(self, theme="Dark", parent=None):
        super().__init__(parent)
        font = QFont("monospace", 11)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setPlaceholderText("Open a file from the project explorer to begin editing…")
        self._area = _LineNumberArea(self)
        self._theme = theme
        self._error_line = None
        self.blockCountChanged.connect(self._update_width)
        self.updateRequest.connect(self._update_area)
        self.cursorPositionChanged.connect(self._highlight_line)
        self._update_width(0)
        self._highlight_line()
        self.highlighter = PythonHighlighter(self.document(), theme)

    def set_theme(self, theme: str) -> None:
        self._theme = theme
        self.highlighter.set_theme(theme)
        self._highlight_line()
        self._area.update()

    def line_number_width(self) -> int:
        digits = len(str(max(1, self.blockCount())))
        return 14 + self.fontMetrics().horizontalAdvance("9") * max(3, digits)

    def _update_width(self, _):
        self.setViewportMargins(self.line_number_width(), 0, 0, 0)

    def _update_area(self, rect, dy):
        if dy:
            self._area.scroll(0, dy)
        else:
            self._area.update(0, rect.y(), self._area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_width(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        content = self.contentsRect()
        self._area.setGeometry(QRect(content.left(), content.top(), self.line_number_width(), content.height()))

    def paint_line_numbers(self, event):
        painter = QPainter(self._area)
        dark = self._theme == "Dark"
        painter.fillRect(event.rect(), QColor("#202630" if dark else "#edf1f7"))
        painter.setPen(QColor("#8895a7" if dark else "#68758a"))
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.drawText(0, top, self._area.width() - 7, self.fontMetrics().height(),
                                 Qt.AlignmentFlag.AlignRight, str(block_number + 1))
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            block_number += 1

    def _highlight_line(self):
        selections = []
        if not self.isReadOnly():
            cursor = self.textCursor()
            cursor.clearSelection()
            highlight = QTextEdit.ExtraSelection()
            highlight.cursor = cursor
            highlight.format.setBackground(QColor("#26303c" if self._theme == "Dark" else "#e7eef9"))
            highlight.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            selections.append(highlight)
        self.setExtraSelections(selections)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Tab and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            self.insertPlainText("    ")
            return
        super().keyPressEvent(event)

    def go_to(self, line: int, col: int = 1) -> None:
        block = self.document().findBlockByNumber(max(0, line - 1))
        if block.isValid():
            cursor = QTextCursor(block)
            cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, max(0, col - 1))
            self.setTextCursor(cursor)
            self.centerCursor()
            self.setFocus()


class _Tab(QWidget):
    def __init__(self, snapshot: FileSnapshot, theme: str, parent=None):
        super().__init__(parent)
        self.snapshot = snapshot
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.editor = CodeEdit(theme, self)
        self.editor.setPlainText(snapshot.content)
        self.editor.document().setModified(False)
        layout.addWidget(self.editor)

    @property
    def dirty(self) -> bool:
        return self.editor.document().isModified()


class EditorPage(QWidget):
    """Tabbed project editor. All potentially destructive changes prompt first."""
    run_requested = Signal(object)
    stop_requested = Signal(object)
    console_requested = Signal(object)
    project_selected = Signal(object)
    health_requested = Signal(object)

    def __init__(self, manager: ProjectManager, theme: str = "Dark", parent=None):
        super().__init__(parent)
        self.manager = manager
        self.project: Project | None = None
        self.theme = theme
        self._tabs_by_path: dict[str, _Tab] = {}
        self._setup_ui()
        self.refresh_projects()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 19)
        root.setSpacing(10)
        heading = QHBoxLayout()
        heading.addWidget(text_label("Python Editor", "heading"))
        heading.addStretch()
        self.project_picker = QComboBox()
        self.project_picker.setMinimumWidth(190)
        self.project_picker.currentIndexChanged.connect(self._project_changed)
        heading.addWidget(self.project_picker)
        root.addLayout(heading)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(7)
        self.new_btn = action("+ File", self.create_new_file)
        self.save_btn = action("Save", self.save_current)
        self.save_all_btn = action("Save All", self.save_all)
        self.format_btn = action("Format", self.format_current)
        self.check_btn = action("Check Syntax", self.validate_current)
        self.health_btn = action("Project Health", self.request_health)
        self.find_btn = action("Find / Replace", self.toggle_find)
        self.run_btn = action("▶ Run / Restart", self.request_run, True)
        self.stop_btn = action("■ Stop", self.request_stop)
        self.console_btn = action("Console", self.request_console)
        for button in (self.new_btn, self.save_btn, self.save_all_btn, self.format_btn, self.check_btn, self.health_btn, self.find_btn):
            toolbar.addWidget(button)
        toolbar.addStretch()
        for button in (self.run_btn, self.stop_btn, self.console_btn):
            toolbar.addWidget(button)
        root.addLayout(toolbar)

        self.find_widget = QFrame()
        find_row = QHBoxLayout(self.find_widget)
        find_row.setContentsMargins(0, 0, 0, 0)
        self.find_text = QLineEdit()
        self.find_text.setPlaceholderText("Find in current file…")
        self.find_text.returnPressed.connect(self.find_next)
        self.replace_text = QLineEdit()
        self.replace_text.setPlaceholderText("Replace with…")
        find_row.addWidget(self.find_text, 2)
        find_row.addWidget(action("Next", self.find_next))
        find_row.addWidget(self.replace_text, 2)
        find_row.addWidget(action("Replace", self.replace_one))
        find_row.addWidget(action("Replace All", self.replace_all))
        find_row.addWidget(action("×", self.toggle_find))
        self.find_widget.hide()
        root.addWidget(self.find_widget)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter = splitter
        sidebar = QFrame()
        sidebar.setObjectName("card")
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(11, 12, 11, 12)
        side_layout.setSpacing(8)
        side_head = QHBoxLayout()
        side_head.addWidget(text_label("EXPLORER", "eyebrow"))
        side_head.addStretch()
        side_head.addWidget(action("↻", self.refresh_tree))
        side_layout.addLayout(side_head)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setObjectName("codeExplorer")
        self.tree.itemDoubleClicked.connect(self._file_double_click)
        self.tree.itemActivated.connect(self._file_double_click)
        side_layout.addWidget(self.tree, 1)
        splitter.addWidget(sidebar)

        editor_panel = QWidget()
        center_layout = QVBoxLayout(editor_panel)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(6)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._tab_changed)
        center_layout.addWidget(self.tabs, 1)
        self.empty_label = text_label("Open a project, then double-click a file in the explorer.", "muted", True)
        center_layout.addWidget(self.empty_label)
        splitter.addWidget(editor_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 4)
        splitter.setSizes([240, 800])
        root.addWidget(splitter, 1)
        bottom = QHBoxLayout()
        self.message = text_label("No project selected", "muted", True)
        bottom.addWidget(self.message, 1)
        self.position = text_label("", "muted")
        bottom.addWidget(self.position)
        root.addLayout(bottom)
        self._refresh_controls()

    def refresh_projects(self):
        selected = self.project.id if self.project is not None else None
        was_blocked = self.project_picker.blockSignals(True)
        try:
            self.project_picker.clear()
            self.project_picker.addItem("Select a project…", None)
            for project in self.manager.list_projects():
                if not project.missing:
                    self.project_picker.addItem(project.name, project.id)
            for i in range(self.project_picker.count()):
                if self.project_picker.itemData(i) == selected:
                    self.project_picker.setCurrentIndex(i)
                    break
        finally:
            self.project_picker.blockSignals(was_blocked)

    def _project_changed(self, index: int):
        project_id = self.project_picker.itemData(index) if index >= 0 else None
        previous_id = self.project.id if self.project else None
        if project_id == previous_id:
            return
        if project_id is None:
            if self.confirm_close():
                self._reset_project()
            else:
                self.refresh_projects()
            return
        try:
            project = self.manager.get(project_id)
        except ProjectError as exc:
            self._warn("Project unavailable", str(exc))
            self.refresh_projects()
            return
        if not self.set_project(project):
            self.refresh_projects()

    def _reset_project(self):
        self._clear_tabs()
        self.project = None
        self.tree.clear()
        self.message.setText("No project selected")
        self._refresh_controls()

    def set_project(self, project: Project) -> bool:
        if self.project is not None and self.project.id == project.id and self.project.path == project.path:
            self.project = project
            self.refresh_projects()
            return True
        if not self.confirm_close():
            return False
        self._clear_tabs()
        self.project = project
        self.refresh_projects()
        self.refresh_tree()
        self.message.setText(f"Editing: {project.name}  ·  {project.path}")
        self._refresh_controls()
        self.project_selected.emit(project)
        try:
            self.open_file(project.entrypoint)
        except EditorError:
            # Entrypoint may have been renamed outside Discrat; user can choose another file.
            pass
        return True

    def _clear_tabs(self):
        self._tabs_by_path.clear()
        self.tabs.clear()
        self._refresh_controls()

    def refresh_tree(self):
        self.tree.clear()
        if not self.project:
            return
        roots: dict[str, QTreeWidgetItem] = {}
        for relative in list_editable_files(self.project):
            parts = relative.split("/")
            for depth in range(len(parts)):
                label = "/".join(parts[:depth+1])
                if label in roots:
                    continue
                item = QTreeWidgetItem([parts[depth]])
                item.setData(0, Qt.ItemDataRole.UserRole, relative if depth == len(parts)-1 else None)
                if depth == 0:
                    self.tree.addTopLevelItem(item)
                else:
                    roots["/".join(parts[:depth])].addChild(item)
                roots[label] = item
        self.tree.expandToDepth(0)

    def _file_double_click(self, item, _column):
        relative = item.data(0, Qt.ItemDataRole.UserRole)
        if relative:
            self.open_file(relative)

    def open_file(self, relative: str) -> bool:
        if not self.project:
            return False
        if relative in self._tabs_by_path:
            self.tabs.setCurrentWidget(self._tabs_by_path[relative])
            return True
        try:
            snapshot = read_text(self.project, relative)
        except (OSError, EditorError) as exc:
            self._warn("Cannot open file", str(exc))
            return False
        tab = _Tab(snapshot, self.theme)
        tab.editor.document().modificationChanged.connect(lambda _dirty, t=tab: self._mark_tab(t))
        tab.editor.cursorPositionChanged.connect(self._update_position)
        self._tabs_by_path[relative] = tab
        index = self.tabs.addTab(tab, Path(relative).name)
        self.tabs.setTabToolTip(index, relative)
        self.tabs.setCurrentIndex(index)
        if relative == "visual_bot.py":
            self.message.setText("Visual-generated Python: manual edits are allowed, but Blockly will not overwrite modified output.")
        return True

    def create_new_file(self):
        if not self.project:
            return
        filename, accepted = QInputDialog.getText(self, "New File", "Relative file path (e.g. commands/ping.py):")
        if not accepted:
            return
        try:
            snapshot = create_file(self.project, filename.strip())
        except (OSError, EditorError) as exc:
            self._warn("Cannot create file", str(exc))
            return
        self.refresh_tree()
        self.open_file(snapshot.relative)

    def _current_tab(self) -> _Tab | None:
        tab = self.tabs.currentWidget()
        return tab if isinstance(tab, _Tab) else None

    def _mark_tab(self, tab: _Tab):
        index = self.tabs.indexOf(tab)
        if index >= 0:
            self.tabs.setTabText(index, ("● " if tab.dirty else "") + Path(tab.snapshot.relative).name)
        self._refresh_controls()

    def _tab_changed(self, _index):
        self._update_position()
        self._refresh_controls()

    def _update_position(self):
        tab = self._current_tab()
        if tab:
            cursor = tab.editor.textCursor()
            self.position.setText(f"Ln {cursor.blockNumber()+1}, Col {cursor.positionInBlock()+1}  ·  UTF-8")
        else:
            self.position.setText("")

    def _refresh_controls(self):
        has_project = self.project is not None
        tab = self._current_tab()
        for btn in (self.new_btn, self.run_btn, self.stop_btn, self.console_btn, self.health_btn):
            btn.setEnabled(has_project)
        for btn in (self.save_btn, self.save_all_btn, self.format_btn, self.check_btn, self.find_btn):
            btn.setEnabled(tab is not None)
        self.empty_label.setVisible(tab is None)
        self._update_position()

    def _save_tab(self, tab: _Tab) -> bool:
        if not tab.dirty:
            return True
        if self.project is None:
            return False
        try:
            updated = save_text(self.project, tab.snapshot, tab.editor.toPlainText())
        except ExternalModificationError as exc:
            self._warn("File changed outside Discrat", str(exc))
            return False
        except (OSError, EditorError) as exc:
            self._warn("Cannot save file", str(exc))
            return False
        tab.snapshot = updated
        tab.editor.document().setModified(False)
        self._mark_tab(tab)
        self.message.setText(f"Saved {updated.relative}")
        return True

    def save_current(self):
        tab = self._current_tab()
        return self._save_tab(tab) if tab else False

    def save_all(self) -> bool:
        for tab in list(self._tabs_by_path.values()):
            if not self._save_tab(tab):
                return False
        return True

    def has_unsaved_for(self, project_id: str) -> bool:
        return bool(self.project and self.project.id == project_id and any(t.dirty for t in self._tabs_by_path.values()))

    def confirm_close(self) -> bool:
        if not any(tab.dirty for tab in self._tabs_by_path.values()):
            return True
        result = QMessageBox.question(
            self, "Unsaved changes", "Some editor tabs have unsaved changes. Save them before continuing?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if result == QMessageBox.StandardButton.Save:
            return self.save_all()
        return result == QMessageBox.StandardButton.Discard

    def close_tab(self, index: int):
        tab = self.tabs.widget(index)
        if not isinstance(tab, _Tab):
            return
        if tab.dirty:
            result = QMessageBox.question(
                self, "Unsaved file", f"Save changes to {tab.snapshot.relative}?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if result == QMessageBox.StandardButton.Cancel:
                return
            if result == QMessageBox.StandardButton.Save and not self._save_tab(tab):
                return
        self._tabs_by_path.pop(tab.snapshot.relative, None)
        self.tabs.removeTab(index)
        tab.deleteLater()
        self._refresh_controls()

    def validate_current(self):
        tab = self._current_tab()
        if not tab:
            return []
        if not tab.snapshot.relative.endswith(".py"):
            self.message.setText("Syntax checking is available for Python files (.py).")
            return []
        issues = validate_python(tab.editor.toPlainText(), tab.snapshot.relative)
        if issues:
            error = issues[0]
            self.message.setText(f"Syntax error · line {error.line}, column {error.column}: {error.message}")
            tab.editor.go_to(error.line, error.column)
        else:
            self.message.setText(f"✓ No Python syntax errors in {tab.snapshot.relative}")
        return issues

    def format_current(self):
        tab = self._current_tab()
        if not tab or not tab.snapshot.relative.endswith(".py"):
            return
        try:
            formatted = format_python(tab.editor.toPlainText())
        except EditorError as exc:
            self._warn("Formatting failed", str(exc))
            return
        if formatted == tab.editor.toPlainText():
            self.message.setText("Already formatted")
            return
        cursor = tab.editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(formatted)
        cursor.endEditBlock()
        self.message.setText("Formatted with Black · Save to apply to disk")

    def toggle_find(self):
        show = not self.find_widget.isVisible()
        self.find_widget.setVisible(show)
        if show:
            self.find_text.setFocus()
            self.find_text.selectAll()

    def find_next(self) -> bool:
        tab = self._current_tab()
        needle = self.find_text.text()
        if not tab or not needle:
            return False
        if tab.editor.find(needle):
            return True
        cursor = tab.editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        tab.editor.setTextCursor(cursor)
        if tab.editor.find(needle):
            return True
        self.message.setText("No matches found")
        return False

    def replace_one(self):
        tab = self._current_tab()
        if not tab or not self.find_text.text():
            return
        cursor = tab.editor.textCursor()
        if cursor.selectedText() != self.find_text.text():
            if not self.find_next():
                return
            cursor = tab.editor.textCursor()
        cursor.insertText(self.replace_text.text())
        tab.editor.setTextCursor(cursor)
        self.find_next()

    def replace_all(self):
        tab = self._current_tab()
        needle = self.find_text.text()
        if not tab or not needle:
            return
        old = tab.editor.toPlainText()
        count = old.count(needle)
        if not count:
            self.message.setText("No matches found")
            return
        cursor = tab.editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(old.replace(needle, self.replace_text.text()))
        cursor.endEditBlock()
        self.message.setText(f"Replaced {count} occurrence(s). Save to apply to disk.")

    def request_health(self):
        if self.project:
            self.health_requested.emit(self.project)

    def request_run(self):
        if self.project and self.save_all():
            self.run_requested.emit(self.project)

    def request_stop(self):
        if self.project:
            self.stop_requested.emit(self.project)

    def request_console(self):
        if self.project:
            self.console_requested.emit(self.project)

    def set_theme(self, theme: str):
        self.theme = theme
        for tab in self._tabs_by_path.values():
            tab.editor.set_theme(theme)

    def _warn(self, title, message):
        QMessageBox.warning(self, title, message)
