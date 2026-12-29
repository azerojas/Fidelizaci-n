import asyncio
import json
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import jwt
from fastapi import FastAPI, Request
from local_backend import PORTS

ROUTES: dict[str, list[str]] = {
    "identity-events": ["engagement"],
    "loyalty-events": ["engagement"],
    "payments-events": ["loyalty", "booking", "engagement"],
    "booking-events": ["payments", "engagement"],
    "engagement-events": [],
}
KEY = os.environ["PUBSUB_SIGNING_KEY"].replace("\\n", "\n")
queue: asyncio.Queue[tuple[str, dict[str, object], int]] = asyncio.Queue()


def token(service: str) -> str:
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com",
        "aud": f"{service}-internal",
        "sub": "pubsub",
        "email": "pubsub@local",
        "email_verified": True,
        "iat": now,
        "exp": now + 300,
    }
    return jwt.encode(claims, KEY, algorithm="EdDSA")


async def deliver() -> None:
    async with httpx.AsyncClient(timeout=10) as client:
        while True:
            service, message, attempt = await queue.get()
            try:
                response = await client.post(
                    f"http://127.0.0.1:{PORTS[service]}/internal/events",
                    json={"message": message},
                    headers={"Authorization": f"Bearer {token(service)}"},
                )
                failed = response.is_error
                detail = str(response.status_code)
            except httpx.HTTPError as exc:
                failed, detail = True, type(exc).__name__
            print(json.dumps({"to": service, "result": detail, "attempt": attempt}), flush=True)
            if failed and attempt < 10:
                await asyncio.sleep(0.5)
                await queue.put((service, message, attempt + 1))


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    tasks = [asyncio.create_task(deliver()) for _ in range(16)]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(lifespan=lifespan)


@app.post("/v1/projects/{project}/topics/{topic}:publish")
async def publish(project: str, topic: str, request: Request) -> dict[str, list[str]]:
    messages = (await request.json())["messages"]
    for message in messages:
        for service in ROUTES[topic]:
            await queue.put((service, {"data": message["data"]}, 1))
    return {"messageIds": ["1" for _ in messages]}
