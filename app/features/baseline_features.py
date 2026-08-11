"""Feature construction for the baseline projector.

Everything here operates on already-eligible historical games — the
no-look-ahead cutoff (season/week < target) is applied once, at the top of
this module, so nothing downstream can accidentally see the future.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.db.models import PlayerWeekStat
from app.domain.entities import StatComponents

_COMPONENT_FIELDS = (
    "pass_attempts",
    "pass_completions",
    "pass_yards",
    "pass_tds",
    "interceptions",
    "rush_attempts",
    "rush_yards",
    "rush_tds",
    "receptions",
    "targets",
    "receiving_yards",
    "receiving_tds",
    "fumbles_lost",
)


@dataclass(frozen=True)
class EligibleGame:
    season: int
    week: int
    components: StatComponents


def _row_to_components(row: PlayerWeekStat) -> StatComponents:
    return StatComponents(**{f: getattr(row, f) for f in _COMPONENT_FIELDS})


def eligible_games(
    stats: list[PlayerWeekStat], target_season: int, target_week: int
) -> list[EligibleGame]:
    """Historical games strictly before the target (season, week) —
    "a projection at time T may use only information whose event happened
    before T" translated to the season/week granularity tonight's baseline
    model operates at.
    """
    games = [
        EligibleGame(season=s.season, week=s.week, components=_row_to_components(s))
        for s in stats
        if (s.season < target_season) or (s.season == target_season and s.week < target_week)
    ]
    games.sort(key=lambda g: (g.season, g.week))
    return games


def _average(games: list[EligibleGame]) -> StatComponents:
    if not games:
        return StatComponents()
    sums = {f: 0.0 for f in _COMPONENT_FIELDS}
    for g in games:
        filled = g.components.filled()
        for f in _COMPONENT_FIELDS:
            sums[f] += getattr(filled, f) or 0.0
    n = len(games)
    return StatComponents(**{f: sums[f] / n for f in _COMPONENT_FIELDS})


def _exponential_weights(n: int, decay: float) -> list[float]:
    """Most-recent-first weights, decaying geometrically, normalized to sum
    to 1. `decay` in (0, 1]; 1.0 means equal weighting.
    """
    raw = [decay**i for i in range(n)]
    total = sum(raw)
    return [w / total for w in raw]


def recent_form(
    games: list[EligibleGame], n_games: int, decay: float = 0.85
) -> StatComponents:
    """Recency-weighted average over the last `n_games` eligible games."""
    recent = games[-n_games:]
    if not recent:
        return StatComponents()
    weights = _exponential_weights(len(recent), decay)
    # weights[] is most-recent-first; `recent` is oldest-first, so reverse.
    weighted_sums = {f: 0.0 for f in _COMPONENT_FIELDS}
    for weight, game in zip(reversed(weights), recent):
        filled = game.components.filled()
        for f in _COMPONENT_FIELDS:
            weighted_sums[f] += weight * (getattr(filled, f) or 0.0)
    return StatComponents(**weighted_sums)


def season_baseline(games: list[EligibleGame]) -> StatComponents:
    """Broader baseline: simple average over all eligible games (season(s)
    to date, or prior season if the current one hasn't started).
    """
    return _average(games)


def blend_components(
    recent: StatComponents, baseline: StatComponents, recent_weight: float
) -> StatComponents:
    baseline_weight = 1.0 - recent_weight
    r, b = recent.filled(), baseline.filled()
    blended = {
        f: recent_weight * (getattr(r, f) or 0.0) + baseline_weight * (getattr(b, f) or 0.0)
        for f in _COMPONENT_FIELDS
    }
    return StatComponents(**blended)


def shrink_to_prior(
    blended: StatComponents,
    sample_size: int,
    position_prior: StatComponents,
    full_confidence_games: int,
) -> StatComponents:
    """Shrink a small-sample blended projection toward a position-level
    prior so a rookie's one big game (or zero games) doesn't produce an
    absurd projection. Shrinkage weight -> 0 once `sample_size` reaches
    `full_confidence_games`.
    """
    if full_confidence_games <= 0:
        return blended
    trust = min(1.0, sample_size / full_confidence_games)
    b, p = blended.filled(), position_prior.filled()
    shrunk = {
        f: trust * (getattr(b, f) or 0.0) + (1 - trust) * (getattr(p, f) or 0.0)
        for f in _COMPONENT_FIELDS
    }
    return StatComponents(**shrunk)


def position_prior_from_pool(pool_games: list[EligibleGame]) -> StatComponents:
    """A position-level per-game prior, computed from every eligible game
    across all players at that position (used by the shrinkage step)."""
    return _average(pool_games)
