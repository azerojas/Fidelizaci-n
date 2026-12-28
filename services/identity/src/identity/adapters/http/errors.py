from fastapi import FastAPI, Request, Response
from service_kit.errors import problem

from identity.application import errors as application
from identity.domain import errors as domain

MAPPING: dict[type[Exception], tuple[int, str, str]] = {
    application.AuthenticationFailed: (
        401,
        "authentication_failed",
        "Datos incorrectos o vencidos",
    ),
    application.InvalidInvitation: (401, "invalid_invitation", "Código incorrecto o vencido"),
    application.NotFound: (404, "not_found", "No encontrado"),
    application.NotAllowed: (403, "forbidden", "Sin permiso"),
    application.EmailUnavailable: (409, "email_unavailable", "Ese correo no está disponible"),
    application.HumanCheckFailed: (403, "human_check_failed", "No se pudo verificar la solicitud"),
    domain.InvalidPhone: (422, "invalid_phone", "Escribe un celular peruano válido"),
    domain.WeakPassword: (422, "weak_password", "Usa al menos 12 caracteres difíciles de adivinar"),
    domain.WeakPin: (422, "weak_pin", "Usa un PIN de 6 dígitos sin secuencias"),
}


def install_domain_errors(app: FastAPI) -> None:
    async def handle(_: Request, exc: Exception) -> Response:
        return problem(*MAPPING[type(exc)])

    for error in MAPPING:
        app.add_exception_handler(error, handle)
