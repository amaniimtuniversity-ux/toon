"""Account, authentication, session, and authorization use cases."""

from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import tempfile
import unicodedata
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from toonforge.accounts.database import Database
from toonforge.accounts.secret_sources import SecretSource, build_secret_source_chain
from toonforge.accounts.storage import AccountStorage
from toonforge.accounts.vault import SecretVault
from toonforge.core.errors import (
    AccountLockedError,
    AlreadyExistsError,
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ValidationError,
)
from toonforge.core.ids import new_id, new_uuid
from toonforge.core.models import ProjectMember, ProjectPermission, Role, Session, User
from toonforge.storage.workspace import Workspace

Clock = Callable[[], datetime]


def utcnow() -> datetime:
    "Perform the utcnow operation."
    return datetime.now(timezone.utc)


def normalize_userid(value: str) -> str:
    "Perform the normalize userid operation."
    return unicodedata.normalize("NFKC", value).casefold().strip()


def validate_userid(userid: str) -> str:
    "Perform the validate userid operation."
    normalized = normalize_userid(userid)
    if not 3 <= len(normalized) <= 32:
        raise ValidationError("Userid must contain 3-32 characters")
    if any(unicodedata.category(char).startswith("C") for char in normalized):
        raise ValidationError("Userid contains unsupported control characters")
    if any(char in normalized for char in "/\\\x00") or any(char.isspace() for char in normalized):
        raise ValidationError("Userid cannot contain spaces or path separators")
    if not normalized[0].isalnum() and normalized[0] != "_":
        raise ValidationError("Userid must start with a letter or number")
    for char in normalized:
        category = unicodedata.category(char)
        if not (char.isalnum() or char in "_.-" or category.startswith("M")):
            raise ValidationError("Userid may contain Unicode letters, marks, numbers, _, ., and -")
    return normalized


def validate_password(password: str) -> None:
    "Perform the validate password operation."
    if len(password) < 12:
        raise ValidationError("Password must contain at least 12 characters")
    if len(password) > 1024:
        raise ValidationError("Password is too long")
    if not any(char.isalpha() for char in password) or not any(char.isdigit() for char in password):
        raise ValidationError("Password must contain letters and numbers")


