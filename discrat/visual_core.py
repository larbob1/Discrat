"""Qt-independent Blockly workspace, Discord code generation and guarded saves.

Block JSON is treated as untrusted structured input. Only a small allowlist is
compiled; arbitrary Python/JavaScript from a Blockly field is never evaluated.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any

from .projects import Project


WORKSPACE_DIR = ".discrat"
WORKSPACE_FILE = "visual-workspace.json"
MANIFEST_FILE = "visual-manifest.json"
GENERATED_FILE = "visual_bot.py"
MAX_WORKSPACE_BYTES = 1024 * 1024
MAX_BLOCKS = 500
MAX_DEPTH = 65
MAX_TEXT_LENGTH = 2000
MAX_CODE_BYTES = 512 * 1024


class VisualError(Exception):
    """Expected visual editor validation, generation or file conflict error."""


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json_bytes(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _validate_project(project: Project) -> Path:
    if project.missing or not project.path.is_dir() or project.path.is_symlink():
        raise VisualError("The selected project folder is missing or unsafe.")
    return project.path.resolve()


def _visual_dir(project: Project, *, create: bool) -> Path:
    root = _validate_project(project)
    directory = root / WORKSPACE_DIR
    if directory.is_symlink():
        raise VisualError("The visual workspace folder cannot be a symbolic link.")
    if create:
        directory.mkdir(exist_ok=True)
    if directory.exists() and not directory.is_dir():
        raise VisualError("The visual workspace path is not a directory.")
    return directory


def _read_json(path: Path, limit: int) -> dict:
    if path.is_symlink() or not path.is_file():
        raise VisualError(f"Unsupported visual workspace file: {path.name}")
    if path.stat().st_size > limit:
        raise VisualError("The visual workspace is too large to open.")
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise VisualError(f"Could not read {path.name}: {exc}") from exc
    if not isinstance(result, dict):
        raise VisualError("Visual workspace data must be a JSON object.")
    return result


def _atomic_write(path: Path, content: bytes) -> None:
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=path.parent, prefix=".discrat-write-", suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        if path.is_symlink():
            raise VisualError(f"Refusing to replace a symbolic link: {path.name}")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def default_workspace() -> dict:
    """An editable hello command on an otherwise empty canvas."""
    return {
        "blocks": {
            "languageVersion": 0,
            "blocks": [{
                "type": "discrat_command", "x": 70, "y": 65,
                "fields": {"NAME": "hello", "DESCRIPTION": "Say hello"},
                "inputs": {"DO": {"block": {
                    "type": "discrat_reply", "fields": {"EPHEMERAL": "FALSE"},
                    "inputs": {"MESSAGE": {"block": {"type": "text", "fields": {"TEXT": "Hello from Discrat!"}}}},
                }}},
            }],
        }
    }


def load_workspace(project: Project) -> tuple[dict, str | None]:
    directory = _visual_dir(project, create=False)
    path = directory / WORKSPACE_FILE
    if not path.exists() and not path.is_symlink():
        return default_workspace(), None
    raw = path.read_bytes() if path.is_file() and not path.is_symlink() else b""
    if len(raw) > MAX_WORKSPACE_BYTES:
        raise VisualError("The visual workspace exceeds the 1 MiB limit.")
    return _read_json(path, MAX_WORKSPACE_BYTES), _hash(raw)


def save_workspace(project: Project, workspace: dict, expected_hash: str | None) -> str:
    normalized = normalize_workspace(workspace)
    raw = _json_bytes(normalized)
    if len(raw) > MAX_WORKSPACE_BYTES:
        raise VisualError("The visual workspace exceeds the 1 MiB limit.")
    directory = _visual_dir(project, create=True)
    path = directory / WORKSPACE_FILE
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file():
            raise VisualError("The visual workspace file is not a regular file.")
        actual = _hash(path.read_bytes())
        if actual != expected_hash:
            raise VisualError("The block workspace changed on disk. Reopen the project before saving to avoid losing changes.")
    elif expected_hash is not None:
        raise VisualError("The workspace file was deleted outside Discrat. Reopen before saving.")
    _atomic_write(path, raw)
    return _hash(raw)


def _root_blocks(workspace: dict) -> list[dict]:
    if not isinstance(workspace, dict):
        raise VisualError("Workspace must be an object.")
    data = workspace.get("blocks", {})
    if not isinstance(data, dict):
        raise VisualError("Invalid Blockly block collection.")
    blocks = data.get("blocks", [])
    if not isinstance(blocks, list):
        raise VisualError("Invalid Blockly root blocks.")
    return blocks


def normalize_workspace(workspace: dict) -> dict:
    """Validate graph shape and sizes while keeping Blockly's extra metadata intact."""
    serialized = _json_bytes(workspace) if isinstance(workspace, dict) else b""
    if len(serialized) > MAX_WORKSPACE_BYTES:
        raise VisualError("The visual workspace exceeds the 1 MiB limit.")
    roots = _root_blocks(workspace)
    count = 0
    visited = set()

    def descend(block: Any, depth: int) -> None:
        nonlocal count
        if depth > MAX_DEPTH:
            raise VisualError("Visual workspace exceeds the maximum nesting depth.")
        if not isinstance(block, dict) or not isinstance(block.get("type"), str):
            raise VisualError("Block definitions must be objects with a block type.")
        count += 1
        if count > MAX_BLOCKS:
            raise VisualError("Visual workspace contains too many blocks.")
        key = id(block)
        if key in visited:
            raise VisualError("Visual workspace has a repeated block reference.")
        visited.add(key)
        fields = block.get("fields", {})
        if not isinstance(fields, dict):
            raise VisualError("Invalid block fields.")
        for val in fields.values():
            if isinstance(val, str) and len(val) > MAX_TEXT_LENGTH + 100:
                raise VisualError("A block field is too long.")
        inputs = block.get("inputs", {})
        if not isinstance(inputs, dict):
            raise VisualError("Invalid block inputs.")
        if len(inputs) > 30:
            raise VisualError("Too many inputs on a block.")
        for item in inputs.values():
            if not isinstance(item, dict):
                raise VisualError("Invalid block connection.")
            if "block" in item:
                descend(item["block"], depth + 1)
            if "shadow" in item:
                descend(item["shadow"], depth + 1)
        following = block.get("next")
        if following is not None:
            if not isinstance(following, dict) or not isinstance(following.get("block"), dict):
                raise VisualError("Invalid block chain.")
            descend(following["block"], depth + 1)

    for block in roots:
        descend(block, 0)
    return workspace


