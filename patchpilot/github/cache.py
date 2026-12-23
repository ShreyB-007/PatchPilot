from collections import OrderedDict

import time


class TTLCache:
    def __init__ (self, ttl: int | float = 300, maxsize: int = 1000):

        # Input Validation
        if type(maxsize) is not int:
            raise TypeError("maxsize must be an integer.")

        if maxsize < 1:
            raise ValueError("maxsize must be at least 1.")

        if type(ttl) not in (int, float):
            raise TypeError("ttl must be an integer or float.")

        if ttl <= 0:
            raise ValueError("ttl must be greater than 0.")


        self.ttl = ttl
        self.maxsize = maxsize
        self._cache = OrderedDict()


    def _remove_expired(self):
        current_time = time.monotonic()

        expired_keys = [
            key for key, (_, expiration_time) in self._cache.items()
            if current_time >= expiration_time
        ]

        for key in expired_keys:
            del self._cache[key]


    def set(self, key, value):
        self._remove_expired()
        expiration_time = time.monotonic() + self.ttl
        self._cache[key] = (value, expiration_time)

        self._cache.move_to_end(key)
        if len(self._cache) > self.maxsize:
            self._cache.popitem(last=False)


    def get(self, key):
        entry = self._cache.get(key)

        if entry is None:
            return None

        value, expiration_time = entry

        if time.monotonic() >= expiration_time:
            del self._cache[key]
            return None

        self._cache.move_to_end(key)

        return value


    def delete(self, key):
        self._cache.pop(key, None)


    def clear(self):
        self._cache.clear()