from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Legal Knowledge Graph API"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    backend_url: str = "http://localhost:8000"

    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_username: str = "neo4j"
    neo4j_password: str = "neo4j"
    neo4j_database: str = "neo4j"

    gemini_api_key: Optional[str] = None
    gemini_model: str = "gemini-2.5-pro"
    llm_enabled: bool = True
    use_heuristic_fallback: bool = True

    vector_dimensions: int = 384
    provision_vector_index_name: str = "provision_embedding_index"
    rule_vector_index_name: str = "rule_embedding_index"

    request_timeout_seconds: int = 60
    bootstrap_schema_on_startup: bool = False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
