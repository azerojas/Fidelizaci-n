from service_kit.platform import ErrorMap

from identity.application import errors as application
from identity.domain import errors as domain

ERRORS: ErrorMap = {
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
    application.DeliveryFailed: (
        503,
        "delivery_failed",
        "No pudimos enviar el código. Vuelve a intentarlo en unos minutos.",
    ),
    domain.InvalidPhone: (422, "invalid_phone", "Escribe un celular peruano válido"),
    domain.WeakPassword: (422, "weak_password", "Usa al menos 12 caracteres difíciles de adivinar"),
    domain.WeakPin: (422, "weak_pin", "Usa un PIN de 6 dígitos sin secuencias"),
}
