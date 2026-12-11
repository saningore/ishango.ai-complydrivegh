from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from complydrive.config import LOGIN_RATE_LIMIT, LOGIN_RATE_WINDOW_SEC


class LoginRateLimiter:
    """Simple in-process login throttle (per IP). Suitable for single-node deploys."""

    def __init__(self, limit: int = LOGIN_RATE_LIMIT, window_sec: int = LOGIN_RATE_WINDOW_SEC):
        self.limit = max(1, limit)
        self.window = max(30, window_sec)
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits[key]
            while bucket and now - bucket[0] > self.window:
                bucket.popleft()
            if len(bucket) >= self.limit:
                return False
            bucket.append(now)
            return True

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


login_limiter = LoginRateLimiter()


def client_ip(headers: dict, fallback: str = "unknown") -> str:
    forwarded = headers.get("x-forwarded-for") or headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return headers.get("x-real-ip") or fallback
