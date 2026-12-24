"""Hashes of passwords (scrypt, from the standard library) and of the secrets Orylunex makes (SHA-256: they are random
and long, so a slow hash would add nothing)."""

import base64
import hashlib
import hmac
import secrets

from orylunex.accounts.models import PasswordCost, normal

SALT_BYTES = 16
HASH_BYTES = 32
MAX_MEMORY = 256 * 1024 * 1024


def _scrypt(password: str, salt: bytes, cost: PasswordCost) -> bytes:
    return hashlib.scrypt(
        normal(password).encode("utf-8", "surrogatepass"),
        salt=salt,
        n=2**cost.log2_n,
        r=cost.r,
        p=cost.p,
        maxmem=MAX_MEMORY,
        dklen=HASH_BYTES,
    )


def _stored(cost: PasswordCost, salt: bytes, digest: bytes) -> str:
    encoded = (base64.b64encode(part).decode() for part in (salt, digest))
    return "$".join(("scrypt", str(cost.log2_n), str(cost.r), str(cost.p), *encoded))


def hash_password(password: str, cost: PasswordCost) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    return _stored(cost, salt, _scrypt(password, salt, cost))


def unknown_password(cost: PasswordCost) -> str:
    """A stored hash that no password has: checking one against it takes as long as a real check."""
    return _stored(cost, secrets.token_bytes(SALT_BYTES), secrets.token_bytes(HASH_BYTES))


def cost_of(stored: str) -> PasswordCost:
    _, log2_n, r, p, _, _ = stored.split("$")
    return PasswordCost(int(log2_n), int(r), int(p))


def verify_password(password: str, stored: str) -> bool:
    salt, digest = (base64.b64decode(part) for part in stored.split("$")[4:])
    return hmac.compare_digest(_scrypt(password, salt, cost_of(stored)), digest)


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8", "surrogatepass")).hexdigest()
