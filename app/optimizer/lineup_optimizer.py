"""Lineup optimizer: enumerate legal lineups, simulate each, and pick the
best one (Architecture §8 / MVP prompt "LINEUP OPTIMIZER").

If an opponent roster is available the optimizer targets weekly win
probability (`argmax(lineup win_probability)`, the MVP's non-negotiable
rule #9); otherwise it falls back to projected mean and clearly marks win
probability as unavailable.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.domain.entities import CanonicalPlayer, PlayerDistribution
from app.domain.league import LeagueConfig
from app.domain.lineup import LineupAssignment, enumerate_legal_lineups
from app.simulation.monte_carlo import (
    SimPlayerInput,
    TeamScoreSummary,
    simulate_matchup,
)


@dataclass(frozen=True)
class LineupEvaluation:
    assignment: LineupAssignment
    team_summary: TeamScoreSummary
    win_probability: float | None
    expected_margin: float | None


@dataclass(frozen=True)
class OptimizationResult:
    recommended: LineupEvaluation
    alternatives: list[LineupEvaluation]
    decision_impact_pp: float | None
    win_probability_available: bool
    opponent_lineup: list[CanonicalPlayer] | None


def _to_sim_inputs(
    players: list[CanonicalPlayer], distributions: dict[UUID, PlayerDistribution]
) -> list[SimPlayerInput]:
    inputs = []
    for player in players:
        dist = distributions[player.player_id]
        inputs.append(
            SimPlayerInput(
                player_id=player.player_id,
                team=player.nfl_team,
                mean=dist.fantasy_mean,
                std_dev=dist.fantasy_std_dev,
            )
        )
    return inputs


def _dedupe_by_player_set(
    lineups: list[LineupAssignment],
) -> list[LineupAssignment]:
    """Slot labels can differ (e.g. a WR started "in FLEX" vs a direct WR
    slot) while the actual set of starting players is identical — that is
    the same decision, not a distinct alternative, so collapse duplicates.
    """
    seen: dict[frozenset, LineupAssignment] = {}
    for lineup in lineups:
        seen.setdefault(lineup.key(), lineup)
    return list(seen.values())


def _best_mean_lineup(
    lineups: list[LineupAssignment], distributions: dict[UUID, PlayerDistribution]
) -> LineupAssignment:
    return max(
        lineups,
        key=lambda a: sum(distributions[p.player_id].fantasy_mean for p in a.starter_players()),
    )


def optimize_lineup(
    user_roster: list[CanonicalPlayer],
    league: LeagueConfig,
    distributions: dict[UUID, PlayerDistribution],
    opponent_roster: list[CanonicalPlayer] | None,
    opponent_distributions: dict[UUID, PlayerDistribution] | None,
    simulation_count: int,
    random_seed: int,
) -> OptimizationResult:
    user_lineups = _dedupe_by_player_set(enumerate_legal_lineups(user_roster, league))
    if not user_lineups:
        raise ValueError(
            "No legal lineup can be formed from this roster under the "
            "league's starting slots — check the roster has enough "
            "players at each required position."
        )

    opponent_sim_inputs: list[SimPlayerInput] | None = None
    opponent_lineup_players: list[CanonicalPlayer] | None = None
    win_prob_available = False

    if opponent_roster and opponent_distributions:
        opponent_lineups = _dedupe_by_player_set(
            enumerate_legal_lineups(opponent_roster, league)
        )
        if opponent_lineups:
            best_opponent = _best_mean_lineup(opponent_lineups, opponent_distributions)
            opponent_lineup_players = best_opponent.starter_players()
            opponent_sim_inputs = _to_sim_inputs(
                opponent_lineup_players, opponent_distributions
            )
            win_prob_available = True

    evaluations: list[LineupEvaluation] = []
    for assignment in user_lineups:
        starters = assignment.starter_players()
        sim_inputs = _to_sim_inputs(starters, distributions)
        sim_result = simulate_matchup(
            sim_inputs, opponent_sim_inputs, simulation_count, random_seed
        )
        evaluations.append(
            LineupEvaluation(
                assignment=assignment,
                team_summary=sim_result.user_summary,
                win_probability=sim_result.win_probability,
                expected_margin=sim_result.expected_margin,
            )
        )

    if win_prob_available:
        evaluations.sort(key=lambda e: (e.win_probability, e.team_summary.mean), reverse=True)
    else:
        evaluations.sort(key=lambda e: e.team_summary.mean, reverse=True)

    recommended = evaluations[0]
    alternatives = evaluations[1:4]

    decision_impact_pp: float | None = None
    if win_prob_available and alternatives and recommended.win_probability is not None:
        best_alt_wp = alternatives[0].win_probability or 0.0
        decision_impact_pp = round((recommended.win_probability - best_alt_wp) * 100, 2)

    return OptimizationResult(
        recommended=recommended,
        alternatives=alternatives,
        decision_impact_pp=decision_impact_pp,
        win_probability_available=win_prob_available,
        opponent_lineup=opponent_lineup_players,
    )
