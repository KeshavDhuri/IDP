"""
Process-Local Sliding-Window Rate Limiter (Phase 17.2).

Architectural Note:
    This limiter stores sliding-window timestamps in a thread-safe in-memory store
    (`SlidingWindowRateLimiter`). It provides single-process / per-worker API protection
    for monolithic deployments without introducing Redis or external dependencies.
    Multi-instance horizontal deployments must enforce shared quotas at an edge gateway
    or shared store in addition to this per-process safeguard.
"""
from __future__ import annotations

from collections import defaultdict, deque
import hashlib
import math
import threading
import time
from typing import Callable, Deque, Dict, Literal, Optional
from fastapi import Request

from app.core.config import get_settings
from app.core.exceptions import RateLimitExceededException
from app.core.security import decode_access_token


class SlidingWindowRateLimiter:
    """Thread-safe, bounded-memory process-local sliding-window rate limiter."""

    def __init__(self, *, max_tracked_keys: int = 10_000) -> None:
        self._lock = threading.Lock()
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)
        self._max_tracked_keys = max(100, int(max_tracked_keys))

    def reset(self) -> None:
        """Clears all recorded request timestamps (primarily for isolated tests)."""
        with self._lock:
            self._buckets.clear()

    def _evict_expired(self, now: float, max_age: float = 300.0) -> None:
        cutoff = now - max_age
        stale = [k for k, dq in self._buckets.items() if not dq or dq[-1] < cutoff]
        for k in stale:
            self._buckets.pop(k, None)
        if len(self._buckets) > self._max_tracked_keys:
            # Opportunistically drop oldest-last-seen keys to cap RAM overhead
            ordered = sorted(
                self._buckets.items(),
                key=lambda item: item[1][-1] if item[1] else 0.0,
            )
            excess = len(self._buckets) - self._max_tracked_keys
            for k, _ in ordered[:excess]:
                self._buckets.pop(k, None)

    def check_and_record(
        self,
        *,
        bucket_key: str,
        max_requests: int,
        window_seconds: int,
    ) -> None:
        """
        Records a request timestamp for `bucket_key` or raises
        `RateLimitExceededException` (HTTP 429) if the quota is exhausted.
        """
        now = time.monotonic()
        cutoff = now - float(window_seconds)

        with self._lock:
            if len(self._buckets) > self._max_tracked_keys:
                self._evict_expired(now, max_age=max(float(window_seconds), 60.0))

            dq = self._buckets[bucket_key]
            while dq and dq[0] <= cutoff:
                dq.popleft()

            if len(dq) >= max_requests:
                retry_after = max(1, int(math.ceil(dq[0] + float(window_seconds) - now)))
                raise RateLimitExceededException(
                    message=f"Too many requests. Limit is {max_requests} requests per {window_seconds}s.",
                    retry_after_seconds=retry_after,
                    details={
                        "limit": max_requests,
                        "window_seconds": window_seconds,
                        "retry_after_seconds": retry_after,
                    },
                )

            dq.append(now)


rate_limiter = SlidingWindowRateLimiter()


def _extract_client_identity(request: Request, key_by: Literal["ip", "user_or_ip"]) -> str:
    """
    Identifies the caller safely using validated Bearer token subject when available
    (never trusting arbitrary spoofed headers alone) or client host IP.
    """
    if key_by == "user_or_ip":
        auth_header = request.headers.get("Authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header.split(" ", 1)[1].strip()
            if token:
                try:
                    payload = decode_access_token(token)
                    sub = payload.get("sub")
                    if sub:
                        return f"user:{sub}"
                except Exception:
                    # Fall back to hashed token prefix + IP if invalid token floods happen
                    tok_hash = hashlib.sha256(token.encode("utf-8", errors="ignore")).hexdigest()[:12]
                    ip = request.client.host if request.client and request.client.host else "unknown"
                    return f"ip:{ip}:tok:{tok_hash}"

    client_host = request.client.host if request.client and request.client.host else "unknown"
    return f"ip:{client_host}"


def rate_limit(
    *,
    scope: str,
    setting_attr: Optional[str] = None,
    max_requests: int = 60,
    window_seconds: int = 60,
    key_by: Literal["ip", "user_or_ip"] = "user_or_ip",
) -> Callable[[Request], None]:
    """
    FastAPI dependency factory enforcing per-caller sliding-window rate limits.
    """

    def _dependency(request: Request) -> None:
        cfg = get_settings()
        if not getattr(cfg, "RATE_LIMIT_ENABLED", True):
            return
        resolved_limit = int(getattr(cfg, setting_attr, max_requests)) if setting_attr else int(max_requests)
        identity = _extract_client_identity(request, key_by)
        bucket_key = f"{scope}:{identity}"
        rate_limiter.check_and_record(
            bucket_key=bucket_key,
            max_requests=resolved_limit,
            window_seconds=window_seconds,
        )

    return _dependency
