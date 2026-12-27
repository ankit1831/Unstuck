from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from services.learner.store import DEFAULT_DB_PATH

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,32}$")
TOKEN_TTL_SECONDS = 30 * 86400  # 30 days


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def _hash_passcode(passcode: str, salt_hex: str) -> str:
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        passcode.encode("utf-8"),
        bytes.fromhex(salt_hex),
        120_000,
    )
    return dk.hex()


class UserAuthStore:
    """Lightweight SQLite user auth (PBKDF2-SHA256 + HMAC-SHA256 signed bearer tokens)."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._secret = self._load_or_create_secret()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS auth_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS user_accounts (
                    username TEXT PRIMARY KEY,
                    learner_id TEXT UNIQUE NOT NULL,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    last_login_at REAL NOT NULL
                );
                """
            )

    def _load_or_create_secret(self) -> bytes:
        env_secret = os.environ.get("UNSTUCK_AUTH_SECRET", "").strip()
        if env_secret:
            return env_secret.encode("utf-8")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM auth_meta WHERE key = 'hmac_secret'"
            ).fetchone()
            if row is not None:
                return str(row["value"]).encode("utf-8")
            generated = secrets.token_hex(32)
            conn.execute(
                "INSERT INTO auth_meta (key, value) VALUES ('hmac_secret', ?)",
                (generated,),
            )
            return generated.encode("utf-8")

    def issue_token(self, username: str, learner_id: str, display_name: str) -> str:
        now = int(time.time())
        payload = {
            "u": username,
            "lid": learner_id,
            "name": display_name,
            "iat": now,
            "exp": now + TOKEN_TTL_SECONDS,
        }
        body = _b64u_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        sig = hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest()
        return f"{body}.{_b64u_encode(sig)}"

    def verify_token(self, token: str) -> dict[str, Any] | None:
        raw = (token or "").strip()
        if raw.lower().startswith("bearer "):
            raw = raw[7:].strip()
        if "." not in raw:
            return None
        body, sig_b64 = raw.split(".", 1)
        expected_sig = hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest()
        try:
            got_sig = _b64u_decode(sig_b64)
            if not hmac.compare_digest(expected_sig, got_sig):
                return None
            payload = json.loads(_b64u_decode(body).decode("utf-8"))
        except Exception:
            return None
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return {
            "username": str(payload.get("u", "")),
            "learner_id": str(payload.get("lid", "")),
            "display_name": str(payload.get("name", "")),
        }

    def register(
        self,
        username: str,
        passcode: str,
        display_name: str = "",
    ) -> dict[str, Any]:
        uname = (username or "").strip().lower()
        if not USERNAME_RE.match(uname):
            raise ValueError("Username must be 3-32 characters (letters, numbers, _, ., -).")
        if not passcode or len(passcode) < 4:
            raise ValueError("Passcode must be at least 4 characters.")

        dname = (display_name or "").strip() or uname
        learner_id = f"usr_{uname}"
        salt_hex = secrets.token_hex(16)
        pw_hash = _hash_passcode(passcode, salt_hex)
        now = time.time()

        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM user_accounts WHERE username = ?",
                (uname,),
            ).fetchone()
            if exists is not None:
                raise ValueError("Username already exists. Please sign in instead.")
            conn.execute(
                """
                INSERT INTO user_accounts (
                    username, learner_id, display_name, password_hash, salt, created_at, last_login_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (uname, learner_id, dname, pw_hash, salt_hex, now, now),
            )

        token = self.issue_token(uname, learner_id, dname)
        return {
            "username": uname,
            "learner_id": learner_id,
            "display_name": dname,
            "token": token,
            "is_guest": False,
        }

    def login(self, username: str, passcode: str) -> dict[str, Any]:
        uname = (username or "").strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT username, learner_id, display_name, password_hash, salt
                FROM user_accounts
                WHERE username = ?
                """,
                (uname,),
            ).fetchone()
            if row is None:
                raise ValueError("Invalid username or passcode.")
            expected = str(row["password_hash"])
            actual = _hash_passcode(passcode or "", str(row["salt"]))
            if not hmac.compare_digest(expected, actual):
                raise ValueError("Invalid username or passcode.")
            conn.execute(
                "UPDATE user_accounts SET last_login_at = ? WHERE username = ?",
                (time.time(), uname),
            )

        token = self.issue_token(uname, str(row["learner_id"]), str(row["display_name"]))
        return {
            "username": uname,
            "learner_id": str(row["learner_id"]),
            "display_name": str(row["display_name"]),
            "token": token,
            "is_guest": False,
        }