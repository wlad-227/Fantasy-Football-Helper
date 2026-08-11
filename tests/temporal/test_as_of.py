"""Temporal as-of query behavior (MVP required test #4).

A record inserted "in the future" relative to a requested as_of timestamp
must never be visible to that historical query.
"""
from datetime import datetime, timedelta, timezone
import uuid

from app.db.repositories import create_roster_snapshot, get_roster_snapshot_as_of
from app.db.repositories import upsert_player_by_gsis


def test_later_roster_snapshot_not_visible_to_earlier_as_of_query(db_session):
    league_id = uuid.uuid4()
    # league_configs FK isn't enforced against a real row here since sqlite
    # isn't used, but Postgres does enforce FKs — so create a minimal league.
    from app.db.repositories import get_or_create_league_config
    from app.domain.league import DEFAULT_STARTING_SLOTS

    league = get_or_create_league_config(
        db_session,
        name="Temporal Test League",
        season=2025,
        starting_slots=dict(DEFAULT_STARTING_SLOTS),
    )
    db_session.flush()

    player = upsert_player_by_gsis(
        db_session,
        gsis_id="00-9999001",
        full_name="Temporal Test Player",
        first_name=None,
        last_name=None,
        position="RB",
        nfl_team="XX",
        active_status="ACT",
    )
    db_session.flush()

    t0 = datetime(2025, 11, 1, 12, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(days=1)

    early_snapshot = create_roster_snapshot(
        db_session,
        league_id=league.id,
        fantasy_team_key="team_a",
        fantasy_opponent_team_key=None,
        season=2025,
        week=10,
        event_timestamp=t0,
        as_of_timestamp=t0,
        user_player_ids=[player.id],
        opponent_player_ids=[],
    )
    db_session.flush()

    late_snapshot = create_roster_snapshot(
        db_session,
        league_id=league.id,
        fantasy_team_key="team_a",
        fantasy_opponent_team_key=None,
        season=2025,
        week=10,
        event_timestamp=t1,
        as_of_timestamp=t1,
        user_player_ids=[player.id],
        opponent_player_ids=[],
    )
    db_session.flush()

    # Querying as of a timestamp between t0 and t1 must see only the early snapshot.
    query_time = t0 + timedelta(hours=1)
    result = get_roster_snapshot_as_of(db_session, league.id, "team_a", 2025, 10, query_time)
    assert result is not None
    assert result.id == early_snapshot.id

    # Querying as of a time at/after t1 sees the later snapshot.
    result_late = get_roster_snapshot_as_of(db_session, league.id, "team_a", 2025, 10, t1)
    assert result_late.id == late_snapshot.id

    # Querying before either snapshot existed finds nothing.
    result_before = get_roster_snapshot_as_of(
        db_session, league.id, "team_a", 2025, 10, t0 - timedelta(days=1)
    )
    assert result_before is None
