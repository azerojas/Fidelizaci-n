import asyncio
import json
import os
import signal
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parents[1]
PORTS = {"loyalty": 8081, "identity": 8082, "payments": 8083, "booking": 8084, "engagement": 8085}
GATEWAY_PORT = 8090
PUBSUB_PORT = 8086
RESTART_SECONDS = 1
JOB_SECONDS = 20
WORKERS = os.environ.get("BACKEND_WORKERS", "2")
KEEPS_MEMORY = {"payments"}


def environment() -> dict[str, str]:
    values = dict(os.environ)
    for service, port in PORTS.items():
        name = service.upper()
        values[f"GATEWAY_{name}_URL"] = f"http://127.0.0.1:{port}"
        values[f"{name}_PUBSUB_URL"] = f"http://127.0.0.1:{PUBSUB_PORT}"
        values[f"{name}_MIGRATION_DATABASE_URL"] = (
            f"postgresql+asyncpg://{service}_owner:dev_owner@db:5432/db_{service}"
        )
    return values


def server(app: str, port: int, *options: str, host: str = "0.0.0.0") -> list[str]:  # noqa: S104
    command = ["uvicorn", app, "--host", host, "--port", str(port)]
    return [
        *command,
        "--no-server-header",
        "--no-access-log",
        "--timeout-keep-alive",
        "75",
        *options,
    ]


def web(service: str, port: int) -> list[str]:
    workers = "1" if service in KEEPS_MEMORY else WORKERS
    return server(f"{service}.main:create_app", port, "--factory", "--workers", workers)


def report(command: list[str], code: int) -> None:
    entry = {"severity": "ERROR", "message": "process_failed", "command": command, "code": code}
    print(json.dumps(entry), flush=True)


async def execute(command: list[str], env: dict[str, str]) -> int:
    process = await asyncio.create_subprocess_exec(*command, env=env, cwd=ROOT)
    try:
        code = await process.wait()
    finally:
        if process.returncode is None:
            process.terminate()
            await process.wait()
    if code:
        report(command, code)
    return code


async def keep(command: list[str], env: dict[str, str], pause: int = RESTART_SECONDS) -> None:
    while True:
        await execute(command, env)
        await asyncio.sleep(pause)


async def run() -> None:
    task = asyncio.current_task()
    assert task  # noqa: S101
    for name in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(name, task.cancel)
    env = environment()
    for service in PORTS:
        config = f"services/{service}/alembic.ini"
        if await execute(["alembic", "-c", config, "upgrade", "head"], env):
            raise SystemExit(f"Falló la migración de {service}")
    async with asyncio.TaskGroup() as group:
        pubsub = server("local_pubsub:app", PUBSUB_PORT, "--app-dir", "scripts", host="127.0.0.1")
        group.create_task(keep(pubsub, env))
        for service, port in PORTS.items():
            group.create_task(keep(web(service, port), env))
            group.create_task(keep(["python", "-m", f"{service}.publisher"], env))
        group.create_task(keep(web("gateway", GATEWAY_PORT), env))
        for job in ("booking.expire", "engagement.send"):
            group.create_task(keep(["python", "-m", job], env, JOB_SECONDS))


def check() -> None:
    urls = [f"http://127.0.0.1:{port}/health/ready" for port in PORTS.values()]
    for url in [*urls, f"http://127.0.0.1:{GATEWAY_PORT}/health/live"]:
        urllib.request.urlopen(url, timeout=3).close()  # noqa: S310


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        check()
    else:
        try:
            asyncio.run(run())
        except asyncio.CancelledError:
            pass
