"""Tests for adaptive rate limiting and Retry-After parsing."""

from __future__ import annotations

import threading
import unittest

from panel_scout.ratelimit import AdaptiveRateLimiter, parse_retry_after


class RateLimiterTests(unittest.TestCase):
    def test_parse_retry_after_numeric_and_invalid(self) -> None:
        self.assertEqual(parse_retry_after("2"), 2.0)
        self.assertEqual(parse_retry_after("0.5"), 0.5)
        self.assertIsNone(parse_retry_after(""))
        self.assertIsNone(parse_retry_after("not-a-date"))

    def test_backoff_and_recovery(self) -> None:
        limiter = AdaptiveRateLimiter(
            base_delay=0.05, max_delay=2.0, backoff_factor=2.0, recovery_threshold=3
        )
        self.assertAlmostEqual(limiter.current_delay, 0.05)

        pause = limiter.record_throttle(retry_after_header="0.1")
        self.assertGreaterEqual(pause, 0.5)
        self.assertGreater(limiter.current_delay, 0.05)
        self.assertEqual(limiter.throttle_events, 1)

        after_throttle = limiter.current_delay
        for _ in range(3):
            limiter.record_success()
        self.assertLess(limiter.current_delay, after_throttle)

    def test_acquire_returns_false_when_stopped(self) -> None:
        limiter = AdaptiveRateLimiter(base_delay=0.01)
        stop = threading.Event()
        stop.set()
        self.assertFalse(limiter.acquire(stop_event=stop))


if __name__ == "__main__":
    unittest.main()
