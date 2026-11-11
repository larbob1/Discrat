"""Short, self-terminating GUI smoke test for installed/frozen distributions.

Tests the same *local* Blockly assets and Qt WebChannel handshake used by the
visual editor. This is not a replacement for manual usability testing.
"""
from __future__ import annotations

from pathlib import Path


def run_smoke(*, timeout_ms: int = 20000) -> int:
    from PySide6.QtCore import QObject, QTimer, QUrl, Slot
    from PySide6.QtWebChannel import QWebChannel
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    editor = Path(__file__).resolve().parent / "assets" / "visual_editor.html"
    if not editor.is_file():
        print(f"ERROR: Missing local editor at {editor}")
        return 1

    view = QWebEngineView()
    state = {"finished": False, "code": 1}

    def finish(code: int, message: str) -> None:
        if state["finished"]:
            return
        state["finished"] = True
        state["code"] = code
        print(message, flush=True)
        app.quit()

    class _SmokeBridge(QObject):
        @Slot(str)
        def ready(self, _message):
            view.page().runJavaScript(
                "Boolean(window.Blockly && window.Discrat && "
                "typeof window.Discrat.isReady === 'function' && "
                "window.Discrat.isReady())",
                lambda valid: finish(0, "Qt WebEngine / offline Blockly / WebChannel: OK")
                if valid else finish(1, "ERROR: Blockly editor was not initialized"),
            )

        @Slot(str)
        def changed(self, _serialized):
            pass

        @Slot(str)
        def failed(self, message):
            finish(1, f"ERROR: Blockly editor failed: {message}")

    bridge = _SmokeBridge(view)
    channel = QWebChannel(view.page())
    channel.registerObject("discratBridge", bridge)
    view.page().setWebChannel(channel)
    view.loadFinished.connect(
        lambda success: None if success else finish(1, "ERROR: Local editor HTML did not load"))
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(lambda: finish(1, "ERROR: Blockly initialization timed out"))
    timeout.start(timeout_ms)
    view.resize(900, 600)
    view.show()
    view.load(QUrl.fromLocalFile(str(editor)))
    app.exec()
    view.close()
    return state["code"]
