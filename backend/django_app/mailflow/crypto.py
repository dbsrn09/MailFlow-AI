import base64
from typing import Final

from cryptography.fernet import Fernet
from django.conf import settings


_ERR: Final[str] = "TOKEN_ENCRYPTION_KEY가 설정되지 않았다"


def _fernet() -> Fernet:
    key = getattr(settings, "TOKEN_ENCRYPTION_KEY", "")
    if not key:
        raise RuntimeError(_ERR)
    return Fernet(key.encode("utf-8"))


def encrypt_token(token: str) -> str:
    f = _fernet()
    return f.encrypt(token.encode("utf-8")).decode("utf-8")


def decrypt_token(token_encrypted: str) -> str:
    f = _fernet()
    return f.decrypt(token_encrypted.encode("utf-8")).decode("utf-8")


def generate_key() -> str:
    raw = Fernet.generate_key()
    return raw.decode("utf-8")

