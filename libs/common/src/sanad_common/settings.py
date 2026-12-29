from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class CommonSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    database_url: str
    jwt_public_key: str
    log_level: str = "INFO"


@lru_cache
def common_settings() -> CommonSettings:
    return CommonSettings()
