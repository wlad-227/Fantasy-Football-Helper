"""Legal lineup generation including FLEX eligibility (MVP required test #2)."""
import uuid

import pytest

from app.domain.entities import CanonicalPlayer, Position
from app.domain.league import LeagueConfig
from app.domain.lineup import enumerate_legal_lineups, is_roster_sufficient


def _player(name: str, position: Position) -> CanonicalPlayer:
    return CanonicalPlayer(player_id=uuid.uuid4(), full_name=name, position=position, nfl_team="XX")


def _standard_league() -> LeagueConfig:
    return LeagueConfig(name="Test League", season=2025)


def test_flex_eligible_positions_can_fill_flex():
    roster = [
        _player("QB1", Position.QB),
        _player("RB1", Position.RB),
        _player("RB2", Position.RB),
        _player("RB3", Position.RB),  # only usable via FLEX
        _player("WR1", Position.WR),
        _player("WR2", Position.WR),
        _player("TE1", Position.TE),
    ]
    lineups = enumerate_legal_lineups(roster, _standard_league())
    assert lineups, "expected at least one legal lineup"

    # RB3 must appear in FLEX in at least one legal lineup.
    flex_players = {
        p.full_name
        for lineup in lineups
        for slot, p in lineup.starters
        if slot == "FLEX"
    }
    assert "RB3" in flex_players


def test_te_cannot_fill_non_flex_wr_slot():
    roster = [
        _player("QB1", Position.QB),
        _player("RB1", Position.RB),
        _player("RB2", Position.RB),
        _player("WR1", Position.WR),
        _player("TE1", Position.TE),
        _player("TE2", Position.TE),  # second TE can only start via FLEX
    ]
    lineups = enumerate_legal_lineups(roster, _standard_league())
    # Only one WR available and 2 direct WR slots required -> no legal lineup.
    assert lineups == []


def test_insufficient_roster_has_no_legal_lineup():
    roster = [_player("QB1", Position.QB)]
    assert enumerate_legal_lineups(roster, _standard_league()) == []
    assert is_roster_sufficient(roster, _standard_league()) is False


def test_sufficient_roster_reports_legal_lineup_exists():
    roster = [
        _player("QB1", Position.QB),
        _player("RB1", Position.RB),
        _player("RB2", Position.RB),
        _player("RB3", Position.RB),
        _player("WR1", Position.WR),
        _player("WR2", Position.WR),
        _player("TE1", Position.TE),
    ]
    assert is_roster_sufficient(roster, _standard_league()) is True


def test_bench_excludes_all_starters():
    roster = [
        _player("QB1", Position.QB),
        _player("RB1", Position.RB),
        _player("RB2", Position.RB),
        _player("WR1", Position.WR),
        _player("WR2", Position.WR),
        _player("TE1", Position.TE),
        _player("WR3", Position.WR),
    ]
    lineups = enumerate_legal_lineups(roster, _standard_league())
    assert lineups
    for lineup in lineups:
        starter_ids = {p.player_id for _, p in lineup.starters}
        bench_ids = {p.player_id for p in lineup.bench}
        assert starter_ids.isdisjoint(bench_ids)
        assert len(starter_ids) + len(bench_ids) == len(roster)
