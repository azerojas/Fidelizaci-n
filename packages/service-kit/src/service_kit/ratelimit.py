import time

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from service_kit.errors import TooManyRequests


class RateLimiter:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def check(self, bucket: str, limit: int, window_seconds: int) -> None:
        now = int(time.time())
        window = now - now % window_seconds
        async with self._engine.begin() as connection:
            hits = await connection.scalar(
                text(
                    "INSERT INTO rate_limit (bucket, window_start, hits)"
                    " VALUES (:bucket, :window, 1)"
                    " ON CONFLICT (bucket) DO UPDATE SET"
                    " hits = CASE WHEN rate_limit.window_start = excluded.window_start"
                    " THEN rate_limit.hits + 1 ELSE 1 END,"
                    " window_start = excluded.window_start RETURNING hits"
                ),
                {"bucket": bucket, "window": window},
            )
        if hits is None or hits > limit:
            raise TooManyRequests(window + window_seconds - now)
