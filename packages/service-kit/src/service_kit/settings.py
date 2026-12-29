from typing import Annotated, Literal

from pydantic import BeforeValidator, SecretStr


def unescape(value: object) -> object:
    raw = value.get_secret_value() if isinstance(value, SecretStr) else value
    return raw.replace("\\n", "\n") if isinstance(raw, str) else raw


Environment = Literal["local", "staging", "production"]
PublicKey = Annotated[str, BeforeValidator(unescape)]
PrivateKey = Annotated[SecretStr, BeforeValidator(unescape)]
