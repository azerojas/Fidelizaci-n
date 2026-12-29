from pydantic_settings import BaseSettings, SettingsConfigDict
from service_kit.settings import Environment, PublicKey


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GATEWAY_", extra="ignore")

    environment: Environment = "production"
    identity_url: str
    loyalty_url: str
    payments_url: str
    booking_url: str
    engagement_url: str
    allowed_origins: list[str]
    access_token_public_key: PublicKey
    access_token_issuer: str = "identity"
    access_token_audience: str = "fidelizacion"
    client_ip_header: str | None = None
    use_iam: bool = True
    otlp_endpoint: str | None = None

    def services(self) -> dict[str, str]:
        return {
            "identity": self.identity_url,
            "loyalty": self.loyalty_url,
            "payments": self.payments_url,
            "booking": self.booking_url,
            "engagement": self.engagement_url,
        }
