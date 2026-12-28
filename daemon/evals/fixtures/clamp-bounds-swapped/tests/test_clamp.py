from src.clamp import clamp


def test_clamp_below_returns_low():
    assert clamp(5, 10, 20) == 10


def test_clamp_above_returns_high():
    assert clamp(25, 10, 20) == 20


def test_clamp_inside_unchanged():
    assert clamp(15, 10, 20) == 15
