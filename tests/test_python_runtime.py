"""Release candidate tests: desktop bundles cannot be bot Python interpreters."""
from __future__ import annotations
import os
import sys
from pathlib import Path
import pytest

from discrat.python_runtime import PythonRuntimeError, discover_python, inspect_python
from discrat.projects import ProjectManager
from discrat.runtime import RuntimeManager, RuntimeErrorInfo


def test_current_interpreter_is_supported():
    major, minor, patch = inspect_python(sys.executable)
    assert (major, minor) == sys.version_info[:2]
    assert patch >= 0


def test_unusable_executable_is_rejected(tmp_path):
    with pytest.raises(PythonRuntimeError):
        inspect_python(tmp_path / 'missing-python')
    with pytest.raises(PythonRuntimeError):
        discover_python(configured=str(tmp_path / 'missing-python'))


def test_user_selected_interpreter_overrides_autodiscovery():
    assert Path(discover_python(configured=sys.executable)).resolve() == Path(sys.executable).resolve()


def test_frozen_app_executable_is_not_used_as_bot_python(monkeypatch):
    """Simulate a bundle where there is no installed interpreter on PATH."""
    import discrat.python_runtime as py
    monkeypatch.setattr(py.sys, 'frozen', True, raising=False)
    monkeypatch.setattr(py.sys, 'executable', '/opt/Discrat/Discrat')
    monkeypatch.setattr(py.shutil, 'which', lambda name: None)
    monkeypatch.setattr(py, '_windows_py_launcher', lambda: None)
    monkeypatch.delenv('DISCRAT_BOT_PYTHON', raising=False)
    assert py.discover_python() is None
    monkeypatch.delattr(py.sys, 'frozen', raising=False)


def test_frozen_with_python_installed_finds_it(monkeypatch):
    import discrat.python_runtime as py
    original_executable = sys.executable
    monkeypatch.setattr(py.sys, 'frozen', True, raising=False)
    monkeypatch.setattr(py.sys, 'executable', '/opt/Discrat/Discrat')
    monkeypatch.setattr(py.shutil, 'which', lambda name: original_executable if name == 'python3' else None)
    monkeypatch.setattr(py, '_windows_py_launcher', lambda: None)
    monkeypatch.delenv('DISCRAT_BOT_PYTHON', raising=False)
    assert Path(py.discover_python()).resolve() == Path(original_executable).resolve()
    monkeypatch.delattr(py.sys, 'frozen', raising=False)


def test_runtime_missing_python_is_explained(tmp_path):
    mgr = RuntimeManager(python_executable=str(tmp_path / 'missing-python'))
    project = ProjectManager(tmp_path / 'app', tmp_path / 'bots').create('Missing Python')
    with pytest.raises(RuntimeErrorInfo, match='Settings'):
        mgr.prepare(project)


def test_runtime_can_prepare_with_explicit_python(tmp_path):
    mgr = RuntimeManager(python_executable=sys.executable)
    assert Path(mgr.python_executable).resolve() == Path(sys.executable).resolve()


def test_frozen_linux_does_not_leak_bundled_qt_libraries(monkeypatch):
    import discrat.runtime as runtime
    monkeypatch.setattr(runtime.sys, "frozen", True, raising=False)
    env = {"PATH": "/usr/bin", "LD_LIBRARY_PATH": "/tmp/Discrat/_internal", "LD_LIBRARY_PATH_ORIG": "/opt/native", "_PYI_APPLICATION_HOME_DIR": "/tmp/Discrat"}
    cleaned = runtime._external_process_env(env)
    assert "_PYI_APPLICATION_HOME_DIR" not in cleaned
    assert cleaned["PATH"] == "/usr/bin"
    if os.name == "posix":
        assert cleaned["LD_LIBRARY_PATH"] == "/opt/native"
        assert "LD_LIBRARY_PATH_ORIG" not in cleaned
    assert env["LD_LIBRARY_PATH"] == "/tmp/Discrat/_internal"
    monkeypatch.delattr(runtime.sys, "frozen", raising=False)


def test_source_runtime_preserves_environment():
    import discrat.runtime as runtime
    assert runtime._external_process_env({"MY_SETTING": "unchanged"}) == {"MY_SETTING": "unchanged"}
