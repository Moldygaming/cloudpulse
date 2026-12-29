"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from pathlib import Path


def _default_db_path() -> str:
    data_dir = Path("/data")
    if data_dir.exists() and os.access(data_dir, os.W_OK):
        return str(data_dir / "cloudpulse.db")
    return str(Path.cwd() / "data" / "cloudpulse.db")


class Settings:
    DATABASE_PATH: str = os.getenv("DATABASE_PATH", _default_db_path())
    POLL_INTERVAL_MINUTES: int = max(
        5, int(os.getenv("POLL_INTERVAL_MINUTES", "30"))
    )
    FETCH_TIMEOUT_SECONDS: float = float(
        os.getenv("FETCH_TIMEOUT_SECONDS", "20")
    )
    MAX_CONCURRENT_FETCHES: int = max(
        1, int(os.getenv("MAX_CONCURRENT_FETCHES", "6"))
    )
    MAX_ITEMS_PER_SOURCE: int = max(
        10, int(os.getenv("MAX_ITEMS_PER_SOURCE", "50"))
    )
    FETCH_ON_STARTUP: bool = (
        os.getenv("FETCH_ON_STARTUP", "true").lower() not in {"0", "false", "no"}
    )
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()
    APP_HOST: str = os.getenv("APP_HOST", "0.0.0.0")
    APP_PORT: int = int(os.getenv("APP_PORT", "8080"))


settings = Settings()
