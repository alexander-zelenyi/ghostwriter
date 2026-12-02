from pydantic import AnyHttpUrl, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    telegram_bot_token: SecretStr
    telegram_owner_id: PositiveInt
    agent_base_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:8000")
    agent_api_token: SecretStr
