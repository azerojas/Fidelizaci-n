from service_kit.platform import ErrorMap

from loyalty.application import errors as application
from loyalty.domain import errors as domain

ERRORS: ErrorMap = {
    application.InvalidToken: (422, "invalid_token", "El QR venció o no es válido"),
    application.TokenAlreadyUsed: (409, "token_used", "El QR ya fue usado"),
    application.NoActiveProgram: (409, "no_active_program", "No hay un programa activo"),
    application.LogoNotFound: (404, "not_found", "No encontrado"),
    application.InvalidImage: (
        422,
        "invalid_image",
        "No pudimos leer esa imagen. Usa un PNG, JPG o WebP.",
    ),
    application.ProgramNotFound: (404, "not_found", "No encontrado"),
    application.RewardNotFound: (404, "not_found", "No encontrado"),
    application.VersionConflict: (409, "version_conflict", "El programa cambió; vuelve a cargarlo"),
    application.ProgramKindChanged: (
        409,
        "kind_changed",
        "Crea otro programa para cambiar el tipo",
    ),
    application.ActiveProgramExists: (409, "active_program_exists", "Ya hay un programa activo"),
    application.SelfAssignment: (403, "self_assignment", "No puedes operar tu propia tarjeta"),
    application.DailyLimitReached: (409, "daily_limit", "El cliente alcanzó el límite de hoy"),
    application.NothingToGrant: (422, "not_eligible", "El monto no genera sellos"),
    application.BranchRequired: (403, "branch_required", "El usuario no tiene sucursal"),
    application.AgreementNotFound: (404, "not_found", "No encontrado"),
    application.AgreementExists: (409, "agreement_exists", "Ya existe un acuerdo con ese negocio"),
    application.ExposureExceeded: (409, "exposure_exceeded", "Se alcanzó el límite del acuerdo"),
    application.DebtNotFound: (404, "not_found", "No encontrado"),
    domain.InsufficientBalance: (409, "insufficient_balance", "Saldo insuficiente"),
    domain.AmountRequired: (422, "amount_required", "Este programa necesita el monto"),
}
