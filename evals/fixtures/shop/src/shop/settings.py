"""The shop's settings: the only place configuration is read."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SHOP_", env_file=".env")

    rates_url: str = Field(
        default="https://rates.example.com",
        description="Base URL of the exchange-rate service",
    )
    rates_api_key: SecretStr = Field(
        default=SecretStr(""), description="API key for the exchange-rate service"
    )
    timeout_s: float = Field(default=5.0, description="HTTP timeout in seconds")
