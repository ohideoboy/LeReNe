"""Shared security helpers for the LeReNe MySQL application variants.

Provides:
  * bootstrap admin secret (environment variable with a documented default)
  * password hashing, verification and policy checks
  * first-login forced password-change enforcement
  * safe SQL identifier helpers (defence in depth against SQL injection)
  * a small persistent credential store for apps without a users table

Never log or display the bootstrap secret. Rotate APP_BOOTSTRAP_SECRET after
the first administrator has set a real password.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
from pathlib import Path

from flask import jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

BOOTSTRAP_SECRET_ENV = "APP_BOOTSTRAP_SECRET"
DEFAULT_BOOTSTRAP_SECRET = "LeReNe-Bootstrap-2026!"
ADMIN_USERNAME_ENV = "APP_ADMIN_USERNAME"
DEFAULT_ADMIN_USERNAME = "admin"
SECRET_KEY_ENV = "APP_SECRET_KEY"
MIN_PASSWORD_LENGTH = 12

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SAFE_ROLES = re.compile(r"^[A-Za-z][A-Za-z0-9 _-]{0,49}$")


# ---------------------------------------------------------------------------
# Bootstrap secret / admin identity
# ---------------------------------------------------------------------------
def bootstrap_secret():
    """The one-time admin secret used before any real password is set."""
    return os.environ.get(BOOTSTRAP_SECRET_ENV) or DEFAULT_BOOTSTRAP_SECRET


def admin_username():
    """Configurable admin account name (lowercased)."""
    value = os.environ.get(ADMIN_USERNAME_ENV) or DEFAULT_ADMIN_USERNAME
    return value.strip().lower() or DEFAULT_ADMIN_USERNAME


def is_bootstrap_login(username, password):
    """Constant-time comparison; only the configured admin name may use it."""
    if str(username or "").strip().lower() != admin_username():
        return False
    if not isinstance(password, str):
        return False
    return hmac.compare_digest(password, bootstrap_secret())


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------
def hash_password(password):
    return generate_password_hash(password, method="scrypt")


def random_password_hash():
    """A hash for a password nobody knows, used until the admin sets one."""
    return hash_password(secrets.token_urlsafe(48))


def verify_password(password, stored):
    """Verify modern hashes, legacy Census SHA-256 and legacy plaintext values.

    The plaintext branch exists solely so pre-existing demo accounts keep
    working; new and changed passwords are always hashed with scrypt.
    """
    if not stored or not isinstance(password, str):
        return False
    if stored.startswith(("scrypt:", "pbkdf2:", "argon2")):
        try:
            return check_password_hash(stored, password)
        except (TypeError, ValueError):
            return False
    if stored.startswith("sha256$census2026$"):
        import hashlib
        digest = hashlib.sha256(("census2026$" + password).encode("utf-8")).hexdigest()
        return hmac.compare_digest(stored, "sha256$census2026$" + digest)
    return hmac.compare_digest(str(stored), password)


def password_problem(password):
    """Return an error message, or None when the password is acceptable."""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        return "Password must be at least %d characters long." % MIN_PASSWORD_LENGTH
    if hmac.compare_digest(password, bootstrap_secret()):
        return "The new password must be different from the bootstrap secret."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain at least one letter and one number."
    return None


def safe_role(role, allowed_roles=None):
    if not isinstance(role, str) or not _SAFE_ROLES.fullmatch(role.strip()):
        return None
    role = role.strip()
    if allowed_roles is not None and role not in allowed_roles:
        return None
    return role


# ---------------------------------------------------------------------------
# Flask session key
# ---------------------------------------------------------------------------
def flask_secret_key(app_name, base_dir=None):
    """Return a strong secret key: env override or a persistent random file.

    This replaces hardcoded Flask secret keys, which let an attacker forge
    session cookies.
    """
    env_name = re.sub(r"[^A-Z0-9]", "_", app_name.upper()) + "_SECRET_KEY"
    configured = os.environ.get(SECRET_KEY_ENV) or os.environ.get(env_name)
    if configured:
        if len(configured) < 32:
            raise RuntimeError("%s must contain at least 32 characters" % (
                SECRET_KEY_ENV if os.environ.get(SECRET_KEY_ENV) else env_name))
        return configured

    base = Path(base_dir) if base_dir else Path(os.path.dirname(os.path.abspath(__file__)))
    key_dir = base / ".security"
    key_dir.mkdir(parents=True, exist_ok=True)
    key_file = key_dir / (re.sub(r"[^A-Za-z0-9_-]", "_", app_name) + ".key")
    try:
        key = key_file.read_text(encoding="ascii").strip()
        if len(key) >= 32:
            return key
    except OSError:
        pass
    key = secrets.token_urlsafe(48)
    key_file.write_text(key, encoding="ascii")
    try:
        key_file.chmod(0o600)
    except OSError:
        pass
    return key


# ---------------------------------------------------------------------------
# Forced first-login password change
# ---------------------------------------------------------------------------
def enforce_password_change(app, endpoint, extra_exempt=()):
    """Register a before_request hook blocking access until password is set."""
    exempt = {"static", "logout", endpoint} | set(extra_exempt)

    @app.before_request
    def _require_password_change():
        if not session.get("must_change_password"):
            return None
        if request.endpoint in exempt:
            return None
        if request.path.startswith("/api/"):
            return jsonify({
                "error": "PASSWORD_CHANGE_REQUIRED",
                "message": "Set a new administrator password before continuing.",
            }), 428
        return redirect(url_for(endpoint))

    return _require_password_change


def password_change_page(title, action, error="", csrf_html=""):
    message = ""
    if error:
        from markupsafe import escape
        message = "<p style='color:#b91c1c;font-weight:bold'>%s</p>" % escape(error)
    return f"""<!doctype html><html><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>{title}</title><style>
