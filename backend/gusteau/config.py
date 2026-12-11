"""Settings loaded from environment variables (plus the repo-root .env during local development)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

from .errors import ConfigError

# Locally this picks up Gusteau/.env. In Azure the file doesn't exist and the values come from the
# Function App's environment variables. Existing env vars are never overridden.
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

RETRIEVAL_MODES = ("keyword", "vector", "hybrid", "hybrid_semantic")


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"Missing required environment variable {name} (see .env.example).")
    return value


def _optional(name: str, default: str) -> str:
    return os.environ.get(name, "").strip() or default


def _number(name: str, default: float, kind=int):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return kind(raw)
    except ValueError as exc:
        raise ConfigError(f"Environment variable {name} must be a number, got {raw!r}.") from exc


@dataclass(frozen=True)
class Settings:
    storage_connection_string: str
    recipes_container: str
    raw_container: str
    table_prefix: str

    search_endpoint: str
    search_api_key: str
    search_index_name: str
    retrieval_mode: str

    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_temperature: float
    llm_max_tokens: int
    llm_disable_thinking: bool

    # Speech to text. Off while asr_model is empty, and the site then uses the browser's own speech service.
    asr_base_url: str
    asr_api_key: str
    asr_model: str

    embedding_base_url: str
    embedding_api_key: str
    embedding_model: str
    embedding_dimensions: int
    embedding_batch_size: int

    chat_history_turns: int

    def table_name(self, kind: str) -> str:
        return f"{self.table_prefix}{kind}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    retrieval_mode = _optional("RETRIEVAL_MODE", "hybrid")
    if retrieval_mode not in RETRIEVAL_MODES:
        raise ConfigError(f"RETRIEVAL_MODE must be one of {', '.join(RETRIEVAL_MODES)}.")
    table_prefix = _optional("TABLE_PREFIX", "gusteau")
    if not table_prefix.isalnum() or not table_prefix[0].isalpha():
        raise ConfigError("TABLE_PREFIX must be letters/digits and start with a letter.")

    return Settings(
        storage_connection_string=_required("AZURE_STORAGE_CONNECTION_STRING"),
        recipes_container=_optional("CONTAINER_RECIPES", "recipes"),
        raw_container=_optional("CONTAINER_RECIPES_RAW", "recipes-raw"),
        table_prefix=table_prefix,
        search_endpoint=_required("AZURE_SEARCH_ENDPOINT"),
        search_api_key=_required("AZURE_SEARCH_API_KEY"),
        search_index_name=_optional("AZURE_SEARCH_INDEX_NAME", "gusteau-recipes"),
        retrieval_mode=retrieval_mode,
        llm_base_url=_required("LLM_API_BASE_URL").rstrip("/"),
        llm_api_key=_required("LLM_API_KEY"),
        llm_model=_required("LLM_MODEL"),
        llm_temperature=_number("LLM_TEMPERATURE", 0.2, float),
        llm_max_tokens=_number("LLM_MAX_TOKENS", 600),
        llm_disable_thinking=_optional("LLM_DISABLE_THINKING", "true").lower() in ("1", "true", "yes"),
        asr_base_url=_optional("ASR_API_BASE_URL", _required("LLM_API_BASE_URL")).rstrip("/"),
        asr_api_key=_optional("ASR_API_KEY", _required("LLM_API_KEY")),
        asr_model=_optional("ASR_MODEL", ""),
        embedding_base_url=_required("EMBEDDING_API_BASE_URL").rstrip("/"),
        embedding_api_key=_required("EMBEDDING_API_KEY"),
        embedding_model=_required("EMBEDDING_MODEL"),
        embedding_dimensions=_number("EMBEDDING_DIMENSIONS", 0) or int(_required("EMBEDDING_DIMENSIONS")),
        embedding_batch_size=max(1, _number("EMBEDDING_BATCH_SIZE", 16)),
        chat_history_turns=max(0, _number("CHAT_HISTORY_TURNS", 6)),
    )
