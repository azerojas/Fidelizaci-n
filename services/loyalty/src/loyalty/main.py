from fastapi import FastAPI
from service_kit.db import make_engine
from service_kit.platform import make_app, make_core

from loyalty.adapters.external.qr_tokens import SignedQrTokens
from loyalty.adapters.http.errors import ERRORS
from loyalty.adapters.http.network import router as network_router
from loyalty.adapters.http.routes import internal, router
from loyalty.adapters.http.security import Services
from loyalty.adapters.persistence.card_reader import SqlCardReader
from loyalty.adapters.persistence.network import network_factory
from loyalty.adapters.persistence.unit_of_work import unit_of_work_factory
from loyalty.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or get_settings()
    core = make_core(config)
    network_url = config.network_database_url or config.database_url
    network_engine = make_engine(network_url.get_secret_value(), config.pool_size)
    services = Services(
        uow=unit_of_work_factory(core.engine),
        cards=SqlCardReader(core.customer_engine),
        network=network_factory(network_engine),
        qr=SignedQrTokens(config.qr_private_key.get_secret_value()),
        access=core.access,
        internal=core.internal,
        internal_account=core.internal_account,
        limiter=core.limiter,
        read_branch=core.read_branch,
    )
    routers = [router, network_router, internal] if config.network_enabled else [router, internal]
    engines = (*core.engines, network_engine)
    return make_app("loyalty", config, services, engines, routers, ERRORS)
