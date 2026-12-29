from fastapi import FastAPI
from pydantic_settings import SettingsConfigDict
from service_kit.platform import ErrorMap, ServiceSettings, make_app, make_core

from booking.adapters.routes import internal, router
from booking.application import errors


class Settings(ServiceSettings):
    model_config = SettingsConfigDict(env_prefix="BOOKING_", extra="ignore")


ERRORS: ErrorMap = {
    errors.NotFound: (404, "not_found", "No encontrado"),
    errors.SlotTaken: (409, "slot_taken", "Ese horario acaba de ocuparse"),
    errors.SlotUnavailable: (422, "slot_unavailable", "Ese horario no está disponible"),
    errors.InvalidState: (409, "invalid_state", "La cita no admite ese cambio"),
    errors.TooManyBookings: (409, "too_many_bookings", "Tienes demasiadas citas pendientes"),
}


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    core = make_core(config)
    return make_app("booking", config, core, core.engines, [router, internal], ERRORS)
