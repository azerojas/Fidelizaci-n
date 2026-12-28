import asyncio

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError


class Argon2Hasher:
    def __init__(self, concurrency: int = 4) -> None:
        self._hasher = PasswordHasher()
        self._slots = asyncio.Semaphore(concurrency)
        self._decoy = self._hasher.hash("decoy")

    async def hash(self, secret: str) -> str:
        async with self._slots:
            return await asyncio.to_thread(self._hasher.hash, secret)

    def _verify(self, hashed: str | None, secret: str) -> bool:
        try:
            self._hasher.verify(hashed or self._decoy, secret)
        except VerifyMismatchError:
            return False
        return hashed is not None

    async def verify(self, hashed: str | None, secret: str) -> bool:
        async with self._slots:
            return await asyncio.to_thread(self._verify, hashed, secret)
