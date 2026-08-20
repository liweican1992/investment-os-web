#!/usr/bin/env python3
"""Firebase-backed authentication and per-user isolation for Investment OS.

The module is intentionally optional: when no Firebase service account is
configured the server keeps its original single-user behaviour, so local
development and the existing test-suite stay untouched.  Once a credential file
is supplied every browser request must carry a verified Firebase ID token and
each user is pinned to an isolated workspace directory.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


UID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,128}")
BEARER_PATTERN = re.compile(r"Bearer\s+(?P<token>[A-Za-z0-9._\-]+)", re.IGNORECASE)
CREDENTIAL_FILE_NAME = "credentials.json"
PROFILE_FILE_NAME = "profile.json"
SESSION_COOKIE_NAME = "investment-os-session"
SESSION_LIFETIME_SECONDS = 7 * 24 * 60 * 60


class AuthenticationError(Exception):
    """Raised when a request carries no usable identity (HTTP 401)."""


class AuthorizationError(Exception):
    """Raised when a verified identity may not touch the resource (HTTP 403)."""


class SecretStorageError(Exception):
    """Raised when a user secret cannot be encrypted or decrypted."""


@dataclass(frozen=True)
class AuthenticatedUser:
    """The subset of Firebase claims the application is allowed to trust."""

    uid: str
    email: str | None = None
    name: str | None = None
    picture: str | None = None
    email_verified: bool = False

    def public_profile(self) -> dict[str, Any]:
        return {
            "uid": self.uid,
            "email": self.email,
            "name": self.name,
            "picture": self.picture,
            "email_verified": self.email_verified,
        }


def normalize_uid(raw: str) -> str:
    """Return a filesystem-safe uid or raise when the value looks hostile."""

    uid = (raw or "").strip()
    if not UID_PATTERN.fullmatch(uid):
        raise AuthenticationError("身份标识不合法")
    return uid


def extract_bearer_token(authorization_header: str | None) -> str:
    if not authorization_header:
        raise AuthenticationError("缺少 Authorization 请求头")
    match = BEARER_PATTERN.fullmatch(authorization_header.strip())
    if match is None:
        raise AuthenticationError("Authorization 请求头格式必须是 Bearer <token>")
    return match.group("token")


class FirebaseAuthenticator:
    """Verify Firebase ID tokens with the Admin SDK when it is configured."""

    def __init__(self, credentials_path: Path | None = None) -> None:
        self._credentials_path = credentials_path
        self._lock = threading.Lock()
        self._app: Any = None
        self._auth_module: Any = None
        self.project_id: str | None = None
        if credentials_path is not None:
            self._initialize(credentials_path)

    @property
    def enabled(self) -> bool:
        return self._app is not None

    def _initialize(self, credentials_path: Path) -> None:
        resolved = credentials_path.expanduser().resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"Firebase 凭据文件不存在：{resolved}")
        try:
            import firebase_admin
            from firebase_admin import auth as firebase_auth
            from firebase_admin import credentials as firebase_credentials
        except ImportError as exc:  # pragma: no cover - depends on deployment env
            raise RuntimeError(
                "启用登录需要安装 firebase-admin，请在服务端 venv 中执行 pip install firebase-admin"
            ) from exc

        certificate = firebase_credentials.Certificate(str(resolved))
        self._app = firebase_admin.initialize_app(certificate, name="investment-os")
        self._auth_module = firebase_auth
        self.project_id = getattr(self._app, "project_id", None)

    def verify(self, authorization_header: str | None) -> AuthenticatedUser:
        if not self.enabled:
            raise AuthenticationError("服务端未启用登录校验")
        token = extract_bearer_token(authorization_header)
        try:
            claims = self._auth_module.verify_id_token(token, app=self._app, check_revoked=False)
        except Exception as exc:  # firebase raises a family of token errors
            raise AuthenticationError("登录状态无效或已过期，请重新登录") from exc
        return self._user_from_claims(claims)

    @staticmethod
    def _user_from_claims(claims: dict[str, Any]) -> AuthenticatedUser:
        uid = normalize_uid(str(claims.get("uid") or claims.get("sub") or ""))
        email = claims.get("email")
        return AuthenticatedUser(
            uid=uid,
            email=str(email) if email else None,
            name=str(claims["name"]) if claims.get("name") else None,
            picture=str(claims["picture"]) if claims.get("picture") else None,
            email_verified=bool(claims.get("email_verified", False)),
        )


@dataclass
class SessionEntry:
    session_id: str
    uid: str
    expires_at: float
    user: AuthenticatedUser


class SessionCookieStore:
    """Thread-safe server-side session store backed by HttpOnly cookies."""

    def __init__(self, lifetime_seconds: int = SESSION_LIFETIME_SECONDS) -> None:
        self._sessions: dict[str, SessionEntry] = {}
        self._lock = threading.Lock()
        self._lifetime = lifetime_seconds

    def create(self, user: AuthenticatedUser) -> str:
        session_id = secrets.token_urlsafe(32)
        now = time.time()
        entry = SessionEntry(
            session_id=session_id,
            uid=user.uid,
            expires_at=now + self._lifetime,
            user=user,
        )
        with self._lock:
            self._sessions[session_id] = entry
            self._cleanup_expired()
        return session_id

    def get(self, session_id: str) -> SessionEntry | None:
        with self._lock:
            entry = self._sessions.get(session_id)
            if entry is None:
                return None
            if entry.expires_at <= time.time():
                del self._sessions[session_id]
                return None
            return entry

    def delete(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def clear_user(self, uid: str) -> None:
        with self._lock:
            expired = [sid for sid, entry in self._sessions.items() if entry.uid == uid]
            for sid in expired:
                del self._sessions[sid]

    def _cleanup_expired(self) -> None:
        now = time.time()
        expired = [sid for sid, entry in self._sessions.items() if entry.expires_at <= now]
        for sid in expired:
            del self._sessions[sid]


class UserWorkspaceRegistry:
    """Map verified uids to isolated workspace directories under one root."""

    def __init__(self, workspace_root: Path, provision: Any) -> None:
        self.workspace_root = workspace_root.expanduser().resolve()
        self._provision = provision
        self._lock = threading.Lock()
        self._ready: set[str] = set()

    def user_root(self, uid: str) -> Path:
        safe_uid = normalize_uid(uid)
        candidate = (self.workspace_root / "users" / safe_uid).resolve()
        expected_parent = (self.workspace_root / "users").resolve()
        if candidate.parent != expected_parent:
            raise AuthorizationError("工作区路径不合法")
        return candidate

    def ensure(self, user: AuthenticatedUser) -> Path:
        root = self.user_root(user.uid)
        with self._lock:
            if user.uid not in self._ready:
                root.mkdir(parents=True, exist_ok=True)
                self._provision(root)
                self._ready.add(user.uid)
        self._write_profile(root, user)
        return root

    @staticmethod
    def _write_profile(root: Path, user: AuthenticatedUser) -> None:
        profile_path = root / PROFILE_FILE_NAME
        payload = user.public_profile()
        try:
            existing = json.loads(profile_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            existing = {}
        if all(existing.get(key) == value for key, value in payload.items()):
            return
        existing.update(payload)
        temporary = profile_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, profile_path)
        os.chmod(profile_path, 0o600)


class CredentialVault:
    """Encrypt per-user model API keys at rest; plaintext never leaves memory."""

    def __init__(self, encryption_key: bytes) -> None:
        try:
            from cryptography.fernet import Fernet, InvalidToken
        except ImportError as exc:  # pragma: no cover - depends on deployment env
            raise SecretStorageError(
                "保存模型密钥需要安装 cryptography，请在服务端 venv 中执行 pip install cryptography"
            ) from exc
        self._invalid_token = InvalidToken
        self._fernet = Fernet(encryption_key)

    @classmethod
    def from_key_file(cls, key_path: Path) -> "CredentialVault":
        resolved = key_path.expanduser().resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"加密密钥文件不存在：{resolved}")
        raw = resolved.read_text(encoding="utf-8").strip()
        if not raw:
            raise SecretStorageError("加密密钥文件为空")
        return cls(raw.encode("ascii"))

    @staticmethod
    def generate_key() -> str:
        from cryptography.fernet import Fernet

        return Fernet.generate_key().decode("ascii")

    def _read_payload(self, user_root: Path) -> dict[str, Any]:
        path = user_root / CREDENTIAL_FILE_NAME
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _write_payload(self, user_root: Path, payload: dict[str, Any]) -> None:
        path = user_root / CREDENTIAL_FILE_NAME
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, path)
        os.chmod(path, 0o600)

    def store(self, user_root: Path, api_key: str) -> None:
        secret = (api_key or "").strip()
        if not secret:
            raise SecretStorageError("模型密钥不能为空")
        token = self._fernet.encrypt(secret.encode("utf-8")).decode("ascii")
        payload = self._read_payload(user_root)
        payload["format"] = "investment-os/user-credentials-v1"
        payload["model_api_key"] = token
        self._write_payload(user_root, payload)

    def set_model(self, user_root: Path, model: str) -> None:
        selected = (model or "").strip()
        if not selected:
            raise SecretStorageError("模型不能为空")
        payload = self._read_payload(user_root)
        payload["format"] = "investment-os/user-credentials-v1"
        payload["model"] = selected
        self._write_payload(user_root, payload)

    def clear(self, user_root: Path) -> None:
        path = user_root / CREDENTIAL_FILE_NAME
        try:
            path.unlink()
        except FileNotFoundError:
            pass

    def load(self, user_root: Path) -> str | None:
        payload = self._read_payload(user_root)
        token = payload.get("model_api_key")
        if not isinstance(token, str) or not token:
            return None
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except self._invalid_token as exc:
            raise SecretStorageError("模型密钥无法解密，请重新填写") from exc

    def load_model(self, user_root: Path) -> str | None:
        payload = self._read_payload(user_root)
        model = payload.get("model")
        return model if isinstance(model, str) and model else None

    @staticmethod
    def fingerprint(api_key: str) -> str:
        """Return a non-reversible hint so the UI can confirm what is stored."""

        secret = (api_key or "").strip()
        if len(secret) <= 4:
            return "****"
        return f"****{secret[-4:]}"

    @staticmethod
    def has_credentials(user_root: Path) -> bool:
        return (user_root / CREDENTIAL_FILE_NAME).is_file()


def encode_state(payload: dict[str, Any]) -> str:
    """Small helper used by the frontend bootstrap endpoint."""

    return base64.urlsafe_b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("ascii")
