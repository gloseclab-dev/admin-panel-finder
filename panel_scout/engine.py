"""Core concurrent reconnaissance engine shared by CLI and GUI."""

from __future__ import annotations

from collections import deque
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
import threading
import time
from typing import Optional

import requests
from requests.adapters import HTTPAdapter

from panel_scout.calibration import calibrate_baseline
from panel_scout.classifier import classify_response
from panel_scout.models import (
    BaselineProfile,
    Category,
    ProbeResult,
    ScanConfig,
    ScanEventCallback,
    ScanSummary,
)
from panel_scout.ratelimit import AdaptiveRateLimiter
from panel_scout.utils import (
    build_candidate_url,
    normalize_base_url,
    read_response_body,
)
from panel_scout.wordlist import generate_related_paths, load_wordlist

_EXPANDABLE_CATEGORIES = {
    Category.LOGIN_PANEL,
    Category.ADMIN_INDICATOR,
    Category.AUTH_WALL,
}


def should_include_finding(result: ProbeResult, config: ScanConfig) -> bool:
    """Apply user-configured status, category, soft-404, error, and confidence filters."""
    if result.category == Category.NOT_FOUND:
        return False
    if result.is_soft_404 and not config.include_soft_404:
        return False
    if result.category == Category.ERROR and not config.include_errors:
        return False
    if config.status_filter is not None and result.status_code not in config.status_filter:
        return False
    if config.category_filter is not None and result.category not in config.category_filter:
        return False
    if not result.is_soft_404 and result.category != Category.ERROR:
        if result.confidence < config.min_confidence:
            return False
    return True


