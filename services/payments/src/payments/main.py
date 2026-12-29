import httpx
from fastapi import FastAPI
from service_kit.platform import ErrorMap, make_app, make_core

from payments.adapters.routes import Tools, internal, router
from payments.adapters.secrets import GoogleSecrets, LocalSecrets
from payments.adapters.sources import AndroidSource, CulqiSource, NotiPagosSource
from payments.application import errors
from payments.application.ports import PaymentSource, SecretStore
from payments.config import Settings

ERRORS: ErrorMap = {
    errors.NotFound: (404, "not_found", "No encontrado"),
    errors.InvalidSource: (401, "invalid_source", "Origen no autorizado"),
    errors.InvalidState: (409, "invalid_state", "El pago ya fue resuelto"),
    errors.SelfAssignment: (403, "self_assignment", "No puedes asignarte un pago"),
    errors.SourceNotConfigured: (409, "source_not_configured", "Esta fuente no está habilitada"),
    errors.ProviderUnavailable: (503, "provider_unavailable", "El proveedor no responde"),
}


def create_app(
    settings: Settings | None = None, client: httpx.AsyncClient | None = None
) -> FastAPI:
    config = settings or Settings()
    http = client or httpx.AsyncClient()
    if config.environment != "local" and not config.google_project:
        raise ValueError("Falta el proyecto de Secret Manager")
    secrets: SecretStore = (
        GoogleSecrets(http, config.google_project) if config.google_project else LocalSecrets()
    )
    sources: dict[str, PaymentSource] = {"android": AndroidSource()}
    if config.notipagos_format:
        sources["notipagos"] = NotiPagosSource(secrets, config.notipagos_format)
    if config.culqi_enabled:
        sources["culqi"] = CulqiSource(secrets, http)
    core = make_core(config)
    app = make_app("payments", config, core, core.engines, [router, internal], ERRORS, http.aclose)
    app.state.tools = Tools(
        config.cipher(),
        config.index(),
        secrets,
        sources,
        http,
        config.trust_client_ip_header,
    )
    return app
