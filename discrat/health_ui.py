"""Project-wide, non-executing diagnostics dialog for the local desktop app."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from .project_health import check_project, Issue
from .projects import Project


class ProjectHealthDialog(QDialog):
    open_file_requested = Signal(str, int, int)

    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.project = project
        self.setWindowTitle(f"Project Health — {project.name}")
        self.resize(900, 490)
        root = QVBoxLayout(self)
        heading = QLabel(f"Project Health · {project.name}")
        heading.setObjectName("subheading")
        root.addWidget(heading)
        self.summary = QLabel()
        root.addWidget(self.summary)
        help_text = QLabel("Checks saved Python files, the configured entry point, and saved visual blocks. "
                           "Unsaved editor changes are not included; Python code is never executed.")
        help_text.setWordWrap(True)
        help_text.setObjectName("muted")
        root.addWidget(help_text)
        self.results = QTreeWidget()
        self.results.setHeaderLabels(["Severity", "File", "Line", "Finding"])
        self.results.setRootIsDecorated(False)
        self.results.setAlternatingRowColors(True)
        self.results.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        self.results.header().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.results.itemDoubleClicked.connect(lambda *_: self._open_file())
        root.addWidget(self.results, 1)
        footer = QHBoxLayout()
        refresh = QPushButton("Refresh Checks")
        refresh.clicked.connect(self.refresh)
        self.open_button = QPushButton("Open File in Python Editor")
        self.open_button.clicked.connect(self._open_file)
        self.results.currentItemChanged.connect(lambda *_: self._update_open())
        footer.addWidget(refresh)
        footer.addWidget(self.open_button)
        footer.addStretch()
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        root.addLayout(footer)
        self.refresh()

    def refresh(self):
        self.results.clear()
        report = check_project(self.project)
        self.summary.setText(f"{report.files_checked} Python file(s) checked   ·   "
                             f"{report.errors} error(s)   ·   {report.warnings} warning(s)")
        if not report.issues:
            self.results.addTopLevelItem(QTreeWidgetItem(["OK", "", "", "No issues found in saved files."]))
        for issue in report.issues:
            item = QTreeWidgetItem([
                issue.severity.upper(), issue.path, str(issue.line) if issue.line else "", issue.message,
            ])
            item.setData(0, Qt.ItemDataRole.UserRole, issue)
            self.results.addTopLevelItem(item)
        self._update_open()

    def _update_open(self):
        item = self.results.currentItem()
        issue = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        self.open_button.setEnabled(bool(isinstance(issue, Issue) and issue.path.endswith(".py")))

    def _open_file(self):
        item = self.results.currentItem()
        issue = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if isinstance(issue, Issue) and issue.path.endswith(".py"):
            self.accept()
            self.open_file_requested.emit(issue.path, max(1, issue.line), max(1, issue.column))
