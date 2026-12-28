import time


class Cache:
    def __init__(self):
        self._store = {}

    def set(self, key, value, ttl_seconds):
        self._store[key] = (value, time.monotonic() + ttl_seconds)

    def get(self, key):
        entry = self._store.get(key)
        if entry is None:
            return None
        return entry[0]
