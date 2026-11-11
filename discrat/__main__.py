"""Run with python -m discrat, or as a frozen desktop executable."""
from __future__ import annotations
import sys


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if args == ["--version"]:
        from . import __version__
        if sys.stdout:
            print(f"Discrat Desktop {__version__}")
        return 0
    if args == ["--smoke-gui"]:
        from .smoke_gui import run_smoke
        return run_smoke()
    if args == ["--self-check"]:
        from .self_check import check_install
        ok, messages = check_install()
        if sys.stdout:
            print("\n".join(messages))
        return 0 if ok else 1
    if args:
        if sys.stderr:
            print("Usage: discrat [--version | --self-check | --smoke-gui]", file=sys.stderr)
        return 2

    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QIcon
    from pathlib import Path
    from .window import MainWindow
    app = QApplication(sys.argv)
    app.setApplicationName("Discrat Desktop")
    app.setOrganizationName("Discrat")
    icon = Path(__file__).resolve().parent / "assets" / "discrat.png"
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
