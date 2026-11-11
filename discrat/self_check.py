"""Non-destructive installation verification for source and packaged builds."""
from __future__ import annotations

from pathlib import Path

from . import __version__
from .python_runtime import discover_python

REQUIRED_ASSETS = (
    "visual_editor.html", "visual_editor.js", "discrat.png", "blockly/blockly_compressed.js",
    "blockly/blocks_compressed.js", "blockly/python_compressed.js",
    "blockly/en.js", "blockly/LICENSE", "blockly/media/sprites.svg",
)


def check_install(asset_root: Path | None = None, *, check_qt: bool = True) -> tuple[bool, list[str]]:
    root = Path(asset_root) if asset_root is not None else Path(__file__).resolve().parent / "assets"
    messages = [f"Discrat Desktop {__version__}"]
    errors = []
    for name in REQUIRED_ASSETS:
        file = root / name
        if not file.is_file() or file.stat().st_size == 0:
            errors.append(f"Missing required asset: {name}")
    if check_qt:
        try:
            from PySide6.QtWidgets import QApplication  # noqa: F401
            from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
            from PySide6.QtWebChannel import QWebChannel  # noqa: F401
        except (ImportError, OSError) as exc:
            errors.append(f"Qt Widgets/WebEngine dependencies unavailable: {type(exc).__name__}: {exc}")
    messages.extend(f"ERROR: {error}" for error in errors)
    if not errors:
        messages.append("Required local Blockly assets and Qt imports: OK" if check_qt else "Required Blockly assets: OK")
    interpreter = discover_python()
    messages.append(f"Bot Python interpreter: {interpreter}" if interpreter else
                    "NOTICE: No supported Python 3.12–3.14 found for creating NEW bot environments.")
    return not errors, messages