def _field(block: dict, key: str, fallback: str = "") -> str:
    raw = block.get("fields", {}).get(key, fallback)
    if not isinstance(raw, str):
        raise VisualError(f"A field named {key} must contain text.")
    if len(raw) > MAX_TEXT_LENGTH:
        raise VisualError(f"Text field {key} is too long.")
    return raw


def _connected(block: dict, name: str) -> dict | None:
    connection = block.get("inputs", {}).get(name, {})
    if not connection:
        return None
    return connection.get("block") or connection.get("shadow")


def _expression(block: dict | None, scope: str, customs: dict[str, dict] | None = None) -> str:
    if block is None:
        return repr("")
    customs = customs or {}
    kind = block.get("type")
    if kind == "text":
        return repr(_field(block, "TEXT"))
    if kind == "math_number":
        raw = block.get("fields", {}).get("NUM", 0)
        try:
            number = float(raw)
        except (ValueError, TypeError, OverflowError) as exc:
            raise VisualError("Number blocks must contain a finite number.") from exc
        if not __import__("math").isfinite(number) or abs(number) > 1000000:
            raise VisualError("Number must be finite and not exceed one million.")
        return repr(number)
    if kind == "discrat_username":
        if scope != "command":
            raise VisualError("User Name can only be used inside a slash command.")
        return "str(interaction.user.display_name)"
    if kind == "discrat_member_name":
        if scope != "member_join":
            raise VisualError("Member Name can only be used inside an On Member Join event.")
        return "str(member.display_name)"
    if kind == "discrat_join":
        a = _expression(_connected(block, "A"), scope, customs)
        b = _expression(_connected(block, "B"), scope, customs)
        return f"(str({a}) + str({b}))"
    if kind == "discrat_equals":
        a = _expression(_connected(block, "A"), scope, customs)
        b = _expression(_connected(block, "B"), scope, customs)
        return f"(str({a}) == str({b}))"
    if kind == "discrat_is_admin":
        if scope != "command":
            raise VisualError("Administrator check only works inside slash commands.")
        return "bool(getattr(getattr(interaction.user, 'guild_permissions', None), 'administrator', False))"
    if kind == "logic_boolean":
        val = block.get("fields", {}).get("BOOL", "FALSE")
        if isinstance(val, bool):
            return repr(val)
        if val not in ("TRUE", "FALSE"):
            raise VisualError("Boolean block must be TRUE or FALSE.")
        return "True" if val == "TRUE" else "False"
    custom = customs.get(kind)
    if custom:
        if custom["kind"] == "text":
            return repr(_field(block, "TEXT", custom["text"]))
        if custom["kind"] == "join":
            a = _expression(_connected(block, "A"), scope, customs)
            b = _expression(_connected(block, "B"), scope, customs)
            return f"(str({a}) + {custom['text']!r} + str({b}))"
        raise VisualError(f"Custom action block '{custom['label']}' cannot be used as a value.")
    raise VisualError(f"Unsupported value block: {kind}. Check the library or connected block type.")


