"""Per-user authenticated encryption for provider API keys."""

from __future__ import annotations

import base64
import contextlib
import json
import os
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from toonforge.core.errors import SecretVaultError
from toonforge.storage.atomic import atomic_write_bytes
from toonforge.storage.workspace import Workspace


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value.encode("ascii"))


class MasterKeyManager:
    """Load or create the workspace master key with restrictive permissions."""

    def __init__(self, workspace: Workspace, environ: dict[str, str] | None = None) -> None:
        self.workspace = workspace
        self.environ = os.environ if environ is None else environ

    def get(self) -> bytes:
        "Perform the get operation."
        configured = self.environ.get("TOONFORGE_MASTER_KEY")
        if configured:
            try:
                key = base64.b64decode(configured, validate=True)
            except Exception as exc:
                raise SecretVaultError("TOONFORGE_MASTER_KEY must be base64") from exc
            if len(key) != 32:
                raise SecretVaultError("TOONFORGE_MASTER_KEY must decode to 32 bytes")
            return key
        path = self.workspace.master_key_path()
        if path.exists():
            key = path.read_bytes()
            if len(key) != 32:
                raise SecretVaultError("Workspace master key is corrupt")
            return key
        self.workspace.root.mkdir(parents=True, exist_ok=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        key = os.urandom(32)
        atomic_write_bytes(path, key)
        with contextlib.suppress(OSError):
            path.chmod(0o600)
        return key


class SecretVault:
    """AES-GCM vault with one derived key per user.

    The master key is independent of a user's password, so changing a password
    does not make existing provider keys unusable.  The master key is never
    copied into a user directory or a series bundle.
    """

    def __init__(
        self, workspace: Workspace, master_key_manager: MasterKeyManager | None = None
    ) -> None:
        self.workspace = workspace
        self.master_keys = master_key_manager or MasterKeyManager(workspace)

    def _key(self, user_id: str) -> bytes:
        return HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=user_id.encode("utf-8"),
            info=b"toonforge-user-vault-v1",
        ).derive(self.master_keys.get())

    def path(self, user_id: str) -> Path:
        "Perform the path operation."
        return self.workspace.ensure_user_dir(user_id) / "secrets.enc"

    def _read(self, user_id: str) -> dict[str, dict[str, str]]:
        path = self.path(user_id)
        if not path.exists():
            return {}
        try:
            envelope = json.loads(path.read_text(encoding="utf-8"))
            plaintext = AESGCM(self._key(user_id)).decrypt(
                _b64decode(envelope["nonce"]),
                _b64decode(envelope["ciphertext"]),
                b"toonforge-vault-v1",
            )
            value = json.loads(plaintext.decode("utf-8"))
            if not isinstance(value, dict):
                raise ValueError("vault root is not an object")
            return value
        except (InvalidTag, KeyError, ValueError, json.JSONDecodeError) as exc:
            raise SecretVaultError("Vault is tampered, corrupt, or inaccessible") from exc

    def _write(self, user_id: str, values: dict[str, dict[str, str]]) -> None:
        nonce = os.urandom(12)
        plaintext = json.dumps(values, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ciphertext = AESGCM(self._key(user_id)).encrypt(nonce, plaintext, b"toonforge-vault-v1")
        envelope = {"nonce": _b64encode(nonce), "ciphertext": _b64encode(ciphertext)}
        path = self.path(user_id)
        atomic_write_bytes(path, json.dumps(envelope).encode("utf-8"))
        with contextlib.suppress(OSError):
            path.chmod(0o600)

    def set(self, user_id: str, provider: str, secret: str) -> None:
        """Store a non-empty secret; the value is never returned by list APIs."""
        if not provider.strip() or not secret:
            raise SecretVaultError("Provider and secret must be non-empty")
        values = self._read(user_id)
        values[provider.upper()] = {"value": secret, "last4": secret[-4:]}
        self._write(user_id, values)

    def get(self, user_id: str, provider: str) -> dict[str, str] | None:
        """Return masked metadata only; never return a full provider secret."""
        record = self._read(user_id).get(provider.upper())
        if record is None:
            return None
        return {"provider": provider.upper(), "last4": record.get("last4", "")}

    def get_secret(self, user_id: str, provider: str) -> str | None:
        """Internal provider-use lookup; callers must never expose the result."""
        record = self._read(user_id).get(provider.upper())
        return record["value"] if record else None

    def list(self, user_id: str) -> list[dict[str, str]]:
        """Return metadata only, including at most the last four characters."""
        return [
            {"provider": provider, "last4": record.get("last4", "")}
            for provider, record in sorted(self._read(user_id).items())
        ]

    def remove(self, user_id: str, provider: str) -> bool:
        "Perform the remove operation."
        values = self._read(user_id)
        existed = values.pop(provider.upper(), None) is not None
        if existed:
            self._write(user_id, values)
        return existed