def hash_token(token: str) -> str:
    "Perform the hash token operation."
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AccountService:
    """Framework-neutral account service backed by SQLite and the workspace."""

    def __init__(
        self,
        workspace: Workspace,
        *,
        clock: Clock = utcnow,
        session_days: int = 7,
        max_failures: int = 5,
        lockout_minutes: int = 15,
        storage: AccountStorage | None = None,
        secret_sources: SecretSource | None = None,
    ) -> None:
        self.workspace = workspace.ensure()
        self.db: AccountStorage = (
            storage if storage is not None else Database(workspace.accounts_db())
        )
        self.storage = self.db
        self.clock = clock
        self.session_days = session_days
        self.max_failures = max_failures
        self.lockout_minutes = lockout_minutes
        self.hasher = PasswordHasher()
        # A real Argon2 hash makes unknown-user verification do similar work.
        self._dummy_hash = self.hasher.hash(secrets.token_urlsafe(32))
        self.vault = SecretVault(workspace)
        self.secret_sources = secret_sources or build_secret_source_chain()

    def provider_secret(self, user_id: str, provider: str) -> str | None:
        """Resolve an internal provider credential without exposing it to callers."""
        value = self.vault.get_secret(user_id, provider)
        return value if value is not None else self.secret_sources.get(provider)

    def _user_from_row(self, row: sqlite3.Row) -> User:
        # sqlite3.Row supports mapping access; keeping this conversion in one
        # place makes the persistence schema independent of the domain model.
        data = dict(row)
        for key in ("created_at", "updated_at", "locked_until"):
            if data.get(key):
                data[key] = datetime.fromisoformat(data[key])
        data["is_solo"] = bool(data["is_solo"])
        data["disabled"] = bool(data["disabled"])
        return User.model_validate(data)

    def _get_user_by_id(self, user_id: str) -> User | None:
        rows = self.db.query("SELECT * FROM users WHERE id = ?", (user_id,))
        return self._user_from_row(rows[0]) if rows else None

    def _get_user_by_name(self, userid: str) -> User | None:
        rows = self.db.query(
            "SELECT * FROM users WHERE userid_normalized = ?", (normalize_userid(userid),)
        )
        return self._user_from_row(rows[0]) if rows else None

    def register(self, userid: str, password: str) -> User:
        "Perform the register operation."
        normalized = validate_userid(userid)
        validate_password(password)
        if self._get_user_by_name(normalized):
            raise AlreadyExistsError("Userid is already registered")
        user = User(
            id=new_uuid(),
            userid_normalized=normalized,
            userid_display=userid.strip(),
            password_hash=self.hasher.hash(password),
        )
        self.workspace.ensure_user_dir(user.id)
        self.db.execute(
            """INSERT INTO users
            (id, userid_normalized, userid_display, password_hash, is_solo, disabled,
             failed_login_count, locked_until, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                user.id,
                user.userid_normalized,
                user.userid_display,
                user.password_hash,
                int(user.is_solo),
                int(user.disabled),
                user.failed_login_count,
                user.locked_until.isoformat() if user.locked_until else None,
                user.created_at.isoformat(),
                user.updated_at.isoformat(),
            ),
        )
        return user

    def get_or_create_solo_user(self) -> User:
        """Return the implicit local user through the same user data model."""
        existing = self._get_user_by_name("local-user")
        if existing:
            return existing
        random_password = secrets.token_urlsafe(48) + "1a"
        self.register("local-user", random_password)
        return self._mark_solo("local-user")

    def _mark_solo(self, userid: str) -> User:
        user = self._get_user_by_name(userid)
        if not user:
            raise NotFoundError("Solo user not found")
        self.db.execute(
            "UPDATE users SET is_solo = 1, password_hash = ? WHERE id = ?",
            (user.password_hash, user.id),
        )
        return self._get_user_by_id(user.id) or user

    def verify_password(self, user: User, password: str) -> bool:
        "Perform the verify password operation."
        try:
            return self.hasher.verify(user.password_hash, password)
        except VerifyMismatchError:
            return False
        except Exception:
            return False

    def login(self, userid: str, password: str) -> str:
        """Verify credentials and return a raw session token exactly once."""
        normalized = validate_userid(userid)
        user = self._get_user_by_name(normalized)
        now = self.clock()
        if user is None:
            self.verify_password(
                User(
                    id=new_uuid(),
                    userid_normalized=normalized,
                    userid_display=userid,
                    password_hash=self._dummy_hash,
                ),
                password,
            )
            raise AuthenticationError("Invalid userid or password")
        if user.disabled:
            raise AuthenticationError("Account is disabled")
        if user.locked_until and user.locked_until > now:
            raise AccountLockedError("Account is temporarily locked; try again later")
        if not self.verify_password(user, password):
            failures = user.failed_login_count + 1
            locked_until = (
                now + timedelta(minutes=self.lockout_minutes)
                if failures >= self.max_failures
                else None
            )
            self.db.execute(
                "UPDATE users SET failed_login_count = ?, locked_until = ?, updated_at = ? WHERE id = ?",
                (
                    failures,
                    locked_until.isoformat() if locked_until else None,
                    now.isoformat(),
                    user.id,
                ),
            )
            if locked_until:
                raise AccountLockedError("Too many failed logins; account locked")
            raise AuthenticationError("Invalid userid or password")
        self.db.execute(
            "UPDATE users SET failed_login_count = 0, locked_until = NULL, updated_at = ? WHERE id = ?",
            (now.isoformat(), user.id),
        )
        return self.create_session(user.id)

    def create_session(self, user_id: str) -> str:
        "Persist the session operation."
        if not self._get_user_by_id(user_id):
            raise NotFoundError("User not found")
        token = secrets.token_urlsafe(32)
        now = self.clock()
        session = Session(
            id=new_id("session"),
            user_id=user_id,
            token_hash=hash_token(token),
            expires_at=now + timedelta(days=self.session_days),
            created_at=now,
        )
        self.db.execute(
            """INSERT INTO sessions
            (id, user_id, token_hash, expires_at, created_at, last_seen_at, revoked_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                session.id,
                session.user_id,
                session.token_hash,
                session.expires_at.isoformat(),
                session.created_at.isoformat(),
                None,
                None,
            ),
        )
        return token

    def get_session(self, token: str) -> Session:
        "Return session."
        rows = self.db.query("SELECT * FROM sessions WHERE token_hash = ?", (hash_token(token),))
        if not rows:
            raise AuthenticationError("Invalid or expired session")
        row = rows[0]
        expires = datetime.fromisoformat(row["expires_at"])
        revoked = row["revoked_at"]
        if revoked or expires <= self.clock():
            raise AuthenticationError("Invalid or expired session")
        self.db.execute(
            "UPDATE sessions SET last_seen_at = ? WHERE id = ?",
            (self.clock().isoformat(), row["id"]),
        )
        return Session(
            id=row["id"],
            user_id=row["user_id"],
            token_hash=row["token_hash"],
            expires_at=expires,
            created_at=datetime.fromisoformat(row["created_at"]),
            last_seen_at=self.clock(),
            revoked_at=None,
        )

    def whoami(self, token: str) -> User:
        "Perform the whoami operation."
        session = self.get_session(token)
        user = self._get_user_by_id(session.user_id)
        if not user or user.disabled:
            raise AuthenticationError("Account is unavailable")
        return user

    def logout(self, token: str) -> None:
        "Perform the logout operation."
        self.db.execute(
            "UPDATE sessions SET revoked_at = ? WHERE token_hash = ?",
            (self.clock().isoformat(), hash_token(token)),
        )

    def change_password(self, token: str, old_password: str, new_password: str) -> None:
        "Perform the change password operation."
        user = self.whoami(token)
        if not self.verify_password(user, old_password):
            raise AuthenticationError("Current password is incorrect")
        validate_password(new_password)
        self.db.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
            (self.hasher.hash(new_password), self.clock().isoformat(), user.id),
        )
        # Revoke other sessions, retaining the session used for this change.
        self.db.execute(
            "UPDATE sessions SET revoked_at = ? WHERE user_id = ? AND token_hash != ?",
            (self.clock().isoformat(), user.id, hash_token(token)),
        )

    def revoke_all_sessions(self, user_id: str) -> None:
        "Perform the revoke all sessions operation."
        self.db.execute(
            "UPDATE sessions SET revoked_at = ? WHERE user_id = ?",
            (self.clock().isoformat(), user_id),
        )

    def set_project_member(
        self, project_id: str, user_id: str, role: Role, permission: ProjectPermission
    ) -> ProjectMember:
        "Perform the set project member operation."
        if not self._get_user_by_id(user_id):
            raise NotFoundError("User not found")
        member = ProjectMember(
            project_id=project_id, user_id=user_id, role=role, permission=permission
        )
        self.db.execute(
            """INSERT INTO project_members (project_id, user_id, role, permission, created_at)
            VALUES (?, ?, ?, ?, ?) ON CONFLICT(project_id, user_id) DO UPDATE SET
            role=excluded.role, permission=excluded.permission""",
            (project_id, user_id, role.value, permission.value, member.created_at.isoformat()),
        )
        return member

    def get_project_member(self, project_id: str, user_id: str) -> ProjectMember | None:
        "Return project member."
        rows = self.db.query(
            "SELECT * FROM project_members WHERE project_id=? AND user_id=?", (project_id, user_id)
        )
        if not rows:
            return None
        row = rows[0]
        return ProjectMember(
            project_id=row["project_id"],
            user_id=row["user_id"],
            role=Role(row["role"]),
            permission=ProjectPermission(row["permission"]),
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def require_permission(
        self, project_id: str, user_id: str, permission: ProjectPermission
    ) -> None:
        "Perform the require permission operation."
        member = self.get_project_member(project_id, user_id)
        if not member:
            raise AuthorizationError("Project membership required")
        rank = {
            ProjectPermission.VIEWER: 0,
            ProjectPermission.EDITOR: 1,
            ProjectPermission.OWNER: 2,
        }
        if rank[member.permission] < rank[permission]:
            raise AuthorizationError("Insufficient project permission")

    def delete_user(self, token: str, export_path: Path | None = None) -> None:
        """Delete an account and optionally export a ZIP without secrets/hashes."""
        user = self.whoami(token)
        if export_path:
            import json
            import zipfile

            export_path.parent.mkdir(parents=True, exist_ok=True)
            user_dir = self.workspace.user_dir(user.id)
            with tempfile.NamedTemporaryFile(
                dir=export_path.parent, prefix=f".{export_path.name}.", delete=False
            ) as temporary:
                temporary_path = Path(temporary.name)
            try:
                with zipfile.ZipFile(
                    temporary_path, "w", compression=zipfile.ZIP_DEFLATED
                ) as archive:
                    archive.writestr(
                        "account.json",
                        json.dumps(
                            {
                                "userid": user.userid_display,
                                "created_at": user.created_at.isoformat(),
                                "note": "Provider secrets, password hashes, and session tokens are excluded",
                            },
                            ensure_ascii=False,
                            indent=2,
                        ),
                    )
                    if user_dir.exists():
                        for path in sorted(user_dir.rglob("*")):
                            if path.is_symlink():
                                raise ValidationError("Account export cannot contain symlinks")
                            if path.is_file() and path.name != "secrets.enc":
                                archive.write(path, path.relative_to(user_dir).as_posix())
                os.replace(temporary_path, export_path)
            finally:
                temporary_path.unlink(missing_ok=True)
        self.revoke_all_sessions(user.id)
        self.db.execute("DELETE FROM users WHERE id = ?", (user.id,))
        user_dir = self.workspace.user_dir(user.id)
        if user_dir.exists():
            import shutil

            shutil.rmtree(user_dir)
