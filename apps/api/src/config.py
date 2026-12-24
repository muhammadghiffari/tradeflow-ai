"""All settings of the API and the worker. Nothing else reads the environment."""

import os
from pathlib import Path
from typing import Literal, Self

import httpx
from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import make_url

from .private_mode import is_local

REPO = Path(__file__).resolve().parents[3]
TRACING = ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2")


class Settings(BaseSettings):
    # hide_input_in_errors: the text of a settings error would show the database password and the API key
    model_config = SettingsConfigDict(
        env_file=REPO / ".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True)

    DATABASE_URL: str  # postgresql+psycopg://...; holds a password, so it has no default
    VALIDATION_RULES_PATH: str = "packages/db/validation_rules.json"
    STORAGE_DIR: str = "storage"  # uploaded files; relative to the repository root, shared by the API and the worker
    CEISA_BASE_URL: str = "http://127.0.0.1:8006"  # the simulator

    EXTRACTION_PROVIDER: Literal["stub", "gemini", "ollama", "olmocr"] = "stub"  # ollama = private mode
    EXTRACTION_TIMEOUT: float = 300  # seconds for one page; a small model on a laptop is slow
    GEMINI_API_KEY: SecretStr | None = None
    GEMINI_MODEL: str = "gemini-3.8-flash"
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "granite4:3b"
    OLLAMA_VISION: bool = False  # true only for a model that can read pictures
    OLMOCR_BASE_URL: str = ""  # OpenAI-compatible, for example http://127.0.0.1:8000/v1
    OLMOCR_MODEL: str = "allenai/olmOCR-2-7B-1025"
    OLMOCR_TYPED_MODEL: str = ""  # the v2 fine-tune, for typed pages only; empty = use OLMOCR_MODEL

    @property
    def private(self) -> bool:
        return self.EXTRACTION_PROVIDER == "ollama"

    @property
    def service_hosts(self) -> set[str]:
        return {_host(self.OLLAMA_BASE_URL), _host(self.CEISA_BASE_URL), *_database_hosts(self.DATABASE_URL)}

    @model_validator(mode="after")
    def _check_provider(self) -> Self:
        if self.EXTRACTION_PROVIDER == "gemini" and not self.GEMINI_API_KEY:
            raise ValueError("EXTRACTION_PROVIDER=gemini needs GEMINI_API_KEY")
        if self.EXTRACTION_PROVIDER == "olmocr" and not self.OLMOCR_BASE_URL:
            raise ValueError("EXTRACTION_PROVIDER=olmocr needs OLMOCR_BASE_URL")
        if self.private:
            self._check_private()
        return self

    def _check_private(self) -> None:
        for name in ("OLLAMA_BASE_URL", "CEISA_BASE_URL"):
            if not is_local(_host(getattr(self, name))):
                raise ValueError(f"private mode: {name} must be on this computer, for example http://127.0.0.1")
        if "cloud" in self.OLLAMA_MODEL.lower():
            raise ValueError("private mode: OLLAMA_MODEL is a cloud model, which runs on the servers of Ollama")
        # the database driver is native code that the guard in private_mode.py cannot see
        hosts = _database_hosts(self.DATABASE_URL)
        if os.environ.get("PGHOSTADDR") or os.environ.get("PGSERVICE") or not hosts or not all(map(is_local, hosts)):
            raise ValueError("private mode: DATABASE_URL must name a database on this computer")
        if on := [name for name in TRACING if os.environ.get(name, "").lower() not in {"", "0", "false"}]:
            raise ValueError(f"private mode: remove {', '.join(on)}; tracing sends data to LangSmith")


def _host(url: str) -> str:
    """Read with the parser of the HTTP client, so both agree on what the host is."""
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        return ""
    return parsed.host if parsed.scheme in {"http", "https"} else ""


def _database_hosts(url: str) -> set[str]:
    """Every host the driver may use, also from ?host= and ?hostaddr=. Empty when it is not stated plainly."""
    parts = conninfo_to_dict(make_url(url).set(drivername="postgresql").render_as_string(hide_password=False))
    if parts.get("service"):
        return set()
    hosts = {host for name in ("host", "hostaddr") for host in str(parts.get(name) or "").split(",")
             if parts.get(name)}
    return {"localhost" if host.startswith("/") else host for host in hosts}  # a path is a Unix socket


settings = Settings()
