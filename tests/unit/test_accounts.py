from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from toonforge.accounts.service import (
    AccountService,
    normalize_userid,
    validate_password,
    validate_userid,
)
from toonforge.core.errors import (
    AccountLockedError,
    AlreadyExistsError,
    AuthenticationError,
    SecretVaultError,
    ValidationError,
)
from toonforge.core.models import ProjectPermission, Role
from toonforge.storage.workspace import Workspace


def test_registration_validation_and_argon2(accounts: AccountService) -> None:
    with pytest.raises(ValidationError):
        accounts.register("x", "abcdefghijkl1")
    with pytest.raises(ValidationError):
        accounts.register("valid-user", "short")
    user = accounts.register("Alice_1", "abcdefghijkl1")
    assert user.password_hash != "abcdefghijkl1"
    assert user.password_hash.startswith("$argon2id$")
    assert accounts.login("alice_1", "abcdefghijkl1")
    with pytest.raises(AlreadyExistsError):
        accounts.register("ALICE_1", "abcdefghijkl1")


def test_userid_unicode_normalization() -> None:
    assert normalize_userid("  Älice ") == "älice"
    assert validate_userid("चिंटू") == "चिंटू"
    with pytest.raises(ValidationError):
        validate_userid("../bad")
    with pytest.raises(ValidationError):
        validate_password("onlyletters")


def test_wrong_password_lockout_and_success(accounts: AccountService) -> None:
    accounts.register("alice", "abcdefghijkl1")
    for _ in range(4):
        with pytest.raises(AuthenticationError):
            accounts.login("alice", "wrongpassword1")
    with pytest.raises(AccountLockedError):
        accounts.login("alice", "wrongpassword1")
    with pytest.raises(AccountLockedError):
        accounts.login("alice", "abcdefghijkl1")


def test_session_expiry_revocation_and_password_change(
    accounts: AccountService, workspace: Workspace
) -> None:
    current = [datetime(2026, 1, 1, tzinfo=timezone.utc)]
    service = AccountService(workspace, clock=lambda: current[0], session_days=1)
    user = service.register("alice", "abcdefghijkl1")
    token = service.login("alice", "abcdefghijkl1")
    assert service.whoami(token).id == user.id
    service.logout(token)
    with pytest.raises(AuthenticationError):
        service.whoami(token)
    token = service.create_session(user.id)
    current[0] += timedelta(days=2)
    with pytest.raises(AuthenticationError):
        service.whoami(token)
    current[0] = datetime(2026, 1, 1, tzinfo=timezone.utc)
    token = service.create_session(user.id)
    service.change_password(token, "abcdefghijkl1", "newpassword123")
    with pytest.raises(AuthenticationError):
        service.login("alice", "abcdefghijkl1")
    assert service.login("alice", "newpassword123")


def test_vault_roundtrip_metadata_and_tamper(accounts: AccountService) -> None:
    user = accounts.register("alice", "abcdefghijkl1")
    vault = accounts.vault
    vault.set(user.id, "groq", "123456789abc")
    assert vault.get(user.id, "GROQ") == {"provider": "GROQ", "last4": "9abc"}
    # Full lookup is reserved for the internal provider-use API.
    assert vault.get_secret(user.id, "GROQ") == "123456789abc"
    assert vault.list(user.id) == [{"provider": "GROQ", "last4": "9abc"}]
    assert "123456789abc" not in str(vault.list(user.id))
    path = vault.path(user.id)
    path.write_text('{"nonce":"bad","ciphertext":"bad"}', encoding="utf-8")
    with pytest.raises(SecretVaultError):
        vault.list(user.id)


def test_solo_mode_and_project_roles(accounts: AccountService) -> None:
    solo = accounts.get_or_create_solo_user()
    assert solo.is_solo
    assert accounts.get_or_create_solo_user().id == solo.id
    member = accounts.set_project_member("project", solo.id, Role.OWNER, ProjectPermission.OWNER)
    assert member.role == Role.OWNER
    accounts.require_permission("project", solo.id, ProjectPermission.VIEWER)


def test_cross_user_path_isolation(accounts: AccountService, workspace: Workspace) -> None:
    first = accounts.register("first-user", "abcdefghijkl1")
    second = accounts.register("second-user", "abcdefghijkl1")
    first_file = workspace.resolve_user_path(first.id, "series/note.txt")
    first_file.parent.mkdir(parents=True, exist_ok=True)
    first_file.write_text("private", encoding="utf-8")
    with pytest.raises(ValidationError):
        workspace.resolve_user_path(second.id, "../" + first.id + "/series/note.txt")
    with pytest.raises(ValidationError):
        workspace.resolve_user_path(second.id, "/etc/passwd")
    assert first_file.read_text(encoding="utf-8") == "private"
