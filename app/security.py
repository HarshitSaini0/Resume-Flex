"""Passwords, sessions, encryption of API keys, login throttling."""
import hashlib, os, secrets, time
from collections import defaultdict
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from cryptography.fernet import Fernet
from fastapi import HTTPException, Request
from . import db

ph = PasswordHasher()
DUMMY = ph.hash("not-a-real-password")
SESSION_DAYS = 7
MIN_PASSWORD = 12


def fernet():
    return Fernet(os.environ["MASTER_KEY"].encode())


def encrypt(text: str) -> bytes:
    return fernet().encrypt(text.encode())


def decrypt(blob) -> str:
    return fernet().decrypt(bytes(blob)).decode()


def hash_password(p: str) -> str:
    if not MIN_PASSWORD <= len(p) <= 200:
        raise ValueError(f"Password must be {MIN_PASSWORD} to 200 characters.")
    return ph.hash(p)


def verify_password(stored: str, p: str) -> bool:
    try:
        return ph.verify(stored, p)
    except (Argon2Error, InvalidHashError):
        return False


_fails: dict[str, list[float]] = defaultdict(list)


def throttle(*keys_limits):
    now = time.time()
    for key, limit in keys_limits:
        _fails[key] = [t for t in _fails[key] if now - t < 900]
        if len(_fails[key]) >= limit:
            raise HTTPException(429, "Too many attempts. Wait 15 minutes and try again.")


def failed(*keys):
    for k in keys:
        _fails[k].append(time.time())


def use_totp(user, code: str) -> bool:
    """Accept a current code once only."""
    totp = pyotp.TOTP(decrypt(user["totp_enc"]))
    now = int(time.time())
    for offset in (-1, 0, 1):
        step = now // 30 + offset
        if secrets.compare_digest(totp.at(step * 30), code or "") and step > user["totp_last"]:
            return db.one("UPDATE users SET totp_last=%s WHERE id=%s AND totp_last<%s RETURNING id",
                          step, user["id"], step) is not None
    return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    db.q("DELETE FROM sessions WHERE expires<now()")
    db.q("INSERT INTO sessions VALUES(%s,%s,now()+make_interval(days=>%s))",
         token_hash(token), user_id, SESSION_DAYS)
    return token


def current_user(request: Request):
    token = request.cookies.get("session")
    user = token and db.one(
        "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=%s AND s.expires>now()",
        token_hash(token))
    if not user:
        raise HTTPException(401, "Please sign in.")
    return user
