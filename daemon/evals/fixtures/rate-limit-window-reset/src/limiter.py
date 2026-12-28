import time


class Limiter:
    def __init__(self, max_calls, window_seconds):
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        self.window_start = time.monotonic()
        self.count = 0

    def allow(self):
        self.count += 1
        return self.count <= self.max_calls
