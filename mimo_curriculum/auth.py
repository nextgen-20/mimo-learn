"""Multi-student authentication, scrypt password hashing, session isolation, and rate limiting."""

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Optional

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass
class AuthContext:
    user_id: Optional[int]
    student_id: int
    role: str
    authenticated: bool
    email: Optional[str] = None
    token_hash: Optional[str] = None


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter for auth and voice endpoints."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def check(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            arr = [t for t in self._hits.get(key, []) if t > cutoff]
            if len(arr) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - arr[0])))
                self._hits[key] = arr
                return False, retry_after
            arr.append(now)
            self._hits[key] = arr
            return True, 0


AUTH_RATE_LIMITER = SlidingWindowRateLimiter(max_requests=25, window_seconds=60)
VOICE_RATE_LIMITER = SlidingWindowRateLimiter(max_requests=40, window_seconds=60)


def hash_password(password: str) -> str:
    if not password or len(password) < 8:
        raise AuthError(400, "weak_password", "Password must be at least 8 characters long.")
    salt = secrets.token_bytes(16)
    n, r, p = 16384, 8, 1
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, n_s, r_s, p_s, salt_hex, hash_hex = stored_hash.split("$")
        if algo != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _session_ttl_hours() -> int:
    try:
        return max(1, int(os.environ.get("MIMO_SESSION_TTL_HOURS", "168")))
    except ValueError:
        return 168


def _create_auth_session(conn: sqlite3.Connection, user_id: int, student_id: int) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    t_hash = _hash_token(token)
    ttl_hours = _session_ttl_hours()
    conn.execute(
        "INSERT INTO auth_sessions (user_id, student_id, token_hash, expires_at) "
        "VALUES (?, ?, ?, datetime('now', ?))",
        (user_id, student_id, t_hash, f"+{ttl_hours} hours"),
    )
    conn.commit()
    row = conn.execute("SELECT expires_at FROM auth_sessions WHERE token_hash = ?", (t_hash,)).fetchone()
    return token, row["expires_at"]


def register_user(
    conn: sqlite3.Connection,
    *,
    email: str,
    password: str,
    name: str,
    grade: str = "Grade 5",
    preferred_language: str = "English (India)",
) -> dict:
    clean_email = (email or "").strip().lower()
    if not EMAIL_RE.match(clean_email):
        raise AuthError(400, "invalid_email", "Please enter a valid email address.")
    clean_name = (name or "").strip() or "Learner"
    pw_hash = hash_password(password)

    existing = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
    if existing:
        raise AuthError(409, "email_exists", "An account with this email already exists.")

    cur_u = conn.execute(
        "INSERT INTO users (email, password_hash, role) VALUES (?, ?, 'student')",
        (clean_email, pw_hash),
    )
    user_id = int(cur_u.lastrowid)

    cur_p = conn.execute(
        "INSERT INTO student_profiles (user_id, name, grade, preferred_language, onboarding_completed) "
        "VALUES (?, ?, ?, ?, 1)",
        (user_id, clean_name, grade, preferred_language),
    )
    student_id = int(cur_p.lastrowid)
    conn.commit()

    token, expires_at = _create_auth_session(conn, user_id, student_id)
    profile = dict(conn.execute("SELECT * FROM student_profiles WHERE id = ?", (student_id,)).fetchone())
    return {
        "token": token,
        "expires_at": expires_at,
        "user": {"id": user_id, "email": clean_email, "role": "student"},
        "profile": profile,
    }


