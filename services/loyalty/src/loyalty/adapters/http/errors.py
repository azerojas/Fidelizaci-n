from fastapi import FastAPI, Request, Response
from service_kit.errors import problem

from loyalty.application import errors as application
from loyalty.domain import errors as domain

MAPPING: dict[type[Exception], tuple[int, str, str]] = {
    application.InvalidToken: (422, "invalid_token", "El QR venció o no es válido"),
    application.TokenAlreadyUsed: (409, "token_used", "El QR ya fue usado"),
    application.NoActiveProgram: (409, "no_active_program", "No hay un programa activo"),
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
    domain.InsufficientBalance: (409, "insufficient_balance", "Saldo insuficiente"),
    domain.AmountRequired: (422, "amount_required", "Este programa necesita el monto"),
}


def install_domain_errors(app: FastAPI) -> None:
    async def handle(_: Request, exc: Exception) -> Response:
        return problem(*MAPPING[type(exc)])

    for error in MAPPING:
        app.add_exception_handler(error, handle)
