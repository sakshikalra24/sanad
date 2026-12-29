from functools import lru_cache

import boto3
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    uploads_bucket: str = ""
    jobs_queue_url: str = ""
    gateway_url: str = ""
    agent_key: str = ""
    max_upload_bytes: int = 10_000_000


@lru_cache
def settings() -> Settings:
    return Settings()


@lru_cache
def aws(service: str):
    """boto3 finds credentials, region and AWS_ENDPOINT_URL (local stand-in) by itself."""
    return boto3.client(service)