def _statement_lines(block: dict | None, scope: str, depth: int = 0,
                     customs: dict[str, dict] | None = None) -> list[str]:
    if block is None:
        return []
    if depth > MAX_DEPTH:
        raise VisualError("Block chain is too deep.")
    customs = customs or {}
    kind = block.get("type")
    if kind == "discrat_log":
        message = _expression(_connected(block, "MESSAGE"), scope, customs)
        this = [f"print({message}, flush=True)"]
    elif kind == "discrat_reply":
        if scope != "command":
            raise VisualError("Reply blocks must be inside a slash command.")
        message = _expression(_connected(block, "MESSAGE"), scope, customs)
        checkbox = block.get("fields", {}).get("EPHEMERAL", False)
        if isinstance(checkbox, bool):
            ephemeral = checkbox
        elif isinstance(checkbox, str) and checkbox.upper() in {"TRUE", "FALSE"}:
            ephemeral = checkbox.upper() == "TRUE"
        else:
            raise VisualError("Invalid private reply option.")
        this = _reply_lines(message, ephemeral)
    elif kind == "discrat_if":
        condition = _expression(_connected(block, "CONDITION"), scope, customs)
        do_lines = _statement_lines(_connected(block, "DO"), scope, depth + 1, customs)
        else_lines = _statement_lines(_connected(block, "ELSE"), scope, depth + 1, customs)
        this = [f"if bool({condition}):", *_indented(do_lines)]
        if else_lines:
            this += ["else:", *_indented(else_lines)]
    elif kind == "discrat_repeat":
        count = _expression(_connected(block, "COUNT"), scope, customs)
        body = _statement_lines(_connected(block, "DO"), scope, depth + 1, customs)
        # Hard cap prevents accidental runaway repetition; no arbitrary Python templates.
        this = [f"for _discrat_loop_{depth} in range(max(0, min(25, int(float({count}))))):", *_indented(body)]
    elif kind == "discrat_welcome_channel":
        if scope != "member_join":
            raise VisualError("Welcome Channel blocks require an On Member Join event.")
        message = _expression(_connected(block, "MESSAGE"), scope, customs)
        this = ["if member.guild.system_channel is not None:",
                f"    await member.guild.system_channel.send(str({message}))"]
    elif kind in customs:
        recipe = customs[kind]
        if recipe["kind"] not in ("reply", "log"):
            raise VisualError(f"Custom value block '{recipe['label']}' cannot be used as an action.")
        message = _expression(_connected(block, "MESSAGE"), scope, customs)
        joined = f"({recipe['text']!r} + str({message}))"
        if recipe["kind"] == "reply":
            if scope != "command":
                raise VisualError("Custom reply blocks must be inside a slash command.")
            this = _reply_lines(joined, recipe["ephemeral"])
        else:
            this = [f"print({joined}, flush=True)"]
    else:
        raise VisualError(f"Unsupported action block: {kind}.")
    next_block = block.get("next", {}).get("block")
    return this + _statement_lines(next_block, scope, depth + 1, customs)


def _reply_lines(message: str, ephemeral: bool) -> list[str]:
    flag = repr(ephemeral)
    return [
        "if interaction.response.is_done():",
        f"    await interaction.followup.send(str({message}), ephemeral={flag})",
        "else:",
        f"    await interaction.response.send_message(str({message}), ephemeral={flag})",
    ]


def _indented(lines: list[str], spaces: int = 4) -> list[str]:
    return [(" " * spaces) + line for line in (lines or ["pass"])]


