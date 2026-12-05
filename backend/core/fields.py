import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.db import models


def _aes():
    return AESGCM(bytes.fromhex(settings.FIELD_ENCRYPTION_KEY))


def encrypt(value: str) -> str:
    nonce = os.urandom(12)
    return base64.b64encode(nonce + _aes().encrypt(nonce, value.encode(), None)).decode()


def decrypt(token: str) -> str:
    raw = base64.b64decode(token)
    return _aes().decrypt(raw[:12], raw[12:], None).decode()


class EncryptedCharField(models.TextField):
    """AES-256-GCM at rest (plan §9.3). Randomised, so the column cannot be indexed or filtered on."""

    def get_prep_value(self, value):
        return encrypt(value) if value else value

    def from_db_value(self, value, expression, connection):
        return decrypt(value) if value else value
