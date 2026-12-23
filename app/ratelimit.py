import os
import threading
import time
from collections import deque

from fastapi import HTTPException, Request


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter with periodic stale-key cleanup."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_cleanup = time.monotonic()

    def _cleanup_stale(self, now: float, max_window: float = 86400.0) -> None:
        if now - self._last_cleanup < 300.0 and len(self._buckets) < 2000:
            return
        stale_keys = [
            k for k, dq in self._buckets.items()
            if not dq or (now - dq[-1]) > max_window
        ]
        for k in stale_keys:
            self._buckets.pop(k, None)
        self._last_cleanup = now

    def check(self, key: str, limits: list[tuple[int, int]]) -> None:
        """Enforces [(max_requests, window_seconds), ...]. Raises HTTP 429 with Retry-After on breach."""
        if (os.getenv("BHASHACOACH_DISABLE_RATELIMIT") or "").strip() == "1":
            return

        now = time.monotonic()
        max_window = max(w for _, w in limits)

        with self._lock:
            self._cleanup_stale(now, max_window=float(max_window))
            dq = self._buckets.setdefault(key, deque())
            while dq and (now - dq[0]) >= max_window:
                dq.popleft()

            for max_reqs, window_sec in limits:
                cutoff = now - window_sec
                count_in_window = sum(1 for ts in dq if ts > cutoff)
                if count_in_window >= max_reqs:
                    oldest_in_window = next((ts for ts in dq if ts > cutoff), now)
                    retry_after = max(1, int(window_sec - (now - oldest_in_window)) + 1)
                    raise HTTPException(
                        status_code=429,
                        detail=f"Rate limit exceeded ({max_reqs} requests per {window_sec}s). Please wait {retry_after}s.",
                        headers={"Retry-After": str(retry_after)},
                    )

            dq.append(now)


rate_limiter = SlidingWindowRateLimiter()


def get_client_ip(request: Request) -> str:
    xff = (request.headers.get("x-forwarded-for") or "").strip()
    if xff:
        return xff.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
