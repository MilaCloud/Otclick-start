"""Хеширование паролей через scrypt из стандартной библиотеки.

Формат строки: scrypt$n$r$p$соль$хеш (base64). Параметры хранятся вместе с
хешем, поэтому их можно усилить позже без поломки старых паролей.
"""
import base64
import hashlib
import hmac
import os

SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
KEY_LENGTH = 32
SALT_LENGTH = 16


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _derive(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=length,
        maxmem=128 * r * n * 2,
    )


def hash_password(password: str) -> str:
    salt = os.urandom(SALT_LENGTH)
    key = _derive(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P, KEY_LENGTH)
    return "scrypt$%d$%d$%d$%s$%s" % (SCRYPT_N, SCRYPT_R, SCRYPT_P, _b64(salt), _b64(key))


def verify_password(password: str, stored: str) -> bool:
    """Сравнивает пароль с хешем за постоянное время."""
    try:
        algorithm, n, r, p, salt, key = str(stored).split("$")
        if algorithm != "scrypt":
            return False
        expected = base64.b64decode(key)
        actual = _derive(password, base64.b64decode(salt), int(n), int(r), int(p), len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# Хеш для несуществующих пользователей: вход по неизвестному email тратит
# столько же времени, сколько вход с неверным паролем.
DUMMY_HASH = hash_password("fitly-dummy-password")
