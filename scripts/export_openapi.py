import json
from pathlib import Path

from booking.adapters.routes import router as booking
from engagement.adapters.routes import router as engagement
from fastapi import APIRouter, FastAPI
from identity.adapters.http.private import router as identity_private
from identity.adapters.http.public import router as identity_public
from loyalty.adapters.http.network import router as network
from loyalty.adapters.http.routes import internal, router
from payments.adapters.routes import router as payments

ROUTERS: dict[str, list[APIRouter]] = {
    "loyalty": [router, network, internal],
    "identity": [identity_public, identity_private],
    "payments": [payments],
    "booking": [booking],
    "engagement": [engagement],
}
for name, routers in ROUTERS.items():
    app = FastAPI(title=name, version="0.1.0")
    for item in routers:
        app.include_router(item)
    target = Path(__file__).parents[1] / "contracts" / "openapi" / f"{name}.json"
    target.write_text(
        json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
