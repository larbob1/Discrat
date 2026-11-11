"""Release packaging tests run without PySide6 or a real PyInstaller install."""
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch
import runpy
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_pyinstaller_spec_uses_project_root_not_packaging_directory():
    # Execute the actual spec with stub PyInstaller classes to catch wrong
    # SPECPATH handling without needing to run a heavyweight frozen build.
    stub = ModuleType("PyInstaller.building.build_main")
    stub.Analysis = Mock(return_value=SimpleNamespace(pure=[], scripts=[], binaries=[], datas=[]))
    stub.PYZ = Mock(return_value=object())
    stub.EXE = Mock(return_value=object())
    stub.COLLECT = Mock(return_value=object())
    parent = ModuleType("PyInstaller")
    building = ModuleType("PyInstaller.building")
    with patch.dict(sys.modules, {
        "PyInstaller": parent,
        "PyInstaller.building": building,
        "PyInstaller.building.build_main": stub,
    }):
        spec = runpy.run_path(
            str(ROOT / "packaging" / "Discrat.spec"),
            init_globals={"SPECPATH": str(ROOT / "packaging")},
        )
    assert spec["root"] == ROOT
    args, kwargs = stub.Analysis.call_args
    assert args[0] == [str(ROOT / "desktop_entry.py")]
    assert kwargs["pathex"] == [str(ROOT)]
    assert kwargs["datas"] == [(str(ROOT / "discrat" / "assets"), "discrat/assets")]
    assert kwargs["hiddenimports"]


def test_build_release_preflight_does_not_require_pyinstaller():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_release.py"), "--check"],
        check=False, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "checked" in result.stdout


def test_version_and_preflight_match():
    from discrat import __version__
    namespace = runpy.run_path(str(ROOT / "scripts" / "build_release.py"), run_name="test")
    assert namespace["VERSION"] == __version__
    checked = namespace["preflight"]()
    assert len(checked) >= 8
    assert all(file.is_file() for file in checked)


def test_smoke_cli_and_ci_have_both_platform_jobs():
    source = (ROOT / "discrat" / "__main__.py").read_text()
    workflow = (ROOT / ".github/workflows/build.yml").read_text()
    assert 'args == ["--smoke-gui"]' in source
    assert "ubuntu-24.04, windows-2022" in workflow
    assert "xvfb-run -a ./dist/Discrat/Discrat --smoke-gui" in workflow
    assert ".\\dist\\Discrat\\Discrat.exe --smoke-gui" in workflow
