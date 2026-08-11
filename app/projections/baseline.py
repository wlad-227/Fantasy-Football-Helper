"""BaselineComponentProjector v0.1 — a deliberately transparent, non-ML
projection model (MVP prompt "BASELINE PROJECTION MODEL").

The point of tonight's baseline is transparency, temporal correctness, and
a functioning decision loop, not best-in-class accuracy. Every step below
maps 1:1 onto the ten numbered steps in the MVP prompt.
"""
from __future__ import annotations

import statistics
from datetime import datetime

from app.db.models import PlayerWeekStat
from app.domain.entities import CanonicalPlayer, PlayerDistribution, StatComponents
from app.domain.league import ScoringSettings
from app.domain.scoring import score_components
from app.features.baseline_features import (
    EligibleGame,
    blend_components,
    eligible_games,
    position_prior_from_pool,
    recent_form,
    season_baseline,
    shrink_to_prior,
)
from app.projections.schemas import (
    BaselineConfig,
    MIN_OWN_GAMES_FOR_VOLATILITY,
    Z_P20,
    Z_P80,
)

#: A position-level empirical fallback used only when even the pooled
#: sample is too thin to compute a standard deviation (e.g. an empty demo
#: pool). Values are deliberately conservative round numbers, not fit to
#: data, and exist purely so the app never crashes on missing history.
_POSITION_FALLBACK_STD_DEV = {
    "QB": 7.0,
    "RB": 6.5,
    "WR": 6.0,
    "TE": 4.5,
}


def _per_game_fantasy_points(
    games: list[EligibleGame], scoring: ScoringSettings
) -> list[float]:
    return [score_components(g.components, scoring) for g in games]


def project_player(
    player: CanonicalPlayer,
    own_stats: list[PlayerWeekStat],
    position_pool_stats: list[PlayerWeekStat],
    target_season: int,
    target_week: int,
    as_of: datetime,
    scoring: ScoringSettings,
    config: BaselineConfig | None = None,
) -> PlayerDistribution:
    """Project one player's fantasy-point distribution for (target_season,
    target_week) using only games eligible before that week.

    `position_pool_stats` should be every observed weekly stat row across
    all rostered players sharing this player's position — used for the
    small-sample shrinkage prior and the volatility fallback.
    """
    config = config or BaselineConfig()

    own_eligible = eligible_games(own_stats, target_season, target_week)
    pool_eligible = eligible_games(position_pool_stats, target_season, target_week)

    # Steps 2-6: recent form, broader baseline, blend, shrink to prior.
    recent = recent_form(own_eligible, config.recent_form_games, config.recency_decay)
    baseline = season_baseline(own_eligible)
    blended = blend_components(recent, baseline, config.recent_form_weight)
    prior = position_prior_from_pool(pool_eligible)
    component_projection = shrink_to_prior(
        blended,
        sample_size=len(own_eligible),
        position_prior=prior,
        full_confidence_games=config.shrinkage_games_full_confidence,
    )

    # Steps 7-8: football components -> fantasy scoring.
    fantasy_mean = score_components(component_projection, scoring)

    # Step 9: volatility from eligible historical fantasy outcomes, with a
    # position-level empirical fallback when the player's own sample is thin.
    own_points = _per_game_fantasy_points(own_eligible, scoring)
    confidence: str
    data_warning: str | None = None

    if len(own_points) >= MIN_OWN_GAMES_FOR_VOLATILITY:
        std_dev = statistics.pstdev(own_points)
        confidence = "high" if len(own_points) >= config.shrinkage_games_full_confidence else "medium"
    else:
        pool_points = _per_game_fantasy_points(pool_eligible, scoring)
        if len(pool_points) >= MIN_OWN_GAMES_FOR_VOLATILITY:
            std_dev = statistics.pstdev(pool_points)
        else:
            pos_key = player.position.value if player.position else "WR"
            std_dev = _POSITION_FALLBACK_STD_DEV.get(pos_key, 6.0)
        confidence = "low"
        data_warning = (
            f"Only {len(own_points)} eligible historical game(s) for "
            f"{player.full_name}; volatility uses a position-level fallback "
            "and the projection is shrunk toward a position-average baseline."
        )

    if not own_eligible:
        data_warning = (
            f"No eligible historical games found for {player.full_name} as of "
            f"season {target_season} week {target_week}; projection is the "
            "position-average baseline only. Treat as low-confidence."
        )

    fantasy_p20 = max(0.0, fantasy_mean + Z_P20 * std_dev)
    fantasy_p80 = max(0.0, fantasy_mean + Z_P80 * std_dev)

    return PlayerDistribution(
        player_id=player.player_id,
        fantasy_mean=round(fantasy_mean, 2),
        fantasy_median=round(fantasy_mean, 2),  # symmetric-normal approximation; see README
        fantasy_p20=round(fantasy_p20, 2),
        fantasy_p80=round(fantasy_p80, 2),
        fantasy_std_dev=round(std_dev, 2),
        component_projection=component_projection,
        confidence=confidence,
        model_version=config.model_version,
        projection_as_of=as_of,
        data_warning=data_warning,
    )
