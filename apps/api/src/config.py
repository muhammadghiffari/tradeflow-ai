"""All settings of the API and the worker. Nothing else reads the environment."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO / ".env", env_file_encoding="utf-8", extra="ignore")

    DATABASE_URL: str  # postgresql+psycopg://...; holds a password, so it has no default
    VALIDATION_RULES_PATH: str = "packages/db/validation_rules.json"
    STORAGE_DIR: str = "storage"  # uploaded files; relative to the repository root, shared by the API and the worker


settings = Settings()
