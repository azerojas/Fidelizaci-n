import json
from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from service_kit.publisher import PublisherSettings


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="IDENTITY_", env_file=".env", extra="ignore")

    environment: Literal["local", "staging", "production"] = "production"
    database_url: SecretStr
    auth_database_url: SecretStr
    customer_database_url: SecretStr
    pool_size: int = 5
    access_token_private_key: SecretStr
    access_token_issuer: str = "identity"
    access_token_audience: str = "fidelizacion"
    field_keys: SecretStr
    index_key: SecretStr
    messaging_provider: Literal["console"] | None = None
    turnstile_secret: SecretStr | None = None
    otp_daily_cap: int = 200
    trust_client_ip_header: bool = False
    otlp_endpoint: str | None = None

    @field_validator("access_token_private_key", mode="before")
    @classmethod
    def unescape(cls, value: str | SecretStr) -> str:
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        return raw.replace("\\n", "\n")

    @model_validator(mode="after")
    def local_only_shortcuts(self) -> Settings:
        if self.environment != "local":
            if self.messaging_provider in (None, "console"):
                raise ValueError("Falta configurar un proveedor real de SMS y correo")
            if self.turnstile_secret is None:
                raise ValueError("Falta la clave de Turnstile")
        return self

    def versioned_keys(self) -> dict[int, str]:
        raw = json.loads(self.field_keys.get_secret_value())
        return {int(version): key for version, key in raw.items()}


class IdentityPublisherSettings(PublisherSettings):
    model_config = SettingsConfigDict(env_prefix="IDENTITY_", env_file=".env", extra="ignore")


class CleanupSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="IDENTITY_", env_file=".env", extra="ignore")

    auth_database_url: SecretStr
    otlp_endpoint: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
