"""Fixed one-minute windows. Redis when configured (many API processes), memory otherwise."""
import threading
import time
from functools import lru_cache

from app.core.config import get_settings


class MemoryCounter:
    def __init__(self):
        self.window, self.counts, self.lock = 0, {}, threading.Lock()

    def hit(self, key: str) -> int:
        window = int(time.time() // 60)
        with self.lock:
            if window != self.window:
                self.window, self.counts = window, {}
            self.counts[key] = self.counts.get(key, 0) + 1
            return self.counts[key]


class RedisCounter:
    def __init__(self, url: str):
        import redis
        self.client = redis.Redis.from_url(url, socket_timeout=1)

    def hit(self, key: str) -> int:
        name = f"recallx:rl:{int(time.time() // 60)}:{key}"
        count, _ = self.client.pipeline().incr(name).expire(name, 120).execute()
        return count


@lru_cache
def counter():
    url = get_settings().redis_url
    return RedisCounter(url) if url else MemoryCounter()


def allowed(key: str, limit: int) -> bool:
    return counter().hit(key) <= limit
