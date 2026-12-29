import base64
import hashlib
import hmac
import json
import secrets
from collections.abc import Mapping
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_BYTES = 12


def decode_key(value: str) -> bytes:
    key = base64.b64decode(value, validate=True)
    if len(key) != 32:
        raise ValueError("La clave debe tener 32 bytes")
    return key


class FieldCipher:
    def __init__(self, keys: Mapping[int, bytes]) -> None:
        if not keys or not all(0 < version < 256 for version in keys):
            raise ValueError("Se necesita al menos una clave con versión entre 1 y 255")
        self._keys = {version: AESGCM(key) for version, key in keys.items()}
        self._current = max(keys)

    @staticmethod
    def _context(table: str, column: str, row_id: UUID, version: int) -> bytes:
        return f"{table}|{column}|{row_id}|{version}".encode()

    def seal(self, table: str, column: str, row_id: UUID, plain: str) -> bytes:
        nonce = secrets.token_bytes(NONCE_BYTES)
        context = self._context(table, column, row_id, self._current)
        sealed = self._keys[self._current].encrypt(nonce, plain.encode(), context)
        return bytes([self._current]) + nonce + sealed

    def open(self, table: str, column: str, row_id: UUID, sealed: bytes) -> str:
        version, nonce = sealed[0], sealed[1 : 1 + NONCE_BYTES]
        context = self._context(table, column, row_id, version)
        return self._keys[version].decrypt(nonce, sealed[1 + NONCE_BYTES :], context).decode()


def load_cipher(raw: str) -> FieldCipher:
    return FieldCipher({int(version): decode_key(key) for version, key in json.loads(raw).items()})


class BlindIndex:
    def __init__(self, key: bytes) -> None:
        self._key = key

    def digest(self, purpose: str, value: str) -> bytes:
        return hmac.new(self._key, f"{purpose}\x00{value}".encode(), hashlib.sha256).digest()

    def matches(self, purpose: str, value: str, expected: bytes) -> bool:
        return hmac.compare_digest(self.digest(purpose, value), expected)
