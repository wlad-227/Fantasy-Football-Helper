"""Monte Carlo matchup simulation.

Implements the V1 architecture's simplified correlation approach (§7):
rather than a full player-by-player correlation matrix, each team gets one
shared per-draw "shock" so same-team player outcomes aren't treated as
perfectly independent. This is intentionally lightweight for tonight — a
real correlation model is future work.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import numpy as np

#: Fraction of a player's variance attributed to a shared team shock rather
#: than idiosyncratic outcome. Not fit to data — a documented, deliberately
#: modest constant for tonight's simplified correlation model.
TEAM_SHOCK_VARIANCE_FRACTION = 0.15


@dataclass(frozen=True)
class SimPlayerInput:
    player_id: UUID
    team: str | None
    mean: float
    std_dev: float


@dataclass(frozen=True)
class TeamScoreSummary:
    mean: float
    median: float
    p20: float
    p80: float


@dataclass(frozen=True)
class MatchupSimulationResult:
    user_draws: np.ndarray
    opponent_draws: np.ndarray | None
    user_summary: TeamScoreSummary
    opponent_summary: TeamScoreSummary | None
    win_probability: float | None
    tie_probability: float | None
    expected_margin: float | None
    simulation_count: int
    random_seed: int


def _simulate_lineup_draws(
    players: list[SimPlayerInput], rng: np.random.Generator, n_draws: int
) -> np.ndarray:
    if not players:
        return np.zeros(n_draws)

    teams = sorted({p.team or "UNKNOWN" for p in players})
    team_shocks = {team: rng.standard_normal(n_draws) for team in teams}

    rho = TEAM_SHOCK_VARIANCE_FRACTION
    idiosyncratic_weight = float(np.sqrt(1 - rho))
    shared_weight = float(np.sqrt(rho))

    total = np.zeros(n_draws)
    for player in players:
        idiosyncratic = rng.standard_normal(n_draws)
        team_shock = team_shocks[player.team or "UNKNOWN"]
        z = idiosyncratic_weight * idiosyncratic + shared_weight * team_shock
        draws = player.mean + player.std_dev * z
        total += np.clip(draws, a_min=0.0, a_max=None)
    return total


def _summarize(draws: np.ndarray) -> TeamScoreSummary:
    return TeamScoreSummary(
        mean=float(np.mean(draws)),
        median=float(np.median(draws)),
        p20=float(np.percentile(draws, 20)),
        p80=float(np.percentile(draws, 80)),
    )


def simulate_matchup(
    user_players: list[SimPlayerInput],
    opponent_players: list[SimPlayerInput] | None,
    simulation_count: int,
    random_seed: int,
) -> MatchupSimulationResult:
    """Simulate the user's lineup (and, if provided, the opponent's) for
    `simulation_count` draws using a fixed `random_seed` for reproducibility.
    """
    rng = np.random.default_rng(random_seed)
    user_draws = _simulate_lineup_draws(user_players, rng, simulation_count)
    user_summary = _summarize(user_draws)

    if not opponent_players:
        return MatchupSimulationResult(
            user_draws=user_draws,
            opponent_draws=None,
            user_summary=user_summary,
            opponent_summary=None,
            win_probability=None,
            tie_probability=None,
            expected_margin=None,
            simulation_count=simulation_count,
            random_seed=random_seed,
        )

    opponent_draws = _simulate_lineup_draws(opponent_players, rng, simulation_count)
    opponent_summary = _summarize(opponent_draws)

    win_probability = float(np.mean(user_draws > opponent_draws))
    tie_probability = float(np.mean(user_draws == opponent_draws))
    expected_margin = float(np.mean(user_draws - opponent_draws))

    return MatchupSimulationResult(
        user_draws=user_draws,
        opponent_draws=opponent_draws,
        user_summary=user_summary,
        opponent_summary=opponent_summary,
        win_probability=win_probability,
        tie_probability=tie_probability,
        expected_margin=expected_margin,
        simulation_count=simulation_count,
        random_seed=random_seed,
    )
