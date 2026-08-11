"""Application configuration.

Centralizes environment-driven settings so no module reaches into
``os.environ`` directly. Values here are intentionally simple for the
tonight MVP; secrets always come from the environment, never from source.
"""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = (
        "postgresql+psycopg://ffh:ffh_dev_password@localhost:5432/ffh"
    )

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
