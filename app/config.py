"""Application configuration.

Centralizes environment-driven settings so no module reaches into
``os.environ`` directly. Values here are intentionally simple for the
tonight MVP; secrets always come from the environment, never from source.
"""
from __future__ import annotations

import re

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: Matches only the scheme of a Postgres URL that has no explicit SQLAlchemy
#: driver (i.e. no "+driver" part). Managed hosts like Railway, Heroku, and
#: Render hand out `postgresql://...` or the legacy `postgres://...`, both of
#: which SQLAlchemy resolves to psycopg2 — a driver this project does not
#: install (it uses psycopg 3). Left unrewritten, the app and Alembic both
#: die at startup with ModuleNotFoundError: psycopg2 / NoSuchModuleError.
_BARE_POSTGRES_SCHEME = re.compile(r"^postgres(?:ql)?://")


def normalize_database_url(url: str) -> str:
    """Force a Postgres URL onto the psycopg 3 driver this project installs.

    Everything after the scheme (credentials, host, port, database, and any
    query string such as ``?sslmode=require``) is preserved verbatim. URLs
    that already name a driver — including ``postgresql+psycopg://`` — are
    returned unchanged, as are non-Postgres URLs.
    """
    if not url:
        return url
    return _BARE_POSTGRES_SCHEME.sub("postgresql+psycopg://", url, count=1)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = (
        "postgresql+psycopg://ffh:ffh_dev_password@localhost:5432/ffh"
    )

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        return normalize_database_url(value)

    # Simulation
    monte_carlo_draws: int = 10_000
    random_seed: int = 42

    # Baseline projection model
    baseline_model_version: str = "BaselineComponentProjector v0.1"
    recent_form_games: int = 5
    recent_form_weight: float = 0.6
    season_baseline_weight: float = 0.4
    shrinkage_games_full_confidence: int = 8

    # Ingestion
    demo_data_dir: str = "data/demo"
    nflverse_default_seasons: list[int] = [2025]

    log_level: str = "INFO"


settings = Settings()
