"""Request rate limiter.

Sliding window counter keyed by API key (or IP in dev mode).
Limits are configured per window in config.yaml.

In-memory with no external dependency — suitable for single-process
deployment. For multi-process, replace _store with Redis.

Self-contained — only depends on config_loader.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request

_lock = Lock()
_windows: dict[str, deque[float]] = defaultdict(deque)

_DEFAULT_LIMIT = 60
_DEFAULT_WINDOW = 60


def _get_limits() -> tuple[int, int]:
    """Return (requests, window_seconds) from config if present."""
    try:
        from engine.utils.config_loader import config
        rl = getattr(config, "rate_limit", None)
        if rl:
            return rl.requests, rl.window_seconds
    except Exception:
        pass
    return _DEFAULT_LIMIT, _DEFAULT_WINDOW


def check_rate_limit(key: str) -> None:
    """Raise HTTP 429 if the key has exceeded its rate limit.

    Uses a sliding window: tracks timestamps of recent requests
    and rejects if count within the window exceeds the limit.
    """
    limit, window = _get_limits()
    now = time.monotonic()

    with _lock:
        dq = _windows[key]

        while dq and dq[0] < now - window:
            dq.popleft()

        if len(dq) >= limit:
            oldest = dq[0]
            retry_after = int(window - (now - oldest)) + 1
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded. Retry after {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )

        dq.append(now)


def rate_limit_dependency(request: Request, auth: dict | object = None) -> None:
    """FastAPI dependency that applies rate limiting.

    Key is the API key name if authenticated, otherwise client IP.
    """
    from engine.api.auth import AuthDisabled

    if isinstance(auth, AuthDisabled):
        key = request.client.host if request.client else "unknown"
    elif isinstance(auth, dict):
        key = auth.get("name", "unknown")
    else:
        key = "unknown"

    check_rate_limit(key)


def reset_for_key(key: str) -> None:
    """Clear rate limit state for a key. Used in tests."""
    with _lock:
        _windows.pop(key, None)
