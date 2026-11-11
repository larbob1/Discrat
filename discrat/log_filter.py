"""Filtering of already-redacted bot log lines; no UI or filesystem dependencies."""
from __future__ import annotations
import re

ERROR_MARKERS = ("traceback", "error:", "exception:", "exited with code 1", "exited with code 2", "failed", "crashed")


def filtered_logs(lines: list[str], search: str = "", errors_only: bool = False) -> list[str]:
    phrase = search.strip().casefold()
    output = []
    for line in lines:
        folded = line.casefold()
        if phrase and phrase not in folded:
            continue
        if errors_only and not (any(marker in folded for marker in ERROR_MARKERS)
                                or re.search(r"exited with code -?[1-9]\d*\b", folded)):
            continue
        output.append(line)
    return output
