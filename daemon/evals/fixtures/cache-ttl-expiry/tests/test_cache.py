from src.cache import Cache


def test_expired_entry_returns_none():
    cache = Cache()
    cache.set("k", "v", ttl_seconds=-1)
    assert cache.get("k") is None


def test_live_entry_returns_value():
    cache = Cache()
    cache.set("k", "v", ttl_seconds=60)
    assert cache.get("k") == "v"
