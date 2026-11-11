from pathlib import Path
from discrat.self_check import check_install, REQUIRED_ASSETS
from discrat.__main__ import main
from discrat import __version__


def test_version_cli(capsys):
    assert main(['--version']) == 0
    assert __version__ in capsys.readouterr().out


def test_local_assets_present():
    ok, msgs = check_install(check_qt=False)
    assert ok, msgs


def test_missing_asset_fails(tmp_path):
    root = tmp_path / 'assets'
    root.mkdir()
    ok, messages = check_install(root, check_qt=False)
    assert not ok
    assert any('Missing required asset' in line for line in messages)
    assert len([line for line in messages if 'Missing required asset' in line]) == len(REQUIRED_ASSETS)


def test_no_unexpected_runtime_files_in_repo():
    base = Path(__file__).resolve().parents[1]
    assert not (base / 'data').exists()
    assert not (base / '.env').exists()
    assert (base / 'packaging/Discrat.spec').is_file()
    assert (base / 'scripts/build_release.py').is_file()
    assert (base / 'discrat/assets/discrat.png').is_file()
