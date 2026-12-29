import asyncio

from service_kit.retention import PRODUCER, clean, expired

from identity.config import CleanupSettings

STATEMENTS = [
    expired("challenge", "id", "expires_at < now() - interval '1 day'"),
    expired("refresh_family", "id", "expires_at < now() - interval '7 days'"),
    *PRODUCER,
]


async def run() -> None:
    settings = CleanupSettings()
    await clean("identity", settings.auth_database_url, settings.otlp_endpoint, STATEMENTS)


if __name__ == "__main__":
    asyncio.run(run())
