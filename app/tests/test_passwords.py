import base64
import hashlib
import unicodedata

from app.core.security.passwords import (
    BLOCK_SIZE,
    KEY_LENGTH,
    PARALLEL,
    hash_password,
    needs_rehash,
    verify_password,
)


def legacy_hash(plain: str, cost: int = 16) -> str:
    """Хеш формата старой Node-версии с произвольной стоимостью."""
    salt = b"0123456789abcdef"
    key = hashlib.scrypt(
        unicodedata.normalize("NFKC", plain).encode(),
        salt=salt,
        n=1 << cost,
        r=BLOCK_SIZE,
        p=PARALLEL,
        dklen=KEY_LENGTH,
        maxmem=128 * (1 << cost) * BLOCK_SIZE * PARALLEL + 1024 * 1024,
    )
    return "$".join(
        [
            "scrypt",
            str(cost),
            str(BLOCK_SIZE),
            str(PARALLEL),
            base64.b64encode(salt).decode(),
            base64.b64encode(key).decode(),
        ]
    )


def test_hash_and_verify() -> None:
    stored = hash_password("Пароль-1")
    assert stored.startswith("scrypt$14$8$1$")
    assert verify_password("Пароль-1", stored)
    assert not verify_password("Пароль-2", stored)


def test_unicode_nfkc() -> None:
    # Один и тот же пароль в составной и разложенной записи.
    composed = "é-пароль"
    decomposed = "e\u0301-пароль"
    stored = hash_password(composed)
    assert verify_password(decomposed, stored)


def test_legacy_cost_is_read_from_hash() -> None:
    stored = legacy_hash("старый пароль", cost=16)
    assert verify_password("старый пароль", stored)
    assert needs_rehash(stored)
    assert not needs_rehash(hash_password("новый"))


def test_malformed() -> None:
    assert not verify_password("x", None)
    assert not verify_password("x", "")
    assert not verify_password("x", "bcrypt$x$y")
    assert not verify_password("x", "scrypt$10$8$1$AA==$AA==")  # cost ниже допустимого
    assert not verify_password("x", "scrypt$abc$8$1$AA==$AA==")
