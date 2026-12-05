"""Accounts and login sessions."""
import hashlib
import hmac
import re
import secrets
import time

ITERATIONS = 600_000
SESSION_SECONDS = 8 * 60 * 60
MAX_FAILS, FAIL_WINDOW = 5, 300


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS).hex()


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Auth:
    def __init__(self, store):
        self.store = store
        self.fails = {}  # username -> times of recent failed logins
        store._run("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            salt TEXT NOT NULL, password_hash TEXT NOT NULL,
            is_admin INTEGER NOT NULL DEFAULT 0)""")
        store._run("""CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL,
            csrf TEXT NOT NULL, expires REAL NOT NULL)""")

    def register(self, username, password):
        if not re.fullmatch(r"[A-Za-z0-9_]{3,30}", username):
            raise ValueError("Username: 3-30 letters, numbers or underscores.")
        if not 8 <= len(password) <= 128:
            raise ValueError("Password must be 8-128 characters.")
        if self.store._run("SELECT 1 FROM users WHERE username = ?", (username,))[0]:
            raise ValueError("That username is taken.")
        salt = secrets.token_hex(16)
        self.store._run("INSERT INTO users (username, salt, password_hash) VALUES (?,?,?)",
                        (username, salt, _hash(password, salt)))

    def login(self, username, password):
        """Return a new session token."""
        key, now = username.lower(), time.time()
        recent = [t for t in self.fails.get(key, []) if now - t < FAIL_WINDOW]
        if len(recent) >= MAX_FAILS:
            raise ValueError("Too many attempts. Wait 5 minutes.")
        rows = self.store._run("SELECT * FROM users WHERE username = ?", (username,))[0]
        if not rows or not hmac.compare_digest(
                rows[0]["password_hash"], _hash(password[:128], rows[0]["salt"])):
            self.fails[key] = recent + [now]
            raise ValueError("Wrong username or password.")
        self.fails.pop(key, None)
        token = secrets.token_urlsafe(32)
        self.store._run("DELETE FROM sessions WHERE expires < ?", (now,))
        self.store._run("INSERT INTO sessions VALUES (?,?,?,?)",
                        (_digest(token), rows[0]["id"], secrets.token_urlsafe(24),
                         now + SESSION_SECONDS))
        return token

    def user_for(self, token):
        rows = self.store._run(
            "SELECT u.id, u.username, u.is_admin, s.csrf FROM sessions s"
            " JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires > ?",
            (_digest(token), time.time()))[0]
        return rows[0] if rows else None

    def logout(self, token):
        self.store._run("DELETE FROM sessions WHERE token_hash = ?", (_digest(token),))

    def make_admin(self, username):
        if not self.store._run("SELECT 1 FROM users WHERE username = ?", (username,))[0]:
            raise ValueError("No such user. Register it on the website first.")
        self.store._run("UPDATE users SET is_admin = 1 WHERE username = ?", (username,))
