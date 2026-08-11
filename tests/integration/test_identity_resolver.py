"""Canonical exact ID/name resolution and ambiguous-name failure
(MVP required test #3).
"""
from app.db.repositories import upsert_player_by_gsis
from app.identity.resolver import resolve_by_external_id, resolve_by_gsis, resolve_by_name


def _make_player(session, **kwargs):
    defaults = dict(
        gsis_id=None,
        full_name="Test Player",
        first_name=None,
        last_name=None,
        position="WR",
        nfl_team="XX",
        active_status="ACT",
    )
    defaults.update(kwargs)
    player = upsert_player_by_gsis(session, **defaults)
    session.flush()
    return player


def test_resolve_by_exact_gsis_id(db_session):
    player = _make_player(db_session, gsis_id="00-1111111", full_name="Josh Allen", position="QB")
    result = resolve_by_gsis(db_session, "00-1111111")
    assert result.status == "resolved"
    assert result.player.player_id == player.id


def test_resolve_by_external_provider_id(db_session):
    player = _make_player(db_session, gsis_id="00-2222222", full_name="Breece Hall", position="RB")
    db_session.flush()
    result = resolve_by_external_id(db_session, "nflverse", "00-2222222")
    assert result.status == "resolved"
    assert result.player.player_id == player.id


def test_resolve_by_name_exact_match(db_session):
    _make_player(db_session, gsis_id="00-3333333", full_name="Justin Jefferson Jr.", position="WR")
    result = resolve_by_name(db_session, "justin jefferson jr", position="WR")
    assert result.status == "resolved"
    assert result.player.full_name == "Justin Jefferson Jr."


def test_resolve_by_name_ambiguous_fails_visibly(db_session):
    """Two same-named players at the same position with no other
    disambiguating info must fail visibly with candidates, not guess.
    """
    _make_player(db_session, gsis_id="00-4444444", full_name="Mike Williams", position="WR", nfl_team="LAC")
    _make_player(db_session, gsis_id="00-5555555", full_name="Mike Williams", position="WR", nfl_team="NYJ")

    result = resolve_by_name(db_session, "Mike Williams", position="WR")
    assert result.status == "ambiguous"
    assert len(result.candidates) == 2
    assert result.player is None


def test_resolve_by_name_not_found(db_session):
    result = resolve_by_name(db_session, "Nobody Real Person")
    assert result.status == "not_found"
    assert result.player is None


def test_resolve_by_name_disambiguated_by_team(db_session):
    _make_player(db_session, gsis_id="00-6666666", full_name="Mike Williams", position="WR", nfl_team="LAC")
    _make_player(db_session, gsis_id="00-7777777", full_name="Mike Williams", position="WR", nfl_team="NYJ")

    result = resolve_by_name(db_session, "Mike Williams", position="WR", team="NYJ")
    assert result.status == "resolved"
    assert result.player.nfl_team == "NYJ"
