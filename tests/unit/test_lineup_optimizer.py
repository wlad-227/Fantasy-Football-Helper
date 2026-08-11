"""Lineup optimizer selects the highest win-probability lineup in a
controlled fixture (MVP required test #8).
"""
import uuid

from app.domain.entities import CanonicalPlayer, Position
from app.domain.entities import PlayerDistribution, StatComponents
from app.domain.league import LeagueConfig
from app.optimizer.lineup_optimizer import optimize_lineup


def _player(name: str, position: Position, team: str) -> CanonicalPlayer:
    return CanonicalPlayer(player_id=uuid.uuid4(), full_name=name, position=position, nfl_team=team)


def _dist(player: CanonicalPlayer, mean: float, std_dev: float = 4.0) -> PlayerDistribution:
    return PlayerDistribution(
        player_id=player.player_id,
        fantasy_mean=mean,
        fantasy_median=mean,
        fantasy_p20=max(0.0, mean - std_dev),
        fantasy_p80=mean + std_dev,
        fantasy_std_dev=std_dev,
        component_projection=StatComponents(),
        model_version="test",
    )


def test_optimizer_picks_higher_win_probability_flex_option():
    """Two FLEX-eligible RBs: one with a much higher mean/lower volatility
    should win the argmax(win_probability) selection against a fixed
    opponent, even though a naive "highest raw mean" comparison of every
    individual player might not immediately make this obvious.
    """
    qb = _player("QB1", Position.QB, "AAA")
    rb1 = _player("RB1", Position.RB, "AAA")
    rb2 = _player("RB2", Position.RB, "AAA")
    wr1 = _player("WR1", Position.WR, "AAA")
    wr2 = _player("WR2", Position.WR, "AAA")
    te1 = _player("TE1", Position.TE, "AAA")

    strong_flex = _player("StrongFlexRB", Position.RB, "AAA")
    weak_flex = _player("WeakFlexRB", Position.RB, "AAA")

    roster = [qb, rb1, rb2, wr1, wr2, te1, strong_flex, weak_flex]

    distributions = {
        qb.player_id: _dist(qb, 20),
        rb1.player_id: _dist(rb1, 15),
        rb2.player_id: _dist(rb2, 14),
        wr1.player_id: _dist(wr1, 13),
        wr2.player_id: _dist(wr2, 12),
        te1.player_id: _dist(te1, 8),
        strong_flex.player_id: _dist(strong_flex, 25, std_dev=3.0),
        weak_flex.player_id: _dist(weak_flex, 5, std_dev=3.0),
    }

    opponent = _player("OppQB", Position.QB, "BBB")
    opponent_roster = [opponent]
    opponent_distributions = {opponent.player_id: _dist(opponent, 90, std_dev=1.0)}
    # Pad opponent roster to a legal lineup by reusing simple filler players.
    fillers = {
        "RB": [_player("OppRB1", Position.RB, "BBB"), _player("OppRB2", Position.RB, "BBB")],
        "WR": [_player("OppWR1", Position.WR, "BBB"), _player("OppWR2", Position.WR, "BBB")],
        "TE": [_player("OppTE1", Position.TE, "BBB")],
        # Extra FLEX-eligible player so the opponent roster can fill 1QB/2RB/2WR/1TE/1FLEX.
        "FLEX": [_player("OppFlexWR", Position.WR, "BBB")],
    }
    for players in fillers.values():
        for p in players:
            opponent_roster.append(p)
            opponent_distributions[p.player_id] = _dist(p, 1.0, std_dev=0.5)

    league = LeagueConfig(name="Optimizer Test League", season=2025)

    result = optimize_lineup(
        roster, league, distributions, opponent_roster, opponent_distributions,
        simulation_count=3000, random_seed=42,
    )

    recommended_ids = {p.player_id for _, p in result.recommended.assignment.starters}
    assert strong_flex.player_id in recommended_ids
    assert weak_flex.player_id not in recommended_ids
    assert result.win_probability_available is True
    assert result.recommended.win_probability >= max(
        (alt.win_probability or 0.0) for alt in result.alternatives
    ) if result.alternatives else True


def test_optimizer_falls_back_to_mean_without_opponent():
    qb = _player("QB1", Position.QB, "AAA")
    rb1 = _player("RB1", Position.RB, "AAA")
    rb2 = _player("RB2", Position.RB, "AAA")
    wr1 = _player("WR1", Position.WR, "AAA")
    wr2 = _player("WR2", Position.WR, "AAA")
    te1 = _player("TE1", Position.TE, "AAA")
    flex = _player("FlexWR", Position.WR, "AAA")

    roster = [qb, rb1, rb2, wr1, wr2, te1, flex]
    distributions = {p.player_id: _dist(p, 10 + i) for i, p in enumerate(roster)}

    league = LeagueConfig(name="No Opponent League", season=2025)
    result = optimize_lineup(
        roster, league, distributions, None, None, simulation_count=1000, random_seed=1
    )
    assert result.win_probability_available is False
    assert result.recommended.win_probability is None
    assert result.decision_impact_pp is None
