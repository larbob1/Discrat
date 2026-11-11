# -*- mode: python ; coding: utf-8 -*-
"""Build with: pyinstaller --clean --noconfirm packaging/Discrat.spec"""
from pathlib import Path
from PyInstaller.building.build_main import Analysis, PYZ, EXE, COLLECT

# SPECPATH is the *directory* containing this .spec file, not the project root.
# The spec lives in packaging/, while desktop_entry.py and discrat/assets live
# in the parent directory. Previous versions accidentally resolved those paths
# beneath packaging/, preventing any PyInstaller bundle from being produced.
spec_dir = Path(SPECPATH).resolve()
root = spec_dir.parent
assert (root / "desktop_entry.py").is_file(), "Missing application entrypoint"
assert (root / "discrat" / "assets" / "visual_editor.html").is_file(), "Missing bundled Blockly HTML"
assets = root / "discrat" / "assets"
icon = root / "packaging" / "discrat.ico"
a = Analysis(
    [str(root / "desktop_entry.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(assets), "discrat/assets")],
    hiddenimports=[
        "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineCore",
        "PySide6.QtWebChannel", "PySide6.QtSvg", "keyring.backends.Windows",
        "keyring.backends.SecretService", "keyring.backends.kwallet",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "pytestqt"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True,
    name="Discrat", debug=False, bootloader_ignore_signals=False,
    strip=False, upx=False, console=False,
    icon=str(icon) if icon.is_file() else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="Discrat")
