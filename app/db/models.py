"""SQLAlchemy ORM models — the Postgres schema described in the MVP prompt
("Phase 1 Foundation") and grounded in the Data Dictionary/V1 Architecture.

Naming maps directly onto the Data Dictionary's entities (`player_master`
-> `players`, `fantasy_roster_snapshot` -> `roster_snapshots` +
`roster_snapshot_players`, etc.) so V1 can extend these tables rather than
replace them.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class Player(Base):
    """Canonical player identity — `players.id` is the only ID the
    predictive domain uses; provider IDs live in `player_external_ids`.
    """

    __tablename__ = "players"

    id: Mapped[uuid.UUID] = _uuid_pk()
    gsis_id: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)
    full_name: Mapped[str] = mapped_column(String, nullable=False)
    first_name: Mapped[str | None] = mapped_column(String, nullable=True)
    last_name: Mapped[str | None] = mapped_column(String, nullable=True)
    position: Mapped[str | None] = mapped_column(String, nullable=True)
    nfl_team: Mapped[str | None] = mapped_column(String, nullable=True)
    active_status: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    external_ids: Mapped[list["PlayerExternalId"]] = relationship(
        back_populates="player", cascade="all, delete-orphan"
    )


class PlayerExternalId(Base):
    """Normalized implementation of the Data Dictionary's `external_ids`
    concept: one row per (provider, external_id) mapping to a canonical
    player.
    """

    __tablename__ = "player_external_ids"
    __table_args__ = (UniqueConstraint("provider", "external_id"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    player_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("players.id"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String, nullable=False)
    external_id: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    player: Mapped[Player] = relationship(back_populates="external_ids")


class LeagueConfigModel(Base):
    __tablename__ = "league_configs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String, nullable=False)
    platform: Mapped[str] = mapped_column(String, default="manual")
    season: Mapped[int] = mapped_column(Integer, nullable=False)
    league_type: Mapped[str] = mapped_column(String, default="redraft")
    team_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reception_points: Mapped[float] = mapped_column(Float, default=1.0)
    pass_yd_points: Mapped[float] = mapped_column(Float, default=0.04)
    pass_td_points: Mapped[float] = mapped_column(Float, default=4.0)
    interception_points: Mapped[float] = mapped_column(Float, default=-2.0)
    rush_yd_points: Mapped[float] = mapped_column(Float, default=0.1)
    rush_td_points: Mapped[float] = mapped_column(Float, default=6.0)
    rec_yd_points: Mapped[float] = mapped_column(Float, default=0.1)
    rec_td_points: Mapped[float] = mapped_column(Float, default=6.0)
    fumble_points: Mapped[float] = mapped_column(Float, default=-2.0)
    starting_slots: Mapped[dict] = mapped_column(JSONB, nullable=False)
    bench_slots: Mapped[int] = mapped_column(Integer, default=6)
    superflex: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RosterSnapshot(Base):
    """A roster + matchup as it existed at a specific `as_of_timestamp`.
    Mutable roster state is append-only: a new snapshot row, never an
    in-place update, so "what did FFH know as of T" stays reconstructable.
    """

    __tablename__ = "roster_snapshots"

    id: Mapped[uuid.UUID] = _uuid_pk()
    league_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("league_configs.id"), nullable=False
    )
    fantasy_team_key: Mapped[str] = mapped_column(String, nullable=False)
    fantasy_opponent_team_key: Mapped[str | None] = mapped_column(String, nullable=True)
    season: Mapped[int] = mapped_column(Integer, nullable=False)
    week: Mapped[int] = mapped_column(Integer, nullable=False)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    as_of_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    players: Mapped[list["RosterSnapshotPlayer"]] = relationship(
        back_populates="roster_snapshot", cascade="all, delete-orphan"
    )


class RosterSnapshotPlayer(Base):
    __tablename__ = "roster_snapshot_players"
    __table_args__ = (
        UniqueConstraint("roster_snapshot_id", "player_id", "is_opponent"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    roster_snapshot_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("roster_snapshots.id"), nullable=False
    )
    player_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("players.id"), nullable=False
    )
    roster_status: Mapped[str] = mapped_column(String, default="bench")
    slot: Mapped[str | None] = mapped_column(String, nullable=True)
    is_opponent: Mapped[bool] = mapped_column(Boolean, default=False)

    roster_snapshot: Mapped[RosterSnapshot] = relationship(back_populates="players")
    player: Mapped[Player] = relationship()


class PlayerWeekStat(Base):
    """Observed weekly football-stat components. `source` + `as_of_timestamp`
    are what let the baseline projector enforce the no-look-ahead rule.
    """

    __tablename__ = "player_week_stats"
    __table_args__ = (
        UniqueConstraint("player_id", "season", "week", "source"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    player_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("players.id"), nullable=False
    )
    season: Mapped[int] = mapped_column(Integer, nullable=False)
    week: Mapped[int] = mapped_column(Integer, nullable=False)
    game_id: Mapped[str | None] = mapped_column(String, nullable=True)
    opponent_team: Mapped[str | None] = mapped_column(String, nullable=True)
    is_home: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    pass_attempts: Mapped[float | None] = mapped_column(Float, nullable=True)
    pass_completions: Mapped[float | None] = mapped_column(Float, nullable=True)
    pass_yards: Mapped[float | None] = mapped_column(Float, nullable=True)
    pass_tds: Mapped[float | None] = mapped_column(Float, nullable=True)
    interceptions: Mapped[float | None] = mapped_column(Float, nullable=True)
    rush_attempts: Mapped[float | None] = mapped_column(Float, nullable=True)
    rush_yards: Mapped[float | None] = mapped_column(Float, nullable=True)
    rush_tds: Mapped[float | None] = mapped_column(Float, nullable=True)
    receptions: Mapped[float | None] = mapped_column(Float, nullable=True)
    targets: Mapped[float | None] = mapped_column(Float, nullable=True)
    receiving_yards: Mapped[float | None] = mapped_column(Float, nullable=True)
    receiving_tds: Mapped[float | None] = mapped_column(Float, nullable=True)
    fumbles_lost: Mapped[float | None] = mapped_column(Float, nullable=True)

    event_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    as_of_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String, nullable=False)


class ProjectionRun(Base):
    __tablename__ = "projection_runs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    league_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("league_configs.id"), nullable=False
    )
    roster_snapshot_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("roster_snapshots.id"), nullable=False
    )
    season: Mapped[int] = mapped_column(Integer, nullable=False)
    week: Mapped[int] = mapped_column(Integer, nullable=False)
    projection_as_of_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    model_version: Mapped[str] = mapped_column(String, nullable=False)
    simulation_count: Mapped[int] = mapped_column(Integer, nullable=False)
    random_seed: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    player_projections: Mapped[list["PlayerProjection"]] = relationship(
        back_populates="projection_run", cascade="all, delete-orphan"
    )
    lineup_recommendations: Mapped[list["LineupRecommendation"]] = relationship(
        back_populates="projection_run", cascade="all, delete-orphan"
    )


class PlayerProjection(Base):
    __tablename__ = "player_projections"

    id: Mapped[uuid.UUID] = _uuid_pk()
    projection_run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("projection_runs.id"), nullable=False
    )
    player_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("players.id"), nullable=False
    )
    component_projection: Mapped[dict] = mapped_column(JSONB, nullable=False)
    fantasy_mean: Mapped[float] = mapped_column(Float, nullable=False)
    fantasy_median: Mapped[float] = mapped_column(Float, nullable=False)
    fantasy_p20: Mapped[float] = mapped_column(Float, nullable=False)
    fantasy_p80: Mapped[float] = mapped_column(Float, nullable=False)
    fantasy_std_dev: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[str | None] = mapped_column(String, nullable=True)

    projection_run: Mapped[ProjectionRun] = relationship(back_populates="player_projections")
    player: Mapped[Player] = relationship()


class LineupRecommendation(Base):
    __tablename__ = "lineup_recommendations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    projection_run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("projection_runs.id"), nullable=False
    )
    recommended_lineup: Mapped[dict] = mapped_column(JSONB, nullable=False)
    bench: Mapped[dict] = mapped_column(JSONB, nullable=False)
    win_probability: Mapped[float | None] = mapped_column(Float, nullable=True)
    expected_margin: Mapped[float | None] = mapped_column(Float, nullable=True)
    alternative_lineups: Mapped[dict] = mapped_column(JSONB, nullable=False)
    decision_impact_pp: Mapped[float | None] = mapped_column(Float, nullable=True)
    explanation: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    projection_run: Mapped[ProjectionRun] = relationship(
        back_populates="lineup_recommendations"
    )
