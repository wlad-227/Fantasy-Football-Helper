"""Config and lightweight schemas for the baseline projector.

Weights/constants live here in one config object rather than scattered
through `baseline.py`, per the MVP prompt's "keep weights/constants in a
config object, not scattered magic numbers."
"""
from __future__ import annotations

from dataclasses import dataclass

from app.config import settings

MODEL_NAME = "BaselineComponentProjector"
MODEL_VERSION = f"{MODEL_NAME} v0.1"

# z-scores for a standard normal distribution at the 20th/80th percentile.
Z_P20 = -0.8416
Z_P80 = 0.8416

MIN_OWN_GAMES_FOR_VOLATILITY = 3


@dataclass(frozen=True)
class BaselineConfig:
    recent_form_games: int = settings.recent_form_games
    recent_form_weight: float = settings.recent_form_weight
    recency_decay: float = 0.85
    shrinkage_games_full_confidence: int = settings.shrinkage_games_full_confidence
    model_version: str = MODEL_VERSION
