"""Fantasy scoring under default PPR settings (MVP required test #1)."""
from app.domain.entities import StatComponents
from app.domain.league import ScoringSettings
from app.domain.scoring import score_components


def test_default_ppr_scoring_known_stat_line():
    scoring = ScoringSettings()  # default 1-PPR preset
    stats = StatComponents(
        pass_yards=300,
        pass_tds=2,
        interceptions=1,
        rush_yards=20,
        rush_tds=0,
        receptions=0,
        receiving_yards=0,
        receiving_tds=0,
        fumbles_lost=0,
    )
    # 300*0.04 + 2*4 - 1*2 + 20*0.1 = 12 + 8 - 2 + 2 = 20
    assert score_components(stats, scoring) == 20.0


def test_ppr_reception_point_counted():
    scoring = ScoringSettings()
    stats = StatComponents(receptions=8, receiving_yards=100, receiving_tds=1)
    # 8*1 + 100*0.1 + 1*6 = 8 + 10 + 6 = 24
    assert score_components(stats, scoring) == 24.0


def test_fumble_lost_is_penalized():
    scoring = ScoringSettings()
    stats = StatComponents(rush_yards=50, fumbles_lost=1)
    assert score_components(stats, scoring) == 5.0 - 2.0


def test_unknown_components_score_as_zero_not_error():
    """Missing (None) components must not crash scoring — they contribute 0."""
    scoring = ScoringSettings()
    stats = StatComponents(pass_yards=None, receptions=3, receiving_yards=30)
    assert score_components(stats, scoring) == 3 * 1.0 + 30 * 0.1


def test_custom_scoring_settings_applied():
    scoring = ScoringSettings(reception_points=0.5, pass_td_points=6.0)
    stats = StatComponents(receptions=4, pass_tds=1)
    assert score_components(stats, scoring) == 4 * 0.5 + 1 * 6.0
