import json
from pathlib import Path
import shutil
import subprocess

import pytest

from discrat.block_library import new_definition
from discrat.visual_core import compile_workspace


def test_actual_blockly_roundtrips_custom_definition():
    node = shutil.which("node")
    if not node:
        pytest.skip("Developer-only Blockly smoke test requires Node")
    recipe = new_definition("Greeting", "text", "Hello")
    custom = {"type": "discrat_custom_" + recipe["id"], "fields": {"TEXT": "Welcome!"}}
    message = {"type": "discrat_reply", "fields": {"EPHEMERAL": False},
               "inputs": {"MESSAGE": {"block": custom}}}
    command = {"type": "discrat_command", "fields": {"NAME": "greet", "DESCRIPTION": "Greets"},
               "inputs": {"DO": {"block": message}}}
    all_defs = [recipe, new_definition("Logger", "log", "LOG"),
                new_definition("Private Reply", "reply", "prefix ", ephemeral=True),
                new_definition("Joined", "join", " - ")]
    data = {"library": {"schema_version": 1, "blocks": all_defs},
            "workspace": {"blocks": {"languageVersion": 0, "blocks": [command]}}}
    script = Path(__file__).with_name("blockly_custom_contract.cjs")
    result = subprocess.run([node, str(script)], input=json.dumps(data), text=True,
                            capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr
    serialized = json.loads(result.stdout)
    source = compile_workspace(serialized, data["library"])
    assert "Welcome!" in source
    assert "@bot.tree.command(name='greet'" in source
