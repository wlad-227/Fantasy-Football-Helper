"""Demo end-to-end analysis returns a recommendation (MVP required test #9)."""
import uuid
from datetime import datetime, timezone

from app.ingestion.demo_data import load_all
from app.services.analysis_service import analyze_week, build_roster_snapshot


def test_demo_load_and_full_analysis_pipeline(db_session):
    result = load_all(db_session)
    db_session.flush()

    assert result.players_loaded > 0
    assert result.stats_loaded > 0
    assert result.unresolved == []
    assert len(result.user_player_ids) >= 7
    assert len(result.opponent_player_ids) >= 7

    league_id = uuid.UUID(result.league_id)
    snapshot = build_roster_snapshot(
        db_session,
        league_id=league_id,
        fantasy_team_key="my_team",
        fantasy_opponent_team_key="opp_team",
        season=2025,
        week=10,
        user_player_ids=[uuid.UUID(p) for p in result.user_player_ids],
        opponent_player_ids=[uuid.UUID(p) for p in result.opponent_player_ids],
    )
    db_session.flush()

    analysis = analyze_week(
        db_session,
        league_id=league_id,
        roster_snapshot_id=snapshot.id,
        season=2025,
        week=10,
        as_of=datetime.now(timezone.utc),
        simulation_count=2000,
        random_seed=42,
    )

    assert len(analysis.recommended_lineup.starters) == 7  # 1QB/2RB/2WR/1TE/1FLEX
    assert analysis.recommended_lineup.team_mean > 0
    assert analysis.win_probability_available is True
    assert 0.0 <= analysis.recommended_lineup.win_probability <= 1.0
    assert analysis.model_version.startswith("BaselineComponentProjector")
    assert analysis.reasons
    assert any("transparent historical baseline" in w for w in analysis.warnings)
