class ApplicationError(Exception):
    pass


class TokenAlreadyUsed(ApplicationError):
    pass


class InvalidToken(ApplicationError):
    pass


class NoActiveProgram(ApplicationError):
    pass


class ProgramNotFound(ApplicationError):
    pass


class RewardNotFound(ApplicationError):
    pass


class VersionConflict(ApplicationError):
    pass


class ProgramKindChanged(ApplicationError):
    pass


class ActiveProgramExists(ApplicationError):
    pass


class SelfAssignment(ApplicationError):
    pass


class DailyLimitReached(ApplicationError):
    pass


class NothingToGrant(ApplicationError):
    pass


class BranchRequired(ApplicationError):
    pass
