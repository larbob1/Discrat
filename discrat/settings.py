"""Persisted Windows/Linux application preferences using QSettings."""
from pathlib import Path
from PySide6.QtCore import QByteArray, QSettings

THEMES = ("Dark", "Light")
LEVELS = ("Beginner", "Intermediate", "Advanced")


class Preferences:
    def __init__(self, store=None):
        self.store = store if store is not None else QSettings("Discrat", "Discrat Desktop")

    @property
    def theme(self):
        value = self.store.value("appearance/theme", "Dark", type=str)
        return value if value in THEMES else "Dark"

    @theme.setter
    def theme(self, value):
        if value not in THEMES:
            raise ValueError(f"Invalid theme: {value}")
        self.store.setValue("appearance/theme", value)
        self.store.sync()

    @property
    def experience(self):
        value = self.store.value("editor/experience", "Beginner", type=str)
        return value if value in LEVELS else "Beginner"

    @experience.setter
    def experience(self, value):
        if value not in LEVELS:
            raise ValueError(f"Invalid experience level: {value}")
        self.store.setValue("editor/experience", value)
        self.store.sync()

    @property
    def projects_root(self):
        value = self.store.value("projects/default_folder", str(Path.home() / "Discrat Projects"), type=str)
        return Path(value).expanduser()

    @projects_root.setter
    def projects_root(self, value):
        if not str(value).strip():
            raise ValueError("Project folder cannot be empty.")
        path = Path(value).expanduser()
        self.store.setValue("projects/default_folder", str(path))
        self.store.sync()

    @property
    def bot_python(self) -> str:
        """Optional interpreter path (blank means auto-detect)."""
        return self.store.value("runtime/bot_python", "", type=str)

    @bot_python.setter
    def bot_python(self, value: str) -> None:
        self.store.setValue("runtime/bot_python", str(value).strip())
        self.store.sync()

    @property
    def sidebar_collapsed(self) -> bool:
        return self.store.value("workspace/sidebar_collapsed", False, type=bool)

    @sidebar_collapsed.setter
    def sidebar_collapsed(self, value: bool) -> None:
        self.store.setValue("workspace/sidebar_collapsed", bool(value))
        self.store.sync()

    def load_layout(self, name: str) -> QByteArray:
        """Load Qt layout state; ignore malformed preferences instead of crashing."""
        if name not in ("window", "projects", "editor", "runtime", "visual"):
            raise ValueError("Unknown layout component")
        value = self.store.value(f"workspace/layout/{name}", QByteArray())
        return value if isinstance(value, QByteArray) else QByteArray()

    def save_layout(self, name: str, state: QByteArray) -> None:
        if name not in ("window", "projects", "editor", "runtime", "visual"):
            raise ValueError("Unknown layout component")
        if not isinstance(state, QByteArray):
            raise TypeError("Layout state must be a QByteArray")
        self.store.setValue(f"workspace/layout/{name}", state)
        self.store.sync()

    def reset_layout(self) -> None:
        for name in ("window", "projects", "editor", "runtime", "visual"):
            self.store.remove(f"workspace/layout/{name}")
        self.store.setValue("workspace/sidebar_collapsed", False)
        self.store.sync()
