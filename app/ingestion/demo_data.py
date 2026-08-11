"""Bundled demo dataset loader.

Loads the CSVs under `data/demo/` (real 2025-season nflverse data for a
curated pool of fantasy-relevant players — see
`scripts/build_demo_dataset.py`) with no network dependency, so the app is
demonstrable even if nflverse ingestion fails or is unavailable.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import settings
from app.db.repositories import (
    get_or_create_league_config,
    upsert_player_by_gsis,
    upsert_player_week_stat,
)
from app.domain.league import DEFAULT_STARTING_SLOTS
from app.identity.resolver import resolve_by_name
from app.observability import get_logger

logger = get_logger(__name__)

DEMO_SEASON = 2025
DEMO_LEAGUE_NAME = "FFH Demo League"


def _demo_dir() -> Path:
    return Path(settings.demo_data_dir)


@dataclass
class DemoLoadResult:
    players_loaded: int
    stats_loaded: int
    league_id: str
    user_player_ids: list[str]
    opponent_player_ids: list[str]
    unresolved: list[str]


def load_demo_players(session: Session) -> int:
    path = _demo_dir() / "players.csv"
    count = 0
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            upsert_player_by_gsis(
                session,
                gsis_id=row["player_id"],
                full_name=row["full_name"],
                first_name=row.get("first_name") or None,
                last_name=row.get("last_name") or None,
                position=row["position"],
                nfl_team=row.get("nfl_team") or None,
                active_status=row.get("status") or None,
            )
            count += 1
    session.flush()
    return count


def load_demo_stats(session: Session) -> int:
    path = _demo_dir() / "player_week_stats.csv"
    now = datetime.now(timezone.utc)
    count = 0
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            player = upsert_player_by_gsis(
                session,
                gsis_id=row["player_id"],
                full_name=row["player_display_name"],
                first_name=None,
                last_name=None,
                position=row["position"],
                nfl_team=row.get("team") or None,
                active_status=None,
            )
            fumbles_lost = (
                float(row["rushing_fumbles_lost"] or 0)
                + float(row["receiving_fumbles_lost"] or 0)
                + float(row["sack_fumbles_lost"] or 0)
            )
            upsert_player_week_stat(
                session,
                player_id=player.id,
                season=int(row["season"]),
                week=int(row["week"]),
                game_id=row.get("game_id") or None,
                opponent_team=row.get("opponent_team") or None,
                is_home=None,
                pass_attempts=_f(row["pass_attempts"]),
                pass_completions=_f(row["pass_completions"]),
                pass_yards=_f(row["passing_yards"]),
                pass_tds=_f(row["passing_tds"]),
                interceptions=_f(row["passing_interceptions"]),
                rush_attempts=_f(row["carries"]),
                rush_yards=_f(row["rushing_yards"]),
                rush_tds=_f(row["rushing_tds"]),
                receptions=_f(row["receptions"]),
                targets=_f(row["targets"]),
                receiving_yards=_f(row["receiving_yards"]),
                receiving_tds=_f(row["receiving_tds"]),
                fumbles_lost=fumbles_lost,
                event_timestamp=None,
                as_of_timestamp=now,
                source="demo_bundle",
            )
            count += 1
    session.flush()
    return count


def _f(value: str) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def load_demo_league(session: Session):
    return get_or_create_league_config(
        session,
        name=DEMO_LEAGUE_NAME,
        season=DEMO_SEASON,
        platform="manual",
        league_type="redraft",
        team_count=10,
        reception_points=1.0,
        pass_yd_points=0.04,
        pass_td_points=4.0,
        interception_points=-2.0,
        rush_yd_points=0.1,
        rush_td_points=6.0,
        rec_yd_points=0.1,
        rec_td_points=6.0,
        fumble_points=-2.0,
        starting_slots=dict(DEFAULT_STARTING_SLOTS),
        bench_slots=6,
        superflex=False,
    )


def _resolve_roster_csv(session: Session, filename: str) -> tuple[list[str], list[str]]:
    path = _demo_dir() / filename
    resolved: list[str] = []
    unresolved: list[str] = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            result = resolve_by_name(session, row["name"], position=row.get("position"))
            if result.status == "resolved" and result.player:
                resolved.append(str(result.player.player_id))
            else:
                unresolved.append(row["name"])
    return resolved, unresolved


def load_all(session: Session) -> DemoLoadResult:
    """Load demo players + stats + league + rosters. Idempotent: safe to
    call repeatedly (e.g. re-running `scripts/seed_demo.py`).
    """
    players_loaded = load_demo_players(session)
    stats_loaded = load_demo_stats(session)
    league = load_demo_league(session)

    user_ids, unresolved_user = _resolve_roster_csv(session, "user_roster.csv")
    opp_ids, unresolved_opp = _resolve_roster_csv(session, "opponent_roster.csv")

    logger.info(
        "demo_data_loaded",
        players_loaded=players_loaded,
        stats_loaded=stats_loaded,
        league_id=str(league.id),
        user_roster_size=len(user_ids),
        opponent_roster_size=len(opp_ids),
    )

    return DemoLoadResult(
        players_loaded=players_loaded,
        stats_loaded=stats_loaded,
        league_id=str(league.id),
        user_player_ids=user_ids,
        opponent_player_ids=opp_ids,
        unresolved=unresolved_user + unresolved_opp,
    )
