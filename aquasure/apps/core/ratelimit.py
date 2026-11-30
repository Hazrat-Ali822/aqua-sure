"""A small fixed-window rate limiter backed by the Django cache."""

import hashlib
import time

from django.core.cache import cache


def hit_rate_limit(scope: str, key: str, limit: int, window_seconds: int) -> bool:
    """Count one attempt for ``key`` and return True when it exceeds ``limit`` in the window.

    The key is hashed so raw identifiers such as IP addresses are not stored in the cache.
    """
    window = int(time.time() // window_seconds)
    digest = hashlib.sha256(key.encode()).hexdigest()
    cache_key = f"ratelimit:{scope}:{digest}:{window}"
    if cache.add(cache_key, 1, timeout=window_seconds):
        return limit < 1
    try:
        count = cache.incr(cache_key)
    except ValueError:
        # The entry expired between add() and incr(); start a new window.
        cache.add(cache_key, 1, timeout=window_seconds)
        count = 1
    return count > limit
