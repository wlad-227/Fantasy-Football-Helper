"""AnalysisService — the single orchestration point Streamlit calls.

Per the MVP prompt's "SERVICE LAYER": the UI never touches SQL, projection
formulas, or simulation logic directly. It calls
`analyze_week(league_id, roster_snapshot_id, season, week, as_of)` and
renders an `AnalysisResult`.

Orchestration order: identity/data lookup -> features -> projections ->
scoring/distributions -> lineup generation -> simulation -> recommendation
-> persistence -> explanation.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import RosterSnapshot
from app.db.repositories import (
    create_roster_snapshot,
    get_league_config,
    get_player_week_stats,
    get_player_week_stats_by_position,
    get_players_by_ids,
    get_roster_snapshot_players,
    save_lineup_recommendation,
    save_player_projection,
    save_projection_run,
)
from app.domain.entities import CanonicalPlayer, PlayerDistribution, Position
from app.domain.league import LeagueConfig, ScoringSettings
from app.domain.lineup import is_roster_sufficient
from app.explanations.deterministic import ExplanationResult, explain_recommendation
from app.optimizer.lineup_optimizer import OptimizationResult, optimize_lineup
from app.projections.baseline import project_player
from app.projections.schemas import BaselineConfig


class InsufficientRosterError(Exception):
    """Raised when a roster cannot form any legal lineup under the
    league's starting slots. Surfaced to the UI rather than crashing.
    """


@dataclass
class PlayerRow:
    player: CanonicalPlayer
    distribution: PlayerDistribution
    is_starter: bool
    slot: str | None
    is_opponent: bool


@dataclass
class LineupOption:
    label: str
    starters: list[tuple[str, CanonicalPlayer]]
    team_mean: float
    team_median: float
    team_p20: float
    team_p80: float
    win_probability: float | None
    expected_margin: float | None


@dataclass
class AnalysisResult:
    league_name: str
    season: int
    week: int
    projection_as_of: datetime
    model_version: str
    simulation_count: int
    random_seed: int

    recommended_lineup: LineupOption
    bench: list[CanonicalPlayer]
    alternatives: list[LineupOption]
    decision_impact_pp: float | None
    win_probability_available: bool
    opponent_lineup: list[CanonicalPlayer] | None

    player_rows: list[PlayerRow]
    reasons: list[str]
    warnings: list[str] = field(default_factory=list)


def _league_config_to_domain(model) -> LeagueConfig:
    return LeagueConfig(
        name=model.name,
        season=model.season,
        scoring=ScoringSettings(
            reception_points=model.reception_points,
            pass_yd_points=model.pass_yd_points,
            pass_td_points=model.pass_td_points,
            interception_points=model.interception_points,
            rush_yd_points=model.rush_yd_points,
            rush_td_points=model.rush_td_points,
            rec_yd_points=model.rec_yd_points,
            rec_td_points=model.rec_td_points,
            fumble_points=model.fumble_points,
        ),
        starting_slots=dict(model.starting_slots),
        bench_slots=model.bench_slots,
        league_type=model.league_type,
        platform=model.platform,
        team_count=model.team_count,
        superflex=model.superflex,
    )


def _to_canonical(player_row) -> CanonicalPlayer:
    return CanonicalPlayer(
        player_id=player_row.id,
        full_name=player_row.full_name,
        position=Position(player_row.position)
        if player_row.position in Position.__members__
        else None,
        nfl_team=player_row.nfl_team,
        gsis_id=player_row.gsis_id,
        active_status=player_row.active_status,
    )


def build_roster_snapshot(
    session: Session,
    *,
    league_id: uuid.UUID,
    fantasy_team_key: str,
    fantasy_opponent_team_key: str | None,
    season: int,
    week: int,
    user_player_ids: list[uuid.UUID],
    opponent_player_ids: list[uuid.UUID],
    as_of: datetime | None = None,
) -> RosterSnapshot:
    now = as_of or datetime.now(timezone.utc)
    return create_roster_snapshot(
        session,
        league_id=league_id,
        fantasy_team_key=fantasy_team_key,
        fantasy_opponent_team_key=fantasy_opponent_team_key,
        season=season,
        week=week,
        event_timestamp=now,
        as_of_timestamp=now,
        user_player_ids=user_player_ids,
        opponent_player_ids=opponent_player_ids,
    )


def _project_roster(
    session: Session,
    players: list[CanonicalPlayer],
    season: int,
    week: int,
    as_of: datetime,
    scoring: ScoringSettings,
    config: BaselineConfig,
    position_pool_cache: dict[str, list],
) -> dict[uuid.UUID, PlayerDistribution]:
    distributions: dict[uuid.UUID, PlayerDistribution] = {}
    for player in players:
        own_stats = get_player_week_stats(session, player.player_id)
        pos_key = player.position.value if player.position else "WR"
        if pos_key not in position_pool_cache:
            position_pool_cache[pos_key] = get_player_week_stats_by_position(session, pos_key)
        pool_stats = position_pool_cache[pos_key]
        distributions[player.player_id] = project_player(
            player, own_stats, pool_stats, season, week, as_of, scoring, config
        )
    return distributions


def _lineup_option(label: str, evaluation) -> LineupOption:
    return LineupOption(
        label=label,
        starters=list(evaluation.assignment.starters),
        team_mean=evaluation.team_summary.mean,
        team_median=evaluation.team_summary.median,
        team_p20=evaluation.team_summary.p20,
        team_p80=evaluation.team_summary.p80,
        win_probability=evaluation.win_probability,
        expected_margin=evaluation.expected_margin,
    )


def analyze_week(
    session: Session,
    league_id: uuid.UUID,
    roster_snapshot_id: uuid.UUID,
    season: int,
    week: int,
    as_of: datetime | None = None,
    simulation_count: int | None = None,
    random_seed: int | None = None,
) -> AnalysisResult:
    as_of = as_of or datetime.now(timezone.utc)
    simulation_count = simulation_count or settings.monte_carlo_draws
    random_seed = random_seed if random_seed is not None else settings.random_seed

    league_model = get_league_config(session, league_id)
    if league_model is None:
        raise ValueError(f"League config {league_id} not found")
    league = _league_config_to_domain(league_model)

    snapshot_players = get_roster_snapshot_players(session, roster_snapshot_id)
    player_ids = [sp.player_id for sp in snapshot_players]
    players_by_id = get_players_by_ids(session, player_ids)

    user_players = [
        _to_canonical(players_by_id[sp.player_id])
        for sp in snapshot_players
        if not sp.is_opponent
    ]
    opponent_players = [
        _to_canonical(players_by_id[sp.player_id])
        for sp in snapshot_players
        if sp.is_opponent
    ]

    if not is_roster_sufficient(user_players, league):
        raise InsufficientRosterError(
            "Your roster cannot fill this league's required starting slots "
            f"({league.starting_slots}). Add more players at the missing position(s)."
        )

    config = BaselineConfig()
    position_pool_cache: dict[str, list] = {}

    distributions = _project_roster(
        session, user_players, season, week, as_of, league.scoring, config, position_pool_cache
    )
    opponent_distributions = (
        _project_roster(
            session,
            opponent_players,
            season,
            week,
            as_of,
            league.scoring,
            config,
            position_pool_cache,
        )
        if opponent_players
        else {}
    )

    optimization: OptimizationResult = optimize_lineup(
        user_players,
        league,
        distributions,
        opponent_players or None,
        opponent_distributions or None,
        simulation_count,
        random_seed,
    )

    explanation: ExplanationResult = explain_recommendation(optimization, distributions)

    warnings = list(league.unsupported_slot_warnings()) + list(explanation.warnings)

    # --- Persistence -------------------------------------------------
    run = save_projection_run(
        session,
        league_id=league_id,
        roster_snapshot_id=roster_snapshot_id,
        season=season,
        week=week,
        projection_as_of_timestamp=as_of,
        model_version=config.model_version,
        simulation_count=simulation_count,
        random_seed=random_seed,
    )
    for player in user_players + opponent_players:
        dist = distributions.get(player.player_id) or opponent_distributions.get(player.player_id)
        if dist is None:
            continue
        save_player_projection(
            session,
            projection_run_id=run.id,
            player_id=player.player_id,
            component_projection=dist.component_projection.as_dict(),
            fantasy_mean=dist.fantasy_mean,
            fantasy_median=dist.fantasy_median,
            fantasy_p20=dist.fantasy_p20,
            fantasy_p80=dist.fantasy_p80,
            fantasy_std_dev=dist.fantasy_std_dev,
            confidence=dist.confidence,
        )

    recommended_option = _lineup_option("Recommended", optimization.recommended)
    alternative_options = [
        _lineup_option(f"Alternative {i + 1}", alt)
        for i, alt in enumerate(optimization.alternatives)
    ]

    save_lineup_recommendation(
        session,
        projection_run_id=run.id,
        recommended_lineup={
            "starters": [
                {"slot": slot, "player_id": str(p.player_id), "full_name": p.full_name}
                for slot, p in optimization.recommended.assignment.starters
            ]
        },
        bench={
            "players": [
                {"player_id": str(p.player_id), "full_name": p.full_name}
                for p in optimization.recommended.assignment.bench
            ]
        },
        win_probability=optimization.recommended.win_probability,
        expected_margin=optimization.recommended.expected_margin,
        alternative_lineups={
            "alternatives": [
                {
                    "starters": [
                        {"slot": slot, "player_id": str(p.player_id), "full_name": p.full_name}
                        for slot, p in alt.assignment.starters
                    ],
                    "win_probability": alt.win_probability,
                    "team_mean": alt.team_summary.mean,
                }
                for alt in optimization.alternatives
            ]
        },
        decision_impact_pp=optimization.decision_impact_pp,
        explanation={"reasons": explanation.reasons, "warnings": explanation.warnings},
    )

    player_rows: list[PlayerRow] = []
    recommended_ids = {p.player_id for _, p in optimization.recommended.assignment.starters}
    slot_by_player = {p.player_id: slot for slot, p in optimization.recommended.assignment.starters}
    for player in user_players:
        player_rows.append(
            PlayerRow(
                player=player,
                distribution=distributions[player.player_id],
                is_starter=player.player_id in recommended_ids,
                slot=slot_by_player.get(player.player_id),
                is_opponent=False,
            )
        )
    for player in opponent_players:
        dist = opponent_distributions.get(player.player_id)
        if dist is None:
            continue
        player_rows.append(
            PlayerRow(
                player=player,
                distribution=dist,
                is_starter=any(
                    player.player_id == p.player_id
                    for p in (optimization.opponent_lineup or [])
                ),
                slot=None,
                is_opponent=True,
            )
        )

    return AnalysisResult(
        league_name=league.name,
        season=season,
        week=week,
        projection_as_of=as_of,
        model_version=config.model_version,
        simulation_count=simulation_count,
        random_seed=random_seed,
        recommended_lineup=recommended_option,
        bench=list(optimization.recommended.assignment.bench),
        alternatives=alternative_options,
        decision_impact_pp=optimization.decision_impact_pp,
        win_probability_available=optimization.win_probability_available,
        opponent_lineup=optimization.opponent_lineup,
        player_rows=player_rows,
        reasons=explanation.reasons,
        warnings=warnings,
    )
