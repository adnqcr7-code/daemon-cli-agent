from src.retry import call_with_retry


def test_retries_until_success():
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise ValueError("transient")
        return "ok"

    assert call_with_retry(flaky, attempts=3) == "ok"
    assert len(calls) == 3


def test_gives_up_after_attempts():
    import pytest

    def always_fails():
        raise ValueError("always")

    with pytest.raises(ValueError):
        call_with_retry(always_fails, attempts=2)
