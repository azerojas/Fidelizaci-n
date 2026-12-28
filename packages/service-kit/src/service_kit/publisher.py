import argparse
import asyncio
import logging

import httpx
from opentelemetry import metrics
from pydantic import SecretStr
from pydantic_settings import BaseSettings

from service_kit.db import make_engine
from service_kit.messaging import PubSubPublisher, outbox_age_seconds, publish_pending
from service_kit.telemetry import setup_telemetry

logger = logging.getLogger("service_kit.publisher")


class PublisherSettings(BaseSettings):
    otlp_endpoint: str | None = None
    publisher_database_url: SecretStr
    pubsub_project: str
    pubsub_url: str = "https://pubsub.googleapis.com"
    pubsub_use_metadata_token: bool = True


async def run(service: str, settings: PublisherSettings, once: bool) -> None:
    setup_telemetry(f"{service}-publisher", settings.otlp_endpoint)
    age = metrics.get_meter(service).create_gauge(f"{service}.outbox.age", unit="s")
    engine = make_engine(settings.publisher_database_url.get_secret_value(), 2)
    async with httpx.AsyncClient() as client:
        publisher = PubSubPublisher(
            client,
            settings.pubsub_project,
            settings.pubsub_url,
            settings.pubsub_use_metadata_token,
        )
        while True:
            count = await publish_pending(engine, publisher)
            seconds = await outbox_age_seconds(engine)
            age.set(seconds)
            if count:
                logger.info("outbox_published", extra={"count": count, "age_seconds": seconds})
            if once and count == 0:
                break
            if count == 0:
                await asyncio.sleep(1)
    await engine.dispose()


def main(service: str, settings: PublisherSettings) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    asyncio.run(run(service, settings, parser.parse_args().once))
