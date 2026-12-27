"""Encrypted local CLI session-token persistence.

SQLite stores only SHA-256 token hashes.  The small local session file is also
encrypted so a copied workspace does not disclose a reusable bearer token.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from toonforge.accounts.vault import MasterKeyManager
from toonforge.core.errors import AuthenticationError
from toonforge.storage.atomic import atomic_write_bytes
from toonforge.storage.workspace import Workspace


class SessionStore:
    "Public contract for SessionStore."

    def __init__(self, workspace: Workspace) -> None:
        self.workspace = workspace
        self.master = MasterKeyManager(workspace)
        self.path = workspace.session_path()

    def _key(self) -> bytes:
        return HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"toonforge-cli-session",
            info=b"toonforge-session-v1",
        ).derive(self.master.get())

    def save(self, token: str) -> None:
        "Perform the save operation."
        nonce = os.urandom(12)
        ciphertext = AESGCM(self._key()).encrypt(
            nonce, token.encode("utf-8"), b"toonforge-session-v1"
        )
        envelope = {
            "nonce": base64.urlsafe_b64encode(nonce).decode("ascii"),
            "ciphertext": base64.urlsafe_b64encode(ciphertext).decode("ascii"),
        }
        atomic_write_bytes(self.path, json.dumps(envelope).encode("utf-8"))
        with contextlib.suppress(OSError):
            self.path.chmod(0o600)

    def load(self) -> str:
        "Perform the load operation."
        if not self.path.exists():
            raise AuthenticationError("No saved session")
        try:
            envelope = json.loads(self.path.read_text(encoding="utf-8"))
            nonce = base64.urlsafe_b64decode(envelope["nonce"].encode("ascii"))
            ciphertext = base64.urlsafe_b64decode(envelope["ciphertext"].encode("ascii"))
            return (
                AESGCM(self._key())
                .decrypt(nonce, ciphertext, b"toonforge-session-v1")
                .decode("utf-8")
            )
        except Exception as exc:
            raise AuthenticationError("Saved session is invalid or inaccessible") from exc

    def clear(self) -> None:
        "Perform the clear operation."
        self.path.unlink(missing_ok=True)
