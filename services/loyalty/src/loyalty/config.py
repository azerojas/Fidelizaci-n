from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from service_kit.publisher import PublisherSettings


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LOYALTY_", env_file=".env", extra="ignore")

    environment: Literal["local", "staging", "production"] = "production"
    database_url: SecretStr
    customer_database_url: SecretStr
    pool_size: int = 5
    access_token_issuer: str
    access_token_audience: str = "fidelizacion"
    access_token_public_key: str
    qr_private_key: SecretStr
    internal_issuer: str = "https://accounts.google.com"
    internal_audience: str
    internal_service_account: str
    internal_jwks_url: str = "https://www.googleapis.com/oauth2/v3/certs"
    internal_public_key: str | None = None
    internal_algorithm: Literal["RS256", "EdDSA"] = "RS256"
    otlp_endpoint: str | None = None

    @field_validator("access_token_public_key", "internal_public_key", mode="before")
    @classmethod
    def unescape(cls, value: str | None) -> str | None:
        return value.replace("\\n", "\n") if value else None

    @field_validator("qr_private_key", mode="before")
    @classmethod
    def unescape_secret(cls, value: str | SecretStr) -> str:
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        return raw.replace("\\n", "\n")

    @model_validator(mode="after")
    def only_local_uses_static_internal_key(self) -> Settings:
        if self.environment != "local" and (
            self.internal_public_key or self.internal_algorithm != "RS256"
        ):
            raise ValueError("La clave interna estática solo se permite en local")
        return self


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LOYALTY_", env_file=".env", extra="ignore")

    otlp_endpoint: str | None = None


class LoyaltyPublisherSettings(PublisherSettings):
    model_config = SettingsConfigDict(env_prefix="LOYALTY_", env_file=".env", extra="ignore")


class AuditorSettings(WorkerSettings):
    auditor_database_url: SecretStr


@lru_cache
def get_settings() -> Settings:
    return Settings()
