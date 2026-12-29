from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict
from service_kit.crypto import BlindIndex, FieldCipher, decode_key, load_cipher
from service_kit.platform import ServiceSettings

from payments.adapters.sources import NotiPagosFormat


class Settings(ServiceSettings):
    model_config = SettingsConfigDict(env_prefix="PAYMENTS_", extra="ignore")

    field_keys: SecretStr
    index_key: SecretStr
    google_project: str | None = None
    notipagos_format: NotiPagosFormat | None = None
    culqi_enabled: bool = False
    trust_client_ip_header: bool = False

    def cipher(self) -> FieldCipher:
        return load_cipher(self.field_keys.get_secret_value())

    def index(self) -> BlindIndex:
        return BlindIndex(decode_key(self.index_key.get_secret_value()))
