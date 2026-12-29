from datetime import date
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, StringConstraints

MAX_CENTS = 100_000_000
LINE = r"^[^\x00-\x1f\x7f]*$"
PARAGRAPH = r"^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f]*$"


def in_range[T: date](moment: T) -> T:
    if not 2000 <= moment.year < 2100:
        raise ValueError("date")
    return moment


Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=LINE)
]
Token = Annotated[str, StringConstraints(min_length=20, max_length=2048)]
Moment = Annotated[AwareDatetime, AfterValidator(in_range)]
Day = Annotated[date, AfterValidator(in_range)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)
