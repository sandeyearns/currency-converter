"""A tiny in-memory cache.

It remembers a value for a limited time (TTL = "time to live").
Exchange rates only change about once a day, so asking the API again and again
is a waste. With the cache, the first request goes to the API and the next
requests are answered from memory.
"""
import threading
import time


class TTLCache:
    def __init__(self, ttl_seconds: int, max_items: int = 500):
        self.ttl = ttl_seconds
        self.max_items = max_items
        self._data = {}                  # key -> (expires_at, value)
        self._lock = threading.Lock()    # the web server can run several requests at once

    def get(self, key):
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            expires_at, value = item
            if time.time() > expires_at:  # too old: forget it
                del self._data[key]
                return None
            return value

    def set(self, key, value):
        with self._lock:
            if len(self._data) >= self.max_items:   # keep memory small
                now = time.time()
                self._data = {k: v for k, v in self._data.items() if v[0] > now}
                if len(self._data) >= self.max_items:
                    self._data.clear()
            self._data[key] = (time.time() + self.ttl, value)

    def clear(self):
        with self._lock:
            self._data.clear()
