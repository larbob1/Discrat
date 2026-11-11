"""Deterministic-ish platform-native PyInstaller bundle + checksums.

Run this script ON each target OS. Cross-compiling Qt/WebEngine isn't supported.
"""
from __future__ import annotations

import hashlib
import argparse
import re
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
# Source of truth for release naming is the installed application version.
version_match = re.search(r'^__version__\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"',
                          (ROOT / "discrat" / "__init__.py").read_text(encoding="utf-8"), re.M)
if version_match is None:
    raise RuntimeError("Unable to read Discrat release version")
VERSION = version_match.group(1)


REQUIRED_RESOURCES = (
    "discrat/assets/visual_editor.html",
    "discrat/assets/visual_editor.js",
    "discrat/assets/blockly/blockly_compressed.js",
    "discrat/assets/blockly/blocks_compressed.js",
    "discrat/assets/blockly/en.js",
    "discrat/assets/blockly/media/sprites.svg",
)


def preflight() -> list[Path]:
    """Validate release inputs without importing PyInstaller or requiring Qt."""
    files = [ROOT / "desktop_entry.py", ROOT / "packaging" / "Discrat.spec"]
    files.extend(ROOT / relative for relative in REQUIRED_RESOURCES)
    missing = [path for path in files if not path.is_file() or path.stat().st_size == 0]
    if missing:
        raise RuntimeError("Missing release input(s): " + ", ".join(str(x) for x in missing))
    return files


def _build() -> Path:
    preflight()
    subprocess.run([sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", 
                    str(ROOT / "packaging" / "Discrat.spec")], cwd=ROOT, check=True)
    bundle = ROOT / "dist" / "Discrat"
    program = bundle / ("Discrat.exe" if os.name == "nt" else "Discrat")
    asset = bundle / "_internal" / "discrat" / "assets" / "visual_editor.html"
    if not program.is_file() or not asset.is_file():
        raise RuntimeError("PyInstaller bundle missing executable or local visual-editor resources")
    return bundle


def package(bundle: Path) -> Path:
    release = ROOT / "release"
    release.mkdir(exist_ok=True)
    suffix = "windows-x64.zip" if os.name == "nt" else "linux-x86_64.tar.gz"
    target = release / f"Discrat-v{VERSION}-{suffix}"
    if os.name == "nt":
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for path in sorted(bundle.rglob("*")):
                if path.is_file():
                    zf.write(path, path.relative_to(bundle.parent))
    else:
        with tarfile.open(target, "w:gz") as tf:
            tf.add(bundle, arcname=bundle.name)
    with target.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    (release / "SHA256SUMS.txt").write_text(f"{digest}  {target.name}\n", encoding="utf-8")
    print(f"Built: {target}\nSHA-256: {digest}")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build native Discrat desktop release for this OS")
    parser.add_argument("--check", action="store_true", help="Check build inputs without packaging")
    opts = parser.parse_args()
    if opts.check:
        checked = preflight()
        print(f"Discrat v{VERSION}: checked {len(checked)} build inputs: OK")
    else:
        package(_build())
