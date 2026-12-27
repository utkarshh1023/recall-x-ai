"""All configuration comes from environment variables / .env (see .env.example)."""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]
INSECURE_SECRET = "dev-only-secret-change-me-0123456789abcdef"  # noqa: S105 - rejected in production below


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ROOT / ".env", ".env"), extra="ignore", env_ignore_empty=True)

    environment: Literal["development", "test", "production"] = "development"
    secret_key: str = INSECURE_SECRET
    access_token_minutes: int = 30
    refresh_token_days: int = 14
    cors_origins: str = "http://localhost:5173"
    public_url: str = "http://localhost:5173"
    allow_registration: bool = True

    # "Lite mode" needs no servers: SQLite file + embedded Qdrant + in-process worker.
    database_url: str = f"sqlite:///{(ROOT / 'data' / 'recallx.db').as_posix()}"
    qdrant_url: str = ""  # empty => embedded Qdrant stored in data_dir/qdrant
    qdrant_api_key: str = ""
    redis_url: str = ""  # empty => in-memory rate limiting (single process only)
    data_dir: Path = ROOT / "data"
    inline_worker: bool = True

    max_upload_mb: int = 50
    max_pdf_pages: int = 1000
    max_audio_minutes: int = 180
    rate_limit_per_minute: int = 240
    auth_rate_limit_per_minute: int = 10

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    spacy_model: str = "en_core_web_sm"
    device: str = "auto"  # auto | cpu | cuda
    speech_model_dir: Path = ROOT / "models" / "speech"

    # LLM: extractive (no LLM) | ollama | openai_compatible
    llm_provider: Literal["extractive", "ollama", "openai_compatible"] = "extractive"
    llm_model: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_context_tokens: int = 8192
    llm_input_cost_per_mtok: float = 0.0
    llm_output_cost_per_mtok: float = 0.0

    # Retrieval. min_relevance is a cross-encoder logit calibrated in ml/evaluation.
    retrieval_candidates: int = 30
    context_chunks: int = 6
    min_relevance: float = -4.0

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "recallx@localhost"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @model_validator(mode="after")
    def _production_guard(self):
        if self.environment == "production" and (
            self.secret_key == INSECURE_SECRET or len(self.secret_key) < 32
        ):
            raise ValueError("SECRET_KEY must be a unique value of 32+ characters in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


def configure_logging() -> None:
    import logging
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    # Request lines of HTTP clients are noise, and would repeat internal addresses in the logs.
    for name in ("httpx", "httpx2", "httpcore", "sentence_transformers"):
        logging.getLogger(name).setLevel(logging.WARNING)
