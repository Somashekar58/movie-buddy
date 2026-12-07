"""Application configuration loaded from environment variables and .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"

load_dotenv(dotenv_path=ENV_PATH, override=False)


def _resolve_path(raw: str, default_rel: str) -> Path:
    val = (raw or default_rel).strip()
    path = Path(val)
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def _parse_bool(raw: str, default: bool) -> bool:
    if not raw:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for Movie Buddy."""

    project_root: Path
    data_file: Path
    processed_dir: Path
    processed_catalog_file: Path
    chroma_dir: Path
    model_cache_dir: Path
    static_dir: Path
    groq_api_key: str
    groq_model_fast: str
    groq_model_main: str
    groq_temperature: float
    groq_max_tokens: int
    groq_reasoning_effort: str
    groq_timeout_sec: float
    embedding_model: str
    chroma_collection: str
    top_k_results: int
    chroma_n_fetch: int
    session_stateless: bool
    app_env: str
    app_host: str
    app_port: int

    def has_groq_key(self) -> bool:
        """Return True when a non-empty Groq API key is configured."""
        return bool(self.groq_api_key.strip())


def get_settings() -> Settings:
    """Build and return runtime settings from environment variables."""
    processed_dir = _resolve_path(os.getenv("PROCESSED_DIR", ""), "data/processed")
    chroma_dir = _resolve_path(os.getenv("CHROMA_DIR", ""), "data/chroma")
    model_cache_dir = _resolve_path(os.getenv("MODEL_CACHE_DIR", ""), ".model_cache")

    return Settings(
        project_root=PROJECT_ROOT,
        data_file=PROJECT_ROOT / "data" / "movie_buddy_starter_3000.xlsx",
        processed_dir=processed_dir,
        processed_catalog_file=processed_dir / "catalog.json",
        chroma_dir=chroma_dir,
        model_cache_dir=model_cache_dir,
        static_dir=PROJECT_ROOT / "ui",
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        groq_model_fast=os.getenv("GROQ_MODEL_FAST", "llama-3.1-8b-instant").strip(),
        groq_model_main=os.getenv("GROQ_MODEL_MAIN", "openai/gpt-oss-20b").strip(),
        groq_temperature=float(os.getenv("GROQ_TEMPERATURE", "0.2")),
        groq_max_tokens=int(os.getenv("GROQ_MAX_TOKENS", "500")),
        groq_reasoning_effort=os.getenv("GROQ_REASONING_EFFORT", "low").strip(),
        groq_timeout_sec=float(os.getenv("GROQ_TIMEOUT_SEC", "15")),
        embedding_model=os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5").strip(),
        chroma_collection=os.getenv("CHROMA_COLLECTION", "movie_buddy_titles").strip(),
        top_k_results=int(os.getenv("TOP_K_RESULTS", "5")),
        chroma_n_fetch=int(os.getenv("CHROMA_N_FETCH", "200")),
        session_stateless=_parse_bool(os.getenv("SESSION_STATELESS", "true"), True),
        app_env=os.getenv("APP_ENV", "development").strip(),
        app_host=os.getenv("APP_HOST", "0.0.0.0").strip(),
        app_port=int(os.getenv("APP_PORT", "8000")),
    )
