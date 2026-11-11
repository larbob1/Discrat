"""Verify the actual bundled Blockly library can round-trip our default blocks."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from discrat.visual_core import compile_workspace, default_workspace


def test_real_blockly_serialization_contract():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is only required for this developer smoke test")
    script = Path(__file__).with_name("blockly_contract.cjs")
    result = subprocess.run(
        [node, str(script)], input=json.dumps(default_workspace()),
        text=True, capture_output=True, timeout=15,
    )
    assert result.returncode == 0, result.stderr
    workspace = json.loads(result.stdout)
    code = compile_workspace(workspace)
    assert "Hello from Discrat!" in code
    assert "@bot.tree.command" in code
