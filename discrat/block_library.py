"""Portable, declarative custom Blockly blocks.

Libraries contain *recipes*, never Python/JS source or expressions to evaluate.
The compiler interprets the small allowlisted set of recipes. All project
references are anchored to the original block IDs for portable backups.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from uuid import uuid4

from .projects import Project
from .visual_core import VisualError, _atomic_write, _hash, _json_bytes, _read_json, _visual_dir

LIBRARY_FILE = "block-library.json"
LIBRARY_VERSION = 1
MAX_LIBRARY_BYTES = 128 * 1024
MAX_LIBRARY_BLOCKS = 64
CUSTOM_PREFIX = "discrat_custom_"
KINDS = ("reply", "log", "text", "join")
ID_PATTERN = re.compile(r"[a-f0-9]{12}\Z")


def new_definition(label: str, kind: str, text: str = "", *, ephemeral: bool = False) -> dict:
    definition = {"id": uuid4().hex[:12], "label": label, "kind": kind, "text": text, "ephemeral": ephemeral}
    return validate_definition(definition)


def validate_definition(definition: dict) -> dict:
    if not isinstance(definition, dict):
        raise VisualError("A custom block definition must be an object.")
    identifier = definition.get("id")
    label = definition.get("label")
    kind = definition.get("kind")
    text = definition.get("text", "")
    ephemeral = definition.get("ephemeral", False)
    if not isinstance(identifier, str) or not ID_PATTERN.fullmatch(identifier):
        raise VisualError("Custom block IDs must be 12 lowercase hexadecimal characters.")
    if not isinstance(label, str) or not label.strip() or len(label.strip()) > 55 or any(ord(c) < 32 for c in label):
        raise VisualError("Block labels must be 1–55 printable characters.")
    # Blockly's %n sequences are input placeholders. Never insert them from a library label.
    if re.search(r"%\d", label):
        raise VisualError("Block labels cannot contain Blockly placeholder sequences such as %1.")
    if kind not in KINDS:
        raise VisualError("Unsupported custom block recipe. Choose Reply, Log, Text or Join.")
    if not isinstance(text, str) or len(text) > 500 or any(ord(c) == 0 for c in text):
        raise VisualError("Default text/prefix must be at most 500 characters and contain no NUL bytes.")
    if not isinstance(ephemeral, bool):
        raise VisualError("Private reply setting must be true or false.")
    return {"id": identifier, "label": label.strip(), "kind": kind, "text": text, "ephemeral": ephemeral}


def validate_library(document: dict) -> dict:
    if not isinstance(document, dict) or document.get("schema_version") != LIBRARY_VERSION:
        raise VisualError("Unsupported custom block library version (expected schema_version 1).")
    blocks = document.get("blocks")
    if not isinstance(blocks, list) or len(blocks) > MAX_LIBRARY_BLOCKS:
        raise VisualError("A block library must contain a list of at most 64 blocks.")
    output = []
    seen = set()
    for block in blocks:
        normalized = validate_definition(block)
        if normalized["id"] in seen:
            raise VisualError("Duplicate IDs in custom block library.")
        seen.add(normalized["id"])
        output.append(normalized)
    normalized_document = {"schema_version": LIBRARY_VERSION, "blocks": output}
    if len(_json_bytes(normalized_document)) > MAX_LIBRARY_BYTES:
        raise VisualError("Block library exceeds the 128 KiB size limit.")
    return normalized_document


def empty_library() -> dict:
    return {"schema_version": LIBRARY_VERSION, "blocks": []}


def load_library(project: Project) -> tuple[dict, str | None]:
    path = _visual_dir(project, create=False) / LIBRARY_FILE
    if not path.exists() and not path.is_symlink():
        return empty_library(), None
    if path.is_symlink():
        raise VisualError("Symbolic link libraries are not supported.")
    data = validate_library(_read_json(path, MAX_LIBRARY_BYTES))
    return data, _hash(path.read_bytes())


def save_library(project: Project, document: dict, expected_hash: str | None) -> str:
    document = validate_library(document)
    raw = _json_bytes(document)
    path = _visual_dir(project, create=True) / LIBRARY_FILE
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file():
            raise VisualError("The block library must be a regular file.")
        if _hash(path.read_bytes()) != expected_hash:
            raise VisualError("Block library changed on disk. Reload it before editing to prevent overwriting changes.")
    elif expected_hash is not None:
        raise VisualError("Block library was removed outside Discrat. Reload before editing.")
    _atomic_write(path, raw)
    return _hash(raw)


def import_library(project: Project, source: Path, expected_hash: str | None) -> tuple[dict, str]:
    """Merge, but never replace a same-ID definition with different behavior."""
    source = Path(source)
    if source.is_symlink() or not source.is_file() or source.stat().st_size > MAX_LIBRARY_BYTES:
        raise VisualError("Import must be a regular JSON library of at most 128 KiB.")
    incoming = validate_library(_read_json(source, MAX_LIBRARY_BYTES))
    current, digest = load_library(project)
    if digest != expected_hash:
        raise VisualError("The library changed since it was opened. Reload before importing.")
    existing = {block["id"]: block for block in current["blocks"]}
    for block in incoming["blocks"]:
        found = existing.get(block["id"])
        if found is not None and found != block:
            raise VisualError(f"Block ID collision for '{block['label']}'. No definitions were changed.")
        if found is None:
            current["blocks"].append(block)
            existing[block["id"]] = block
    digest = save_library(project, current, expected_hash)
    return current, digest


def export_library(document: dict, path: Path, project: Project) -> None:
    """A portable JSON export, excluding credentials, project data and Python."""
    raw = _json_bytes(validate_library(document))
    path = Path(path)
    protected = _visual_dir(project, create=False) / LIBRARY_FILE
    if path.resolve() == protected.resolve():
        raise VisualError("Choose a different destination for exported libraries.")
    if path.is_symlink() or not path.parent.is_dir():
        raise VisualError("The export destination must be an ordinary file path.")
    _atomic_write(path, raw)


def custom_map(document: dict | None) -> dict[str, dict]:
    definitions = validate_library(document or empty_library())
    return {CUSTOM_PREFIX + definition["id"]: definition for definition in definitions["blocks"]}
