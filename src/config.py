"""Environment loading and validation."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Load .env from project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _get_bool(key: str, default: bool = False) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _get_int(key: str, default: int) -> int:
    val = os.getenv(key)
    if val is None:
        return default
    try:
        return int(val)
    except ValueError:
        return default


@dataclass
class Settings:
    # Groq
    GROQ_API_KEY: Optional[str] = None
    GROQ_MODEL: str = "meta-llama/llama-4-maverick-17b-128e-instruct"

    # Tavily
    TAVILY_API_KEY: Optional[str] = None

    # App
    APP_TIMEZONE: str = "Asia/Tehran"
    APP_PORT: int = 8000
    LOG_LEVEL: str = "INFO"

    # RAG
    CHROMA_PERSIST_DIR: str = "./data/chroma"
    EMBEDDING_MODEL: str = "paraphrase-multilingual-MiniLM-L12-v2"
    RAG_COLLECTION: str = "company_knowledge"
    RAG_CHUNK_SIZE: int = 500
    RAG_CHUNK_OVERLAP: int = 50
    RAG_TOP_K: int = 4

    # Paths
    PROJECT_ROOT: Path = field(default_factory=lambda: PROJECT_ROOT)
    DATA_DIR: Path = field(default_factory=lambda: PROJECT_ROOT / "data")

    def missing_keys(self) -> list[str]:
        """Return a list of required keys that are missing for later steps."""
        missing = []
        if not self.GROQ_API_KEY:
            missing.append("GROQ_API_KEY (required from Step 3)")
        if not self.TAVILY_API_KEY:
            missing.append("TAVILY_API_KEY (required from Step 5)")
        return missing


def _load_settings() -> Settings:
    return Settings(
        GROQ_API_KEY=os.getenv("GROQ_API_KEY"),
        GROQ_MODEL=os.getenv("GROQ_MODEL", "meta-llama/llama-4-maverick-17b-128e-instruct"),
        TAVILY_API_KEY=os.getenv("TAVILY_API_KEY"),
        APP_TIMEZONE=os.getenv("APP_TIMEZONE", "Asia/Tehran"),
        APP_PORT=_get_int("APP_PORT", 8000),
        LOG_LEVEL=os.getenv("LOG_LEVEL", "INFO").upper(),
        CHROMA_PERSIST_DIR=os.getenv("CHROMA_PERSIST_DIR", "./data/chroma"),
        EMBEDDING_MODEL=os.getenv("EMBEDDING_MODEL", "paraphrase-multilingual-MiniLM-L12-v2"),
        RAG_COLLECTION=os.getenv("RAG_COLLECTION", "company_knowledge"),
        RAG_CHUNK_SIZE=_get_int("RAG_CHUNK_SIZE", 500),
        RAG_CHUNK_OVERLAP=_get_int("RAG_CHUNK_OVERLAP", 50),
        RAG_TOP_K=_get_int("RAG_TOP_K", 4),
    )


settings = _load_settings()