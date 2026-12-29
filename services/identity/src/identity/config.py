from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from service_kit.publisher import PublisherSettings
from service_kit.settings import Environment, PrivateKey


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="IDENTITY_", env_file=".env", extra="ignore")

    environment: Environment = "production"
    database_url: SecretStr
    auth_database_url: SecretStr
    customer_database_url: SecretStr
    pool_size: int = Field(default=5, ge=1)
    access_token_private_key: PrivateKey
    access_token_issuer: str = "identity"
    access_token_audience: str = "fidelizacion"
    field_keys: SecretStr
    index_key: SecretStr
    messaging_provider: Literal["console"] | None = None
    turnstile_secret: SecretStr | None = None
    otp_daily_cap: int = Field(default=200, ge=1)
    skip_codes: bool = False
    trust_client_ip_header: bool = False
    otlp_endpoint: str | None = None

    @model_validator(mode="after")
    def local_only_shortcuts(self) -> Settings:
        if self.environment != "local":
            if self.skip_codes:
                raise ValueError("Los códigos solo se pueden desactivar en local")
            if self.messaging_provider in (None, "console"):
                raise ValueError("Falta configurar un proveedor real de SMS y correo")
            if self.turnstile_secret is None:
                raise ValueError("Falta la clave de Turnstile")
        return self


class IdentityPublisherSettings(PublisherSettings):
    model_config = SettingsConfigDict(env_prefix="IDENTITY_", env_file=".env", extra="ignore")


class CleanupSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="IDENTITY_", env_file=".env", extra="ignore")

    auth_database_url: SecretStr
    otlp_endpoint: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
