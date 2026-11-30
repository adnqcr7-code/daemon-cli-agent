import time

from src.limiter import Limiter


def test_count_resets_after_window():
    limiter = Limiter(max_calls=1, window_seconds=0.05)
    assert limiter.allow() is True
    assert limiter.allow() is False
    time.sleep(0.1)
    assert limiter.allow() is True
