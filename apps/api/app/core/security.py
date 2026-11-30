"""Cryptographic helpers: password hashing, opaque tokens, TOTP, secret encryption."""

import base64
import hashlib
import hmac
import secrets
from datetime import datetime

import pyotp
import segno
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

# --- Passwords ---------------------------------------------------------------

_hasher = PasswordHasher()  # Argon2id with library defaults (OWASP-compliant)

# Hash checked when the account doesn't exist, so response time doesn't reveal
# whether an email is registered.
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


_COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password123",
        "password1234",
        "123456789012",
        "qwertyuiopas",
        "iiauganda2026",
        "internalaudit",
        "welcome12345",
        "letmein12345",
        "administrator",
    }
)


def password_problems(password: str, *, min_length: int, email: str | None = None) -> list[str]:
    """Return human-readable reasons a password is unacceptable (empty if fine)."""
    problems: list[str] = []
    if len(password) < min_length:
        problems.append(f"Use at least {min_length} characters.")
    if len(password) > 128:
        problems.append("Use at most 128 characters.")
    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS or len(set(password)) < 4:
        problems.append("This password is too easy to guess.")
    if email:
        local = email.split("@", 1)[0].lower()
        if len(local) >= 4 and local in lowered:
            problems.append("Do not include your email address in your password.")
    return problems


# --- Opaque tokens -----------------------------------------------------------


def generate_token(nbytes: int = 32) -> str:
    """URL-safe random token (sessions, invitations, password resets)."""
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    """Tokens are stored only as SHA-256 digests; a DB leak doesn't leak sessions."""
    return hashlib.sha256(token.encode()).hexdigest()


# --- Secret encryption -------------------------------------------------------


class SecretBox:
    """Symmetric encryption (Fernet) keyed from the app's SECRET_KEY."""

    def __init__(self, secret_key: str) -> None:
        digest = hashlib.sha256(f"iia-secretbox:{secret_key}".encode()).digest()
        self._fernet = Fernet(base64.urlsafe_b64encode(digest))

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode()).decode()
        except InvalidToken as exc:  # key rotated or data corrupted
            raise ValueError("Unable to decrypt secret") from exc


# --- TOTP (authenticator apps) -----------------------------------------------

TOTP_INTERVAL = 30


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_provisioning_uri(secret: str, *, account: str, issuer: str) -> str:
    return pyotp.TOTP(secret, interval=TOTP_INTERVAL).provisioning_uri(
        name=account, issuer_name=issuer
    )


def totp_qr_svg_data_uri(uri: str) -> str:
    return str(segno.make(uri, error="m").svg_data_uri(scale=5, border=2))


def verify_totp(secret: str, code: str, *, at: datetime, last_used_step: int | None) -> int | None:
    """Check a 6-digit code, allowing one step of clock drift either way.

    Returns the matched time step (store it to block replays), or None.
    """
    code = code.strip().replace(" ", "")
    if not (code.isdigit() and len(code) == 6):
        return None
    totp = pyotp.TOTP(secret, interval=TOTP_INTERVAL)
    current = totp.timecode(at)
    for step in (current - 1, current, current + 1):
        if last_used_step is not None and step <= last_used_step:
            continue
        if hmac.compare_digest(totp.generate_otp(step), code):
            return step
    return None


# --- MFA recovery codes ------------------------------------------------------

_RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no look-alikes


def generate_recovery_codes(count: int = 10) -> list[str]:
    def one() -> str:
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
        return f"{raw[:5]}-{raw[5:]}"

    return [one() for _ in range(count)]


def normalize_recovery_code(code: str) -> str:
    raw = "".join(ch for ch in code.lower() if ch.isalnum())
    return f"{raw[:5]}-{raw[5:]}"
