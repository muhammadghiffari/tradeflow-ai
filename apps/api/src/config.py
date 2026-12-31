"""All settings of the API and the worker. Nothing else reads the environment."""

import os
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

import httpx
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import make_url

from .private_mode import is_local, is_loopback

REPO = Path(__file__).resolve().parents[3]
TRACING = ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2")


class Settings(BaseSettings):
    # hide_input_in_errors: the text of a settings error would show the database password and the API key
    model_config = SettingsConfigDict(
        env_file=REPO / ".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True)

    DATABASE_URL: str  # postgresql+psycopg://tradeflow_app...; holds a password, so it has no default
    OWNER_DATABASE_URL: str | None = None  # only for src.migrate; the api and the worker run without it
    VALIDATION_RULES_PATH: str = "packages/db/validation_rules.json"
    # Where the web app is opened, separated by spaces. Only these may change data; https also makes the cookie Secure.
    WEB_ORIGINS: str = "http://localhost:3000 http://127.0.0.1:3000"
    NEW_USER_PASSWORD: SecretStr | None = None  # only for the create_user command; it asks when this is not set
    STORAGE_DIR: str = "storage"  # uploaded files; relative to the repository root, shared by the API and the worker
    CEISA_BASE_URL: str = "http://127.0.0.1:8006"  # the simulator
    CEISA_TIMEOUT: float = 15  # seconds; far below the lease of a job
    CEISA_RETRY_SECONDS: float = 5  # pause before customs is tried again; doubles each time
    CEISA_POLL_SECONDS: float = 5  # pause between two questions for the result

    PUBLIC_DEMO: bool = False  # anybody may start, each visitor in a company of their own; only with the stub provider
    EXTRACTION_PROVIDER: Literal["stub", "gemini", "ollama", "olmocr"] = "stub"  # ollama = private mode
    EXTRACT_LINE_ITEMS: bool = False
    OCR_INPUT_USD_PER_MILLION: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    OCR_OUTPUT_USD_PER_MILLION: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    BTKI_PATH: str = ""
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

    @property
    def web_origins(self) -> set[str]:
        return set(self.WEB_ORIGINS.split())

    @model_validator(mode="after")
    def _check_origins(self) -> Self:
        for origin in self.web_origins or {""}:
            url = urlsplit(origin)
            if origin != f"{url.scheme}://{url.netloc}" or not (
                    url.scheme == "https" or (url.scheme == "http" and is_loopback(url.hostname or ""))):
                raise ValueError("WEB_ORIGINS needs addresses like https://tradeflow.example, without a path; "
                                 "http is only for this computer")
        return self

    @model_validator(mode="after")
    def _check_provider(self) -> Self:
        if self.EXTRACTION_PROVIDER == "gemini" and not self.GEMINI_API_KEY:
            raise ValueError("EXTRACTION_PROVIDER=gemini needs GEMINI_API_KEY")
        if self.EXTRACTION_PROVIDER == "olmocr" and not self.OLMOCR_BASE_URL:
            raise ValueError("EXTRACTION_PROVIDER=olmocr needs OLMOCR_BASE_URL")
        if self.PUBLIC_DEMO and self.EXTRACTION_PROVIDER != "stub":
            raise ValueError("PUBLIC_DEMO needs EXTRACTION_PROVIDER=stub: strangers must not use a real model")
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
        for name in ("DATABASE_URL", "OWNER_DATABASE_URL"):
            if (url := getattr(self, name)) is None:
                continue
            hosts = _database_hosts(url)
            if os.environ.get("PGHOSTADDR") or os.environ.get("PGSERVICE") or not hosts or not all(map(is_local, hosts)):
                raise ValueError(f"private mode: {name} must name a database on this computer")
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
    """The one host of the database. Empty when it is not stated plainly: ?host=, ?hostaddr= and ?service= can name
    other or more hosts, and the driver tries them all."""
    parsed = make_url(url)
    if not parsed.host or {"host", "hostaddr", "service"} & set(parsed.query):
        return set()
    return {parsed.host}


settings = Settings()
