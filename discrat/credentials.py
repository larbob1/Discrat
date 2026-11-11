"""OS-vault-backed Discord token storage, with a nonpersistent fallback.

No tokens are written to project metadata, app settings, or the SQLite index.
If the operating system secret store is unavailable, tokens are memory-only.
"""
from __future__ import annotations

import re

SERVICE = "Discrat Desktop Discord Tokens"


class TokenVault:
    def __init__(self, backend=None):
        self._memory: dict[str, str] = {}
        self._persistent = None
        if backend is not None:
            self._persistent = backend
        else:
            try:
                import keyring
                candidate = keyring.get_keyring()
                # Only encrypted native OS backends are allowed. Never use a
                # plaintext keyrings.alt or unrecognized third-party backend.
                module = type(candidate).__module__.lower()
                if any(s in module for s in ("keyring.backends.windows", "keyring.backends.secretservice", "keyring.backends.kwallet", "keyring.backends.macos")):
                    self._persistent = candidate
            except Exception:
                pass

    @property
    def persistent_available(self) -> bool:
        return self._persistent is not None

    @staticmethod
    def _check_id(project_id: str) -> None:
        if not re.fullmatch(r"[0-9a-f]{32}", project_id):
            raise ValueError("Invalid project ID.")

    def get(self, project_id: str) -> str | None:
        self._check_id(project_id)
        if project_id in self._memory:
            return self._memory[project_id]
        if self._persistent is not None:
            try:
                return self._persistent.get_password(SERVICE, project_id)
            except Exception:
                pass
        return None

    @staticmethod
    def validate_token(token: str) -> None:
        """Validate input before modifying unrelated environment settings."""
        if not isinstance(token, str) or not token.strip() or token != token.strip() or any(c.isspace() for c in token):
            raise ValueError("Enter a valid, nonempty token with no spaces.")
        if len(token) > 512:
            raise ValueError("Token is too long.")

    def store(self, project_id: str, token: str) -> bool:
        """Return True if saved to the OS vault; False for session-only."""
        self._check_id(project_id)
        self.validate_token(token)
        if self._persistent is not None:
            try:
                self._persistent.set_password(SERVICE, project_id, token)
                self._memory.pop(project_id, None)
                return True
            except Exception:
                pass
        self._memory[project_id] = token
        return False

    def delete(self, project_id: str) -> None:
        self._check_id(project_id)
        if self._persistent is not None:
            try:
                if self._persistent.get_password(SERVICE, project_id) is not None:
                    self._persistent.delete_password(SERVICE, project_id)
            except Exception as exc:
                # Never claim a credential was forgotten when deletion failed.
                raise RuntimeError("Could not remove the token from the system credential store.") from exc
        self._memory.pop(project_id, None)
