"""Baseline projector excludes future weeks; falls back gracefully for
insufficient player history (MVP required tests #5, #6).
"""
import uuid
from datetime import datetime, timezone

from app.db.models import PlayerWeekStat
from app.domain.entities import CanonicalPlayer, Position
from app.domain.league import ScoringSettings
from app.projections.baseline import project_player
from app.projections.schemas import BaselineConfig


def _stat_row(season: int, week: int, **kwargs) -> PlayerWeekStat:
    row = PlayerWeekStat(
        id=uuid.uuid4(),
        player_id=uuid.uuid4(),
        season=season,
        week=week,
        pass_attempts=None,
        pass_completions=None,
        pass_yards=None,
        pass_tds=None,
        interceptions=None,
        rush_attempts=kwargs.get("rush_attempts"),
        rush_yards=kwargs.get("rush_yards"),
        rush_tds=kwargs.get("rush_tds"),
        receptions=kwargs.get("receptions"),
        targets=kwargs.get("targets"),
        receiving_yards=kwargs.get("receiving_yards"),
        receiving_tds=kwargs.get("receiving_tds"),
        fumbles_lost=kwargs.get("fumbles_lost", 0),
        as_of_timestamp=datetime.now(timezone.utc),
        source="test",
    )
    return row


def _rb_player() -> CanonicalPlayer:
    return CanonicalPlayer(player_id=uuid.uuid4(), full_name="Test RB", position=Position.RB, nfl_team="XX")


def test_baseline_projector_excludes_future_weeks():
    player = _rb_player()
    own_stats = [
        _stat_row(2025, 1, rush_attempts=15, rush_yards=60, receptions=2, receiving_yards=10),
        _stat_row(2025, 2, rush_attempts=18, rush_yards=90, receptions=3, receiving_yards=20),
        # This "future" week must never influence a week-2 projection.
        _stat_row(2025, 5, rush_attempts=30, rush_yards=300, rush_tds=4),
    ]
    dist = project_player(
        player, own_stats, [], target_season=2025, target_week=3,
        as_of=datetime.now(timezone.utc), scoring=ScoringSettings(),
    )
    # If week 5 leaked in, the mean would be pulled dramatically higher.
    assert dist.fantasy_mean < 20.0


def test_baseline_projector_fallback_for_no_history():
    """A player with zero eligible historical games must still produce a
    usable (non-crashing) distribution, clearly flagged low-confidence.
    """
    player = _rb_player()
    dist = project_player(
        player, [], [], target_season=2025, target_week=1,
        as_of=datetime.now(timezone.utc), scoring=ScoringSettings(),
    )
    assert dist.confidence == "low"
    assert dist.data_warning is not None
    assert dist.fantasy_std_dev > 0
    assert dist.fantasy_p20 <= dist.fantasy_mean <= dist.fantasy_p80


def test_baseline_projector_uses_position_pool_when_own_sample_thin():
    player = _rb_player()
    own_stats = [_stat_row(2025, 1, rush_attempts=10, rush_yards=40)]
    pool_stats = [
        _stat_row(2025, 1, rush_attempts=12, rush_yards=50),
        _stat_row(2025, 1, rush_attempts=14, rush_yards=55),
        _stat_row(2025, 1, rush_attempts=16, rush_yards=70),
    ]
    dist = project_player(
        player, own_stats, pool_stats, target_season=2025, target_week=2,
        as_of=datetime.now(timezone.utc), scoring=ScoringSettings(),
    )
    assert dist.confidence == "low"
    assert dist.fantasy_std_dev > 0
