from fastapi import FastAPI
from pydantic_settings import SettingsConfigDict
from service_kit.platform import ErrorMap, ServiceSettings, make_app, make_core

from engagement.adapters.routes import internal, router
from engagement.application import errors


class Settings(ServiceSettings):
    model_config = SettingsConfigDict(env_prefix="ENGAGEMENT_", extra="ignore")


ERRORS: ErrorMap = {
    errors.NotFound: (404, "not_found", "No encontrado"),
    errors.InvalidEndpoint: (422, "invalid_endpoint", "Navegador no compatible con avisos"),
    errors.InvalidReviewLink: (
        422,
        "invalid_review_link",
        "Ese enlace no es de Google Maps. Copia el que te da Google para pedir reseñas",
    ),
    errors.NearbyOnly: (
        422,
        "nearby_only",
        "La oferta cercana sale al momento, a 200, 250 o 300 metros",
    ),
    errors.OutsideHours: (
        409,
        "outside_hours",
        "Las ofertas solo salen entre las 9 a. m. y las 8 p. m.",
    ),
    errors.InvalidState: (409, "invalid_state", "La promoción ya terminó"),
}


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    core = make_core(config)
    return make_app("engagement", config, core, core.engines, [router, internal], ERRORS)
