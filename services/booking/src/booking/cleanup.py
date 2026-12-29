from pydantic_settings import SettingsConfigDict
from service_kit.retention import CleanupSettings, main


class Settings(CleanupSettings):
    model_config = SettingsConfigDict(env_prefix="BOOKING_", extra="ignore")


if __name__ == "__main__":
    main("booking", Settings())