def login_user(conn: sqlite3.Connection, *, email: str, password: str) -> dict:
    clean_email = (email or "").strip().lower()
    if not clean_email or not password:
        raise AuthError(400, "missing_credentials", "Email and password are required.")

    user = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
    if not user or not verify_password(password, user["password_hash"]):
        raise AuthError(401, "invalid_credentials", "Incorrect email or password.")

    profile_row = conn.execute(
        "SELECT * FROM student_profiles WHERE user_id = ? ORDER BY id ASC LIMIT 1",
        (user["id"],),
    ).fetchone()
    if not profile_row:
        cur_p = conn.execute(
            "INSERT INTO student_profiles (user_id, name, grade, onboarding_completed) VALUES (?, 'Learner', 'Grade 5', 0)",
            (user["id"],),
        )
        conn.commit()
        profile_row = conn.execute("SELECT * FROM student_profiles WHERE id = ?", (cur_p.lastrowid,)).fetchone()

    token, expires_at = _create_auth_session(conn, int(user["id"]), int(profile_row["id"]))
    return {
        "token": token,
        "expires_at": expires_at,
        "user": {"id": int(user["id"]), "email": user["email"], "role": user["role"]},
        "profile": dict(profile_row),
    }


def logout_token(conn: sqlite3.Connection, token: Optional[str]) -> None:
    if not token:
        return
    t_hash = _hash_token(token)
    conn.execute(
        "UPDATE auth_sessions SET revoked_at = datetime('now') WHERE token_hash = ? AND revoked_at IS NULL",
        (t_hash,),
    )
    conn.commit()


def extract_session_token(headers) -> Optional[str]:
    auth_hdr = headers.get("Authorization") or ""
    if auth_hdr.lower().startswith("bearer "):
        tok = auth_hdr[7:].strip()
        if tok:
            return tok
    cookie_hdr = headers.get("Cookie") or ""
    for part in cookie_hdr.split(";"):
        if "=" in part:
            k, v = part.strip().split("=", 1)
            if k == "mimo_session" and v.strip():
                return v.strip()
    return None


def resolve_auth_context(conn: sqlite3.Connection, headers, *, require_auth: bool = False) -> AuthContext:
    """Resolve authenticated student_id from Bearer/Cookie session, or local dev fallback if permitted."""
    token = extract_session_token(headers)
    if token:
        t_hash = _hash_token(token)
        row = conn.execute(
            "SELECT a.user_id, a.student_id, a.expires_at, a.revoked_at, u.email, u.role "
            "FROM auth_sessions a "
            "JOIN users u ON u.id = a.user_id "
            "WHERE a.token_hash = ?",
            (t_hash,),
        ).fetchone()
        if not row:
            raise AuthError(401, "invalid_session", "Session token is invalid.")
        if row["revoked_at"] is not None:
            raise AuthError(401, "session_revoked", "Session has been logged out.")
        exp_ok = conn.execute(
            "SELECT 1 FROM auth_sessions WHERE token_hash = ? AND expires_at > datetime('now')",
            (t_hash,),
        ).fetchone()
        if not exp_ok:
            raise AuthError(401, "session_expired", "Session has expired. Please sign in again.")
        return AuthContext(
            user_id=int(row["user_id"]),
            student_id=int(row["student_id"]),
            role=str(row["role"]),
            authenticated=True,
            email=str(row["email"]),
            token_hash=t_hash,
        )

    strict_env = os.environ.get("MIMO_REQUIRE_AUTH", "0") == "1"
    if require_auth or strict_env:
        raise AuthError(401, "auth_required", "Authentication required. Please sign in.")

    # Local dev compatibility: default to local student_id=1 only when no token was supplied
    return AuthContext(user_id=None, student_id=1, role="student", authenticated=False)


def assert_student_ownership(
    conn: sqlite3.Connection,
    auth: AuthContext,
    *,
    table: str,
    record_id: int,
) -> sqlite3.Row:
    """Verify that a student-owned record belongs to auth.student_id; raise 403/404 otherwise."""
    allowed_tables = {"lesson_sessions", "chat_conversations", "saved_questions"}
    if table not in allowed_tables:
        raise ValueError(f"Unsupported ownership table: {table}")
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    if not row:
        raise AuthError(404, "not_found", f"{table} record {record_id} not found.")
    if int(row["student_id"]) != int(auth.student_id):
        raise AuthError(403, "forbidden", "You do not have permission to access another student's data.")
    return row
