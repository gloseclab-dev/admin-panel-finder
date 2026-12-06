"""Adaptive rate limiting and Retry-After backoff for concurrent HTTP probing."""

from __future__ import annotations

import email.utils
import random
import threading
import time
from datetime import datetime, timezone
from typing import Optional


def parse_retry_after(header_value: Optional[str]) -> Optional[float]:
    """Parse an HTTP Retry-After header (seconds or HTTP-date) into delay seconds."""
    if not header_value:
        return None
    raw = header_value.strip()
    if not raw:
        return None
    try:
        seconds = float(raw)
        return max(0.0, seconds)
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, delta)
    except (TypeError, ValueError):
        return None


class AdaptiveRateLimiter:
    """Thread-safe AIMD-style pacer that backs off on 429s, timeouts, and errors."""

    def __init__(
        self,
        base_delay: float = 0.05,
        max_delay: float = 15.0,
        backoff_factor: float = 2.0,
        recovery_threshold: int = 8,
    ) -> None:
        self.base_delay = max(0.0, base_delay)
        self.max_delay = max(self.base_delay, max_delay)
        self.backoff_factor = max(1.1, backoff_factor)
        self.recovery_threshold = max(1, recovery_threshold)

        self._lock = threading.Lock()
        self._current_delay = self.base_delay
        self._next_allowed_at = 0.0
        self._paused_until = 0.0
        self._clean_streak = 0
        self.throttle_events = 0

    @property
    def current_delay(self) -> float:
        with self._lock:
            return self._current_delay

    def acquire(self, stop_event: Optional[threading.Event] = None) -> bool:
        """Wait until the next request slot is available. Returns False if stopped."""
        while True:
            if stop_event and stop_event.is_set():
                return False

            with self._lock:
                now = time.monotonic()
                gate = max(self._next_allowed_at, self._paused_until)
                if now >= gate:
                    self._next_allowed_at = now + self._current_delay
                    return True
                wait_for = gate - now

            if stop_event:
                if stop_event.wait(min(wait_for, 0.25)):
                    return False
            else:
                time.sleep(min(wait_for, 0.25))

    def record_success(self) -> None:
        """Gradually recover pacing delay after consecutive clean responses."""
        with self._lock:
            self._clean_streak += 1
            if (
                self._current_delay > self.base_delay
                and self._clean_streak >= self.recovery_threshold
            ):
                self._current_delay = max(self.base_delay, self._current_delay * 0.75)
                self._clean_streak = 0

    def record_throttle(
        self,
        retry_after_header: Optional[str] = None,
    ) -> float:
        """Increase pacing delay and pause all workers briefly. Returns pause seconds."""
        retry_after = parse_retry_after(retry_after_header)
        with self._lock:
            self.throttle_events += 1
            self._clean_streak = 0

            stepped = max(self.base_delay, self._current_delay, 0.25) * self.backoff_factor
            self._current_delay = min(self.max_delay, stepped)

            jitter = random.uniform(0.05, 0.35)
            pause = min(
                self.max_delay,
                max(self._current_delay, retry_after or 0.0) + jitter,
            )
            now = time.monotonic()
            self._paused_until = max(self._paused_until, now + pause)
            return pause