class ReconEngine:
    """Coordinates baseline calibration, adaptive rate-limited probing, and scoring."""

    def __init__(
        self,
        config: ScanConfig,
        on_event: Optional[ScanEventCallback] = None,
        max_retries: int = 2,
    ) -> None:
        self.config = config
        self.on_event = on_event
        self.max_retries = max(0, max_retries)
        self._stop_event = threading.Event()
        self._rate_limiter = AdaptiveRateLimiter(base_delay=config.delay)
        self._thread_local = threading.local()
        self._sessions: list[requests.Session] = []
        self._sessions_lock = threading.Lock()

    def stop(self) -> None:
        """Signal the running scan to stop cooperatively."""
        self._stop_event.set()

    @property
    def is_stopped(self) -> bool:
        return self._stop_event.is_set()

    def _emit(self, event_type: str, payload: object) -> None:
        if self.on_event is not None:
            self.on_event(event_type, payload)

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        pool_size = max(4, self.config.threads + 2)
        adapter = HTTPAdapter(pool_connections=pool_size, pool_maxsize=pool_size)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        session.max_redirects = self.config.max_redirects
        session.headers.update({"User-Agent": self.config.user_agent})
        if self.config.headers:
            session.headers.update(self.config.headers)
        if self.config.proxy:
            session.proxies.update({"http": self.config.proxy, "https": self.config.proxy})
        return session

    def _get_thread_session(self) -> requests.Session:
        session = getattr(self._thread_local, "session", None)
        if session is None:
            session = self._build_session()
            self._thread_local.session = session
            with self._sessions_lock:
                self._sessions.append(session)
        return session

    def _close_all_sessions(self) -> None:
        with self._sessions_lock:
            for session in self._sessions:
                session.close()
            self._sessions.clear()

    def _probe_one(
        self,
        base_url: str,
        path: str,
        baseline: Optional[BaselineProfile],
        expanded_from: Optional[str],
    ) -> ProbeResult:
        session = self._get_thread_session()
        url = build_candidate_url(base_url, path)
        last_error: Optional[str] = None
        last_result: Optional[ProbeResult] = None

        for attempt in range(self.max_retries + 1):
            if not self._rate_limiter.acquire(self._stop_event):
                return ProbeResult(
                    path=path,
                    url=url,
                    final_url=url,
                    status_code=None,
                    content_length=0,
                    response_time_ms=0.0,
                    title="",
                    category=Category.ERROR,
                    confidence=0,
                    reasons=["Scan aborted"],
                    expanded_from=expanded_from,
                    error="aborted",
                )

            started = time.perf_counter()
            try:
                with session.get(
                    url,
                    timeout=self.config.timeout,
                    allow_redirects=self.config.follow_redirects,
                    verify=self.config.verify_ssl,
                    stream=True,
                ) as resp:
                    read_response_body(resp, self.config.max_body_bytes)
                    elapsed_ms = (time.perf_counter() - started) * 1000.0
                    result = classify_response(
                        path=path,
                        url=url,
                        resp=resp,
                        response_time_ms=elapsed_ms,
                        baseline=baseline,
                        max_body_bytes=self.config.max_body_bytes,
                        expanded_from=expanded_from,
                    )
            except requests.RequestException as exc:
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                last_error = str(exc)
                if attempt < self.max_retries and not self._stop_event.is_set():
                    pause = self._rate_limiter.record_throttle()
                    self._emit(
                        "rate_limit",
                        {
                            "path": path,
                            "reason": type(exc).__name__,
                            "pause_seconds": round(pause, 2),
                            "current_delay": round(self._rate_limiter.current_delay, 2),
                        },
                    )
                    continue
                return ProbeResult(
                    path=path,
                    url=url,
                    final_url=url,
                    status_code=None,
                    content_length=0,
                    response_time_ms=elapsed_ms,
                    title="",
                    category=Category.ERROR,
                    confidence=0,
                    reasons=[f"Request error: {type(exc).__name__}"],
                    expanded_from=expanded_from,
                    error=last_error,
                )

            last_result = result

            if resp.status_code in (429, 503):
                pause = self._rate_limiter.record_throttle(
                    resp.headers.get("Retry-After")
                )
                self._emit(
                    "rate_limit",
                    {
                        "path": path,
                        "reason": f"HTTP {resp.status_code}",
                        "pause_seconds": round(pause, 2),
                        "current_delay": round(self._rate_limiter.current_delay, 2),
                    },
                )
                if attempt < self.max_retries and not self._stop_event.is_set():
                    continue
                return result

            self._rate_limiter.record_success()
            return result

        # Fallback if loop finishes unexpectedly
        return last_result or ProbeResult(
            path=path,
            url=url,
            final_url=url,
            status_code=None,
            content_length=0,
            response_time_ms=0.0,
            title="",
            category=Category.ERROR,
            confidence=0,
            reasons=[last_error or "Unknown probe failure"],
            expanded_from=expanded_from,
            error=last_error,
        )

    def run(
        self,
        candidates_override: Optional[list[str]] = None,
    ) -> tuple[list[ProbeResult], ScanSummary]:
        """Execute baseline calibration and scan all candidate paths."""
        started_at = time.perf_counter()
        base_url = normalize_base_url(self.config.target_url)

        candidates = (
            list(candidates_override)
            if candidates_override is not None
            else load_wordlist(self.config.wordlist_path, self.config.extensions)
        )

        accepted_candidates: list[str] = []
        rejected_candidates: list[str] = []
        for candidate in candidates:
            try:
                build_candidate_url(base_url, candidate)
            except ValueError:
                rejected_candidates.append(candidate)
            else:
                accepted_candidates.append(candidate)
        candidates = accepted_candidates

        summary = ScanSummary(target_url=base_url, total_candidates=len(candidates))
        findings: list[ProbeResult] = []
        seen_paths: set[str] = set(candidates)
        queue: deque[tuple[str, Optional[str]]] = deque((p, None) for p in candidates)

        calibration_session = self._build_session()
        try:
            for candidate in rejected_candidates:
                self._emit("warning", f"Skipped out-of-scope candidate: {candidate}")
            self._emit("status", f"Calibrating soft-404 baseline for {base_url}...")
            baseline = calibrate_baseline(
                session=calibration_session,
                base_url=base_url,
                timeout=self.config.timeout,
                follow_redirects=self.config.follow_redirects,
                max_body_bytes=self.config.max_body_bytes,
                probe_count=self.config.calibration_probes,
                verify_ssl=self.config.verify_ssl,
            )
            calibration_session.close()
            summary.baseline = baseline
            self._emit("calibration", baseline)

            max_workers = max(1, self.config.threads)
            in_flight: dict[Future[ProbeResult], tuple[str, Optional[str]]] = {}

            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                while (queue or in_flight) and not self._stop_event.is_set():
                    while queue and len(in_flight) < max_workers and not self._stop_event.is_set():
                        path, expanded_from = queue.popleft()
                        future = executor.submit(
                            self._probe_one,
                            base_url,
                            path,
                            baseline,
                            expanded_from,
                        )
                        in_flight[future] = (path, expanded_from)

                    if not in_flight:
                        break

                    done, _ = wait(
                        in_flight.keys(),
                        timeout=0.25,
                        return_when=FIRST_COMPLETED,
                    )

                    for future in done:
                        in_flight.pop(future, None)
                        result = future.result()
                        if result.error == "aborted":
                            continue

                        summary.completed += 1
                        if result.is_soft_404:
                            summary.soft_404_suppressed += 1
                        if result.category == Category.ERROR:
                            summary.errors_count += 1

                        # Optional smart related-path expansion on strong primary hits.
                        if (
                            self.config.expand_related
                            and result.expanded_from is None
                            and not result.is_soft_404
                            and (
                                result.category in _EXPANDABLE_CATEGORIES
                                or result.confidence >= 60
                            )
                        ):
                            extra = generate_related_paths(
                                hit_path=result.path,
                                seen=seen_paths,
                                extensions=self.config.extensions,
                                max_items=self.config.max_expanded_per_hit,
                            )
                            for extra_path in extra:
                                seen_paths.add(extra_path)
                                queue.append((extra_path, result.path))
                            if extra:
                                summary.expanded_added += len(extra)
                                summary.total_candidates += len(extra)

                        if should_include_finding(result, self.config):
                            findings.append(result)
                            summary.findings_count += 1
                            self._emit("finding", result)

                        self._emit(
                            "progress",
                            {
                                "completed": summary.completed,
                                "total": summary.total_candidates,
                                "findings": summary.findings_count,
                                "soft_404_suppressed": summary.soft_404_suppressed,
                            },
                        )

                if self._stop_event.is_set():
                    summary.aborted = True
                    for pending in list(in_flight):
                        pending.cancel()
        finally:
            calibration_session.close()
            self._close_all_sessions()

        summary.rate_limit_events = self._rate_limiter.throttle_events
        summary.elapsed_seconds = round(time.perf_counter() - started_at, 2)
        findings.sort(key=lambda item: (-item.confidence, item.path))
        self._emit("complete", summary)
        return findings, summary
