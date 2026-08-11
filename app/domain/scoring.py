"""Pure fantasy-scoring engine.

Football-stat components are projected/observed first; this module is the
only place that turns them into fantasy points using a `LeagueConfig`.
Vendor fantasy-point fields (e.g. nflverse's `fantasy_points_ppr`) are
never treated as canonical truth — see MVP prompt rule #7.
"""
from __future__ import annotations

from app.domain.entities import StatComponents
from app.domain.league import ScoringSettings


def score_components(stats: StatComponents, scoring: ScoringSettings) -> float:
    """Compute fantasy points for one player-game (or projected-game) worth
    of stat components. Unknown (``None``) components contribute 0 to the
    total — this is the single deliberate point where "unknown" becomes
    "0 points", since a component that never happened and a component we
    never observed score identically once the game is final.
    """
    filled = stats.filled()
    points = 0.0
    points += (filled.pass_yards or 0.0) * scoring.pass_yd_points
    points += (filled.pass_tds or 0.0) * scoring.pass_td_points
    points += (filled.interceptions or 0.0) * scoring.interception_points
    points += (filled.rush_yards or 0.0) * scoring.rush_yd_points
    points += (filled.rush_tds or 0.0) * scoring.rush_td_points
    points += (filled.receptions or 0.0) * scoring.reception_points
    points += (filled.receiving_yards or 0.0) * scoring.rec_yd_points
    points += (filled.receiving_tds or 0.0) * scoring.rec_td_points
    points += (filled.fumbles_lost or 0.0) * scoring.fumble_points
    return round(points, 3)
