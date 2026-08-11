"""Repository helpers, including the temporal "as of" query pattern that
every future mutable-context table must follow (MVP prompt "Phase 1
Foundation" §B, Architecture §3.4).

The rule: for a requested `as_of` timestamp, only rows with
`as_of_timestamp <= as_of` are visible. A row inserted "in the future"
relative to the query must never leak into a historical reconstruction.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.db.models import (
    LeagueConfigModel,
    LineupRecommendation,
    Player,
    PlayerExternalId,
    PlayerProjection,
    PlayerWeekStat,
    ProjectionRun,
    RosterSnapshot,
    RosterSnapshotPlayer,
)

T = TypeVar("T")


def latest_as_of(
    session: Session,
    model: type[T],
    as_of_column: InstrumentedAttribute,
    as_of: datetime,
    **filters: Any,
) -> T | None:
    """Generic "latest eligible row" query: the most recent row matching
    `filters` whose `as_of_column <= as_of`. This is the reusable
    temporal-store primitive — every mutable-context table (rosters today;
    injuries/odds/weather in V1) should route through this rather than
    reimplementing the cutoff logic.
    """
    stmt = select(model)
    for key, value in filters.items():
        stmt = stmt.where(getattr(model, key) == value)
    stmt = stmt.where(as_of_column <= as_of).order_by(as_of_column.desc()).limit(1)
    return session.execute(stmt).scalar_one_or_none()


def get_roster_snapshot_as_of(
    session: Session,
    league_id: uuid.UUID,
    fantasy_team_key: str,
    season: int,
    week: int,
    as_of: datetime,
) -> RosterSnapshot | None:
    return latest_as_of(
        session,
        RosterSnapshot,
        RosterSnapshot.as_of_timestamp,
        as_of,
        league_id=league_id,
        fantasy_team_key=fantasy_team_key,
        season=season,
        week=week,
    )


def upsert_player_by_gsis(
    session: Session,
    *,
    gsis_id: str | None,
    full_name: str,
    first_name: str | None,
    last_name: str | None,
    position: str | None,
    nfl_team: str | None,
    active_status: str | None,
) -> Player:
    """Idempotent player upsert keyed on gsis_id when present. This is the
    ingestion-side counterpart to the identity resolver: ingestion always
    knows the provider ID, so it can upsert directly rather than going
    through fuzzy resolution.
    """
    player: Player | None = None
    if gsis_id:
        player = session.execute(
            select(Player).where(Player.gsis_id == gsis_id)
        ).scalar_one_or_none()

    if player is None:
        player = Player(
            gsis_id=gsis_id,
            full_name=full_name,
            first_name=first_name,
            last_name=last_name,
            position=position,
            nfl_team=nfl_team,
            active_status=active_status,
        )
        session.add(player)
        session.flush()
    else:
        player.full_name = full_name
        player.first_name = first_name
        player.last_name = last_name
        player.position = position
        player.nfl_team = nfl_team
        player.active_status = active_status

    if gsis_id:
        existing_ext = session.execute(
            select(PlayerExternalId).where(
                PlayerExternalId.provider == "nflverse",
                PlayerExternalId.external_id == gsis_id,
            )
        ).scalar_one_or_none()
        if existing_ext is None:
            session.add(
                PlayerExternalId(
                    player_id=player.id, provider="nflverse", external_id=gsis_id
                )
            )

    return player


def upsert_player_week_stat(session: Session, **fields: Any) -> PlayerWeekStat:
    """Idempotent upsert keyed on (player_id, season, week, source)."""
    existing = session.execute(
        select(PlayerWeekStat).where(
            PlayerWeekStat.player_id == fields["player_id"],
            PlayerWeekStat.season == fields["season"],
            PlayerWeekStat.week == fields["week"],
            PlayerWeekStat.source == fields["source"],
        )
    ).scalar_one_or_none()
    if existing is None:
        row = PlayerWeekStat(**fields)
        session.add(row)
        return row
    for key, value in fields.items():
        setattr(existing, key, value)
    return existing


def get_league_config(session: Session, league_id: uuid.UUID) -> LeagueConfigModel | None:
    return session.get(LeagueConfigModel, league_id)


def get_players_by_ids(session: Session, player_ids: list[uuid.UUID]) -> dict[uuid.UUID, Player]:
    if not player_ids:
        return {}
    rows = session.execute(select(Player).where(Player.id.in_(player_ids))).scalars().all()
    return {row.id: row for row in rows}


def get_or_create_league_config(
    session: Session, *, name: str, season: int, **fields: Any
) -> LeagueConfigModel:
    existing = session.execute(
        select(LeagueConfigModel).where(
            LeagueConfigModel.name == name, LeagueConfigModel.season == season
        )
    ).scalar_one_or_none()
    if existing:
        return existing
    row = LeagueConfigModel(name=name, season=season, **fields)
    session.add(row)
    session.flush()
    return row


def create_roster_snapshot(
    session: Session,
    *,
    league_id: uuid.UUID,
    fantasy_team_key: str,
    fantasy_opponent_team_key: str | None,
    season: int,
    week: int,
    event_timestamp: datetime,
    as_of_timestamp: datetime,
    user_player_ids: list[uuid.UUID],
    opponent_player_ids: list[uuid.UUID],
) -> RosterSnapshot:
    snapshot = RosterSnapshot(
        league_id=league_id,
        fantasy_team_key=fantasy_team_key,
        fantasy_opponent_team_key=fantasy_opponent_team_key,
        season=season,
        week=week,
        event_timestamp=event_timestamp,
        as_of_timestamp=as_of_timestamp,
    )
    session.add(snapshot)
    session.flush()

    for pid in user_player_ids:
        session.add(
            RosterSnapshotPlayer(
                roster_snapshot_id=snapshot.id,
                player_id=pid,
                roster_status="bench",
                is_opponent=False,
            )
        )
    for pid in opponent_player_ids:
        session.add(
            RosterSnapshotPlayer(
                roster_snapshot_id=snapshot.id,
                player_id=pid,
                roster_status="bench",
                is_opponent=True,
            )
        )
    session.flush()
    return snapshot


def get_player_week_stats(session: Session, player_id: uuid.UUID) -> list[PlayerWeekStat]:
    """All observed weekly stat rows for a player, across sources/seasons.
    Eligibility filtering (season/week cutoff, as-of) is the caller's job —
    see `app.features.baseline_features`.
    """
    stmt = select(PlayerWeekStat).where(PlayerWeekStat.player_id == player_id)
    return list(session.execute(stmt).scalars().all())


def get_player_week_stats_by_position(
    session: Session, position: str
) -> list[PlayerWeekStat]:
    """Every observed weekly stat row for players at `position`, used to
    build the position-level prior/volatility fallback pool.
    """
    stmt = (
        select(PlayerWeekStat)
        .join(Player, Player.id == PlayerWeekStat.player_id)
        .where(Player.position == position)
    )
    return list(session.execute(stmt).scalars().all())


def get_roster_snapshot_players(
    session: Session, roster_snapshot_id: uuid.UUID
) -> list[RosterSnapshotPlayer]:
    stmt = select(RosterSnapshotPlayer).where(
        RosterSnapshotPlayer.roster_snapshot_id == roster_snapshot_id
    )
    return list(session.execute(stmt).scalars().all())


def save_projection_run(
    session: Session,
    *,
    league_id: uuid.UUID,
    roster_snapshot_id: uuid.UUID,
    season: int,
    week: int,
    projection_as_of_timestamp: datetime,
    model_version: str,
    simulation_count: int,
    random_seed: int,
) -> ProjectionRun:
    run = ProjectionRun(
        league_id=league_id,
        roster_snapshot_id=roster_snapshot_id,
        season=season,
        week=week,
        projection_as_of_timestamp=projection_as_of_timestamp,
        model_version=model_version,
        simulation_count=simulation_count,
        random_seed=random_seed,
    )
    session.add(run)
    session.flush()
    return run


def save_player_projection(
    session: Session,
    *,
    projection_run_id: uuid.UUID,
    player_id: uuid.UUID,
    component_projection: dict,
    fantasy_mean: float,
    fantasy_median: float,
    fantasy_p20: float,
    fantasy_p80: float,
    fantasy_std_dev: float,
    confidence: str | None,
) -> PlayerProjection:
    row = PlayerProjection(
        projection_run_id=projection_run_id,
        player_id=player_id,
        component_projection=component_projection,
        fantasy_mean=fantasy_mean,
        fantasy_median=fantasy_median,
        fantasy_p20=fantasy_p20,
        fantasy_p80=fantasy_p80,
        fantasy_std_dev=fantasy_std_dev,
        confidence=confidence,
    )
    session.add(row)
    return row


def save_lineup_recommendation(
    session: Session,
    *,
    projection_run_id: uuid.UUID,
    recommended_lineup: dict,
    bench: dict,
    win_probability: float | None,
    expected_margin: float | None,
    alternative_lineups: dict,
    decision_impact_pp: float | None,
    explanation: dict,
) -> LineupRecommendation:
    row = LineupRecommendation(
        projection_run_id=projection_run_id,
        recommended_lineup=recommended_lineup,
        bench=bench,
        win_probability=win_probability,
        expected_margin=expected_margin,
        alternative_lineups=alternative_lineups,
        decision_impact_pp=decision_impact_pp,
        explanation=explanation,
    )
    session.add(row)
    return row
