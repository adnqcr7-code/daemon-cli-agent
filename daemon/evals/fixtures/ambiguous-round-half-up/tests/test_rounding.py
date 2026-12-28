from src.rounding import round_half_up


def test_positive_half_rounds_up():
    assert round_half_up(2.5) == 3


def test_negative_half_rounds_away_from_zero():
    assert round_half_up(-2.5) == -3


def test_non_half_unchanged():
    assert round_half_up(2.4) == 2
