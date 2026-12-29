from functools import lru_cache

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from service_kit.platform import ServiceSettings
from service_kit.publisher import PublisherSettings
from service_kit.settings import PrivateKey


class Settings(ServiceSettings):
    model_config = SettingsConfigDict(env_prefix="LOYALTY_", env_file=".env", extra="ignore")

    qr_private_key: PrivateKey
    network_enabled: bool = False
    network_database_url: SecretStr | None = None

    @model_validator(mode="after")
    def network_has_its_own_role(self) -> Settings:
        if self.network_enabled and self.network_database_url is None:
            raise ValueError("La red de negocios necesita su propio rol de base de datos")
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