body{{font-family:Arial,sans-serif;background:#f1f5f9;margin:0;padding:24px}}
.card{{max-width:460px;margin:6vh auto;background:#fff;border-radius:14px;padding:24px;
box-shadow:0 4px 18px rgba(15,42,68,.12)}}
input{{width:100%;box-sizing:border-box;padding:12px;margin:8px 0 14px;border:2px solid #cbd5e1;border-radius:10px;font-size:16px}}
button{{width:100%;padding:14px;border:0;border-radius:10px;background:#0f2a44;color:#fff;font-size:16px;font-weight:700;cursor:pointer}}
</style></head><body><div class='card'><h2>{title}</h2>
<p>You signed in with the bootstrap secret. Choose a new password now; the
bootstrap secret stops working as soon as this is complete.</p>
{message}<form method='post' action='{action}'>{csrf_html}
<label>New password (at least {MIN_PASSWORD_LENGTH} characters, letters and numbers)</label>
<input name='new_password' type='password' minlength='{MIN_PASSWORD_LENGTH}' autocomplete='new-password' required autofocus>
<label>Confirm new password</label>
<input name='confirm_password' type='password' minlength='{MIN_PASSWORD_LENGTH}' autocomplete='new-password' required>
<button type='submit'>Set password and continue</button></form></div></body></html>"""


# ---------------------------------------------------------------------------
# SQL identifier helpers
# ---------------------------------------------------------------------------
def safe_identifier(name, allowed=None):
    """Validate a SQL identifier. Values must still use query parameters."""
    if not isinstance(name, str) or not _IDENTIFIER_RE.fullmatch(name):
        raise ValueError("Unsafe SQL identifier rejected")
    if allowed is not None and name not in set(allowed):
        raise ValueError("SQL identifier is not in the allowlist")
    return name


def safe_columns(columns, allowed=None):
    columns = list(columns)
    if not columns:
        raise ValueError("No columns supplied")
    return [safe_identifier(column, allowed) for column in columns]


def placeholders(count):
    if not isinstance(count, int) or count < 1:
        raise ValueError("Invalid placeholder count")
    return ",".join(["?"] * count)


# ---------------------------------------------------------------------------
# Credential store for apps that have no database users table
# ---------------------------------------------------------------------------
class FileCredentialStore:
    """Small JSON-backed store for an admin credential with forced rotation."""

    def __init__(self, path):
        self.path = Path(path)

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    def get(self, username):
        return self._load().get(str(username).lower())

    def ensure_admin(self, username=None, role="admin"):
        username = str(username or admin_username()).lower()
        data = self._load()
        record = data.get(username)
        if not isinstance(record, dict):
            record = {
                "password_hash": random_password_hash(),
                "role": role,
                "must_change_password": True,
            }
            data[username] = record
            self._save(data)
        return record

    def verify(self, username, password):
        record = self.get(username)
        if not record:
            return False
        return verify_password(password, record.get("password_hash"))

    def set_password(self, username, new_password):
        username = str(username or admin_username()).lower()
        data = self._load()
        record = data.get(username)
        if not isinstance(record, dict):
            raise ValueError("Unknown account")
        record["password_hash"] = hash_password(new_password)
        record["must_change_password"] = False
        data[username] = record
        self._save(data)
