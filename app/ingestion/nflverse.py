"""nflverse/nflreadpy-backed historical data ingestion.

Behind a small interface so the rest of the app never depends on the
nflreadpy API directly. Ingestion never invents a schema: this module was
written against the installed `nflreadpy` 0.1.x API (`load_players()`,
`load_player_stats(seasons=..., summary_level="week")`), verified
interactively rather than guessed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.repositories import upsert_player_by_gsis, upsert_player_week_stat
from app.domain.entities import SUPPORTED_POSITIONS
from app.observability import get_logger

logger = get_logger(__name__)

_SOURCE = "nflverse"


@dataclass
class IngestionResult:
    success: bool
    players_upserted: int = 0
    stats_upserted: int = 0
    error: str | None = None


def ingest_players(session: Session) -> IngestionResult:
    """Load nflverse's player master list and upsert into `players` /
    `player_external_ids`, keyed on gsis_id.
    """
    try:
        import nflreadpy as nfl
    except Exception as exc:  # pragma: no cover - import failure is exercised via network test
        logger.warning("nflreadpy_unavailable", error=str(exc))
        return IngestionResult(success=False, error=str(exc))

    try:
        df = nfl.load_players()
    except Exception as exc:
        logger.warning("nflverse_player_load_failed", error=str(exc))
        return IngestionResult(success=False, error=str(exc))

    count = 0
    supported = {p.value for p in SUPPORTED_POSITIONS}
    for row in df.iter_rows(named=True):
        position = row.get("position")
        if position not in supported:
            continue
        gsis_id = row.get("gsis_id")
        if not gsis_id:
            continue
        upsert_player_by_gsis(
            session,
            gsis_id=gsis_id,
            full_name=row.get("display_name") or row.get("football_name") or gsis_id,
            first_name=row.get("first_name"),
            last_name=row.get("last_name"),
            position=position,
            nfl_team=row.get("latest_team"),
            active_status=row.get("status"),
        )
        count += 1

    logger.info("nflverse_players_upserted", count=count)
    return IngestionResult(success=True, players_upserted=count)


def ingest_player_week_stats(session: Session, seasons: list[int]) -> IngestionResult:
    """Load weekly player stats for `seasons` and upsert into
    `player_week_stats`. Players are matched/created by gsis_id so this can
    run before or after `ingest_players` and stay idempotent either way.
    """
    try:
        import nflreadpy as nfl
    except Exception as exc:
        logger.warning("nflreadpy_unavailable", error=str(exc))
        return IngestionResult(success=False, error=str(exc))

    try:
        df = nfl.load_player_stats(seasons=seasons, summary_level="week")
    except Exception as exc:
        logger.warning("nflverse_player_stats_load_failed", error=str(exc))
        return IngestionResult(success=False, error=str(exc))

    now = datetime.now(timezone.utc)
    supported = {p.value for p in SUPPORTED_POSITIONS}
    count = 0
    for row in df.iter_rows(named=True):
        position = row.get("position")
        if position not in supported:
            continue
        gsis_id = row.get("player_id")
        if not gsis_id:
            continue

        player = upsert_player_by_gsis(
            session,
            gsis_id=gsis_id,
            full_name=row.get("player_display_name") or row.get("player_name") or gsis_id,
            first_name=None,
            last_name=None,
            position=position,
            nfl_team=row.get("team"),
            active_status=None,
        )

        upsert_player_week_stat(
            session,
            player_id=player.id,
            season=row.get("season"),
            week=row.get("week"),
            game_id=row.get("game_id"),
            opponent_team=row.get("opponent_team"),
            is_home=None,
            pass_attempts=row.get("attempts"),
            pass_completions=row.get("completions"),
            pass_yards=row.get("passing_yards"),
            pass_tds=row.get("passing_tds"),
            interceptions=row.get("passing_interceptions"),
            rush_attempts=row.get("carries"),
            rush_yards=row.get("rushing_yards"),
            rush_tds=row.get("rushing_tds"),
            receptions=row.get("receptions"),
            targets=row.get("targets"),
            receiving_yards=row.get("receiving_yards"),
            receiving_tds=row.get("receiving_tds"),
            fumbles_lost=(row.get("rushing_fumbles_lost") or 0)
            + (row.get("receiving_fumbles_lost") or 0)
            + (row.get("sack_fumbles_lost") or 0),
            event_timestamp=None,
            as_of_timestamp=now,
            source=_SOURCE,
        )
        count += 1

    logger.info("nflverse_player_week_stats_upserted", count=count)
    return IngestionResult(success=True, stats_upserted=count)
