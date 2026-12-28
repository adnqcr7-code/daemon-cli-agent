import pytest
from src.calc import divide


def test_divide_normal():
    assert divide(6, 3) == 2


def test_divide_by_zero_raises():
    with pytest.raises(ZeroDivisionError):
        divide(1, 0)
