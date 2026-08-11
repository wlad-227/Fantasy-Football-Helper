"""Monte Carlo output is reproducible for a fixed seed (MVP required test #7)."""
import uuid

from app.simulation.monte_carlo import SimPlayerInput, simulate_matchup


def _inputs() -> list[SimPlayerInput]:
    return [
        SimPlayerInput(player_id=uuid.uuid4(), team="BUF", mean=20.0, std_dev=6.0),
        SimPlayerInput(player_id=uuid.uuid4(), team="BUF", mean=15.0, std_dev=5.0),
        SimPlayerInput(player_id=uuid.uuid4(), team="KC", mean=12.0, std_dev=4.0),
    ]


def test_same_seed_produces_identical_results():
    user = _inputs()
    opponent = _inputs()

    result_a = simulate_matchup(user, opponent, simulation_count=2000, random_seed=123)
    result_b = simulate_matchup(user, opponent, simulation_count=2000, random_seed=123)

    assert result_a.win_probability == result_b.win_probability
    assert result_a.expected_margin == result_b.expected_margin
    assert (result_a.user_draws == result_b.user_draws).all()
    assert (result_a.opponent_draws == result_b.opponent_draws).all()


def test_different_seed_produces_different_draws():
    user = _inputs()
    opponent = _inputs()

    result_a = simulate_matchup(user, opponent, simulation_count=2000, random_seed=1)
    result_b = simulate_matchup(user, opponent, simulation_count=2000, random_seed=2)

    assert not (result_a.user_draws == result_b.user_draws).all()


def test_win_probability_without_opponent_is_none():
    user = _inputs()
    result = simulate_matchup(user, None, simulation_count=1000, random_seed=42)
    assert result.win_probability is None
    assert result.opponent_draws is None
    assert result.user_summary.mean > 0


def test_higher_mean_lineup_wins_more_often():
    strong = [SimPlayerInput(player_id=uuid.uuid4(), team="A", mean=40.0, std_dev=3.0)]
    weak = [SimPlayerInput(player_id=uuid.uuid4(), team="B", mean=10.0, std_dev=3.0)]
    result = simulate_matchup(strong, weak, simulation_count=5000, random_seed=7)
    assert result.win_probability > 0.95
