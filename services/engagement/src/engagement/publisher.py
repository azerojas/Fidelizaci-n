from pydantic_settings import SettingsConfigDict
from service_kit.publisher import PublisherSettings, main


class Settings(PublisherSettings):
    model_config = SettingsConfigDict(env_prefix="ENGAGEMENT_", extra="ignore")


if __name__ == "__main__":
    main("engagement", Settings())
