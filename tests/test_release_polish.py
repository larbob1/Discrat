"""Headless safeguards for polish/release scripts and preferences source contracts."""
from pathlib import Path
import runpy
import re

from discrat import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_release_builder_version_matches_application():
    settings = runpy.run_path(str(ROOT / "scripts" / "build_release.py"), run_name="release_test")
    assert settings["VERSION"] == __version__


def test_appimage_version_is_not_stale():
    text = (ROOT / "scripts" / "build_linux_appimage.sh").read_text(encoding="utf-8")
    assert 'VERSION="$(sed ' in text
    assert 'Discrat-v${VERSION}-linux-x86_64.AppImage' in text


def test_no_hardcoded_previous_release_in_distribution_scripts():
    for file in (ROOT / "scripts" / "build_release.py", ROOT / "scripts" / "build_linux_appimage.sh"):
        assert not re.search(r"Discrat-v0\.9\.0", file.read_text(encoding="utf-8"))