def compile_workspace(workspace: dict, library: dict | None = None) -> str:
    """Generate a complete discord.py program from a restricted Blockly grammar."""
    normalize_workspace(workspace)
    from .block_library import custom_map  # late import avoids a module cycle
    customs = custom_map(library)
    commands: list[list[str]] = []
    names: set[str] = set()
    ready_lines: list[str] | None = None
    member_join_lines: list[str] | None = None
    roots = _root_blocks(workspace)
    if not roots:
        raise VisualError("Add a slash command or an On Ready event before generating Python.")
    for block in roots:
        kind = block.get("type")
        if kind == "discrat_command":
            name = _field(block, "NAME").strip()
            description = _field(block, "DESCRIPTION").strip()
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", name):
                raise VisualError("Slash command names must start with a lowercase letter and use only a-z, 0-9, _ or - (max 32 characters).")
            if not description or len(description) > 100:
                raise VisualError("Slash command descriptions must be 1–100 characters long.")
            if name in names:
                raise VisualError(f"Two slash commands use /{name}. Rename one of them.")
            names.add(name)
            body = _statement_lines(_connected(block, "DO"), "command", customs=customs)
            function = f"_discrat_command_{len(commands) + 1}"
            commands.append([
                f"@bot.tree.command(name={name!r}, description={description!r})",
                f"async def {function}(interaction: discord.Interaction):",
                *_indented(body),
            ])
        elif kind == "discrat_on_ready":
            if ready_lines is not None:
                raise VisualError("Only one On Ready event is supported in each workspace.")
            ready_lines = _statement_lines(_connected(block, "DO"), "ready", customs=customs)
        elif kind == "discrat_on_member_join":
            if member_join_lines is not None:
                raise VisualError("Only one On Member Join event is supported in each workspace.")
            member_join_lines = _statement_lines(_connected(block, "DO"), "member_join", customs=customs)
        else:
            raise VisualError(f"Unsupported top-level block: {kind}. Use an On Ready, On Member Join or Slash Command block.")
        if block.get("next"):
            raise VisualError("Event and command blocks cannot be chained together; place them separately on the canvas.")

    output = [
        '"""Generated by Discrat Visual Editor v0.8.0. Edit blocks, not this file.',
        'Manual Python projects should use main.py or another separate file.',
        '"""',
        'import os',
        'import discord',
        'from discord import app_commands',
        '',
        '',
        'class DiscratVisualBot(discord.Client):',
        '    def __init__(self):',
        '        intents = discord.Intents.default()',
        *(['        intents.members = True'] if member_join_lines is not None else []),
        '        super().__init__(intents=intents)',
        '        self.tree = app_commands.CommandTree(self)',
        '',
        '    async def setup_hook(self):',
        '        await self.tree.sync()',
        '',
        '',
        'bot = DiscratVisualBot()',
        '',
        '',
        '@bot.event',
        'async def on_ready():',
        '    print(f"Connected as {bot.user}", flush=True)',
        *_indented(ready_lines or []),
    ]
    if member_join_lines is not None:
        output.extend(['', '', '@bot.event', 'async def on_member_join(member: discord.Member):',
                       *_indented(member_join_lines)])
    for command in commands:
        output.extend(['', '', *command])
    output.extend([
        '', '',
        'if __name__ == "__main__":',
        '    token = os.environ.get("DISCORD_TOKEN")',
        '    if not token:',
        '        raise SystemExit("DISCORD_TOKEN has not been configured in Discrat.")',
        '    bot.run(token)',
        '',
    ])
    code = "\n".join(output)
    if len(code.encode("utf-8")) > MAX_CODE_BYTES:
        raise VisualError("Generated Python is unexpectedly large.")
    ast.parse(code, filename=GENERATED_FILE)
    return code


def generate_project_file(project: Project, code: str) -> Path:
    """Write only our owned output, never replace a manually modified file."""
    root = _validate_project(project)
    if not isinstance(code, str) or not code.startswith('"""Generated by Discrat Visual Editor'):
        raise VisualError("Only Discrat-generated source can be written to the generated output file.")
    try:
        ast.parse(code)
    except SyntaxError as exc:
        raise VisualError(f"Generated code is not valid Python: {exc}") from exc
    raw = code.encode("utf-8")
    if len(raw) > MAX_CODE_BYTES:
        raise VisualError("Generated Python exceeds the file limit.")
    folder = _visual_dir(project, create=True)
    manifest_path = folder / MANIFEST_FILE
    target = root / GENERATED_FILE
    old_hash = None
    if manifest_path.exists() or manifest_path.is_symlink():
        manifest = _read_json(manifest_path, 16 * 1024)
        old_hash = manifest.get("generated_sha256")
        if not isinstance(old_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", old_hash):
            raise VisualError("Generated-file manifest is invalid. No existing Python file was overwritten.")
    if target.exists() or target.is_symlink():
        if target.is_symlink() or not target.is_file():
            raise VisualError("Generated output path is not a regular file.")
        if old_hash is None:
            raise VisualError("visual_bot.py already exists but wasn't generated by this editor. Rename it before generating.")
        if _hash(target.read_bytes()) != old_hash:
            raise VisualError("visual_bot.py was edited outside the Visual Editor. Save a copy of your edits or restore the generated version manually.")
    elif old_hash is not None:
        # Deletion is safe. Regeneration can restore our own output file.
        pass
    _atomic_write(target, raw)
    _atomic_write(manifest_path, _json_bytes({"schema_version": 1, "generated_file": GENERATED_FILE, "generated_sha256": _hash(raw)}))
    return target
