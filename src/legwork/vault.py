"""Where Legwork keeps passwords such as a Gmail app password.

The system keychain is used when there is one (macOS Keychain, Windows Credential Locker, the Linux Secret
Service) through the `keyring` package. Without one, a file readable only by this user in the data folder.
Passwords never go into legwork.db, the settings JSON or the logs."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

SERVICE = "Legwork"
OLDER_SERVICE = "Groundwork"  # keychain name used by earlier test versions


def _system_keyring():
    """The keyring module when a real system keychain backs it, else None."""
    try:
        import keyring  # type: ignore
        from keyring.errors import KeyringError  # noqa: F401  (import check only)
    except Exception:
        return None
    backend = keyring.get_keyring()
    module = type(backend).__module__
    if module.startswith(("keyring.backends.fail", "keyring.backends.null")):
        return None
    return keyring


class Vault:
    """get/set/delete secrets by key. `use_system=False` forces the private file (tests, headless machines)."""

    def __init__(self, data_dir: Path, use_system: bool = True):
        self.file = Path(data_dir) / "secrets.json"
        self._keyring = _system_keyring() if use_system else None

    @property
    def where(self) -> str:
        if self._keyring is None:
            return "a private file in your Legwork data folder"
        backend = type(self._keyring.get_keyring())
        name = f"{backend.__module__}.{backend.__name__}".lower()
        if "macos" in name or "keychain" in name:
            return "your Mac's Keychain"
        if "windows" in name:
            return "Windows Credential Manager"
        return "your system keyring"

    def get(self, key: str) -> str | None:
        if self._keyring is not None:
            try:
                return self._keyring.get_password(SERVICE, key) or self._keyring.get_password(OLDER_SERVICE, key)
            except Exception as e:
                logger.warning("Keychain read failed: %s", e)
                return None
        return self._read_file().get(key)

    def set(self, key: str, value: str) -> None:
        if self._keyring is not None:
            self._keyring.set_password(SERVICE, key, value)
            return
        data = self._read_file()
        data[key] = value
        self._write_file(data)

    def delete(self, key: str) -> None:
        if self._keyring is not None:
            try:
                self._keyring.delete_password(SERVICE, key)
            except Exception:
                pass
            return
        data = self._read_file()
        if data.pop(key, None) is not None:
            self._write_file(data)

    def _read_file(self) -> dict:
        if not self.file.exists():
            return {}
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write_file(self, data: dict) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, self.file)
        os.chmod(self.file, 0o600)
