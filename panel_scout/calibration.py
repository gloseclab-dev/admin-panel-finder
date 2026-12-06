"""Baseline soft-404 calibration using randomized non-existent paths."""

from __future__ import annotations

import uuid
from typing import Optional
from urllib.parse import urlparse

import requests

from panel_scout.models import BaselineProfile, BaselineSample
from panel_scout.utils import (
    build_candidate_url,
    compute_text_hash,
    extract_title,
    normalize_body_text,
    read_response_body,
    response_content_length,
)


def _decode_slice(resp: requests.Response, max_bytes: int) -> str:
    content = read_response_body(resp, max_bytes)
    encoding = resp.encoding or resp.apparent_encoding or "utf-8"
    return content.decode(encoding, errors="replace")


def calibrate_baseline(
    session: requests.Session,
    base_url: str,
    timeout: float = 8.0,
    follow_redirects: bool = True,
    max_body_bytes: int = 65536,
    probe_count: int = 3,
    verify_ssl: bool = True,
) -> BaselineProfile:
    """Probe random non-existent paths to fingerprint soft-404 and catch-all behavior."""
    profile = BaselineProfile()
    token = uuid.uuid4().hex[:12]
    probe_templates = [
        f"__ps_nonexistent_{token}",
        f"__ps_nonexistent_{token}_dir/",
        f"__ps_nonexistent_{token}.php",
    ][: max(1, probe_count)]

    lengths: list[int] = []
    for probe_path in probe_templates:
        url = build_candidate_url(base_url, probe_path)
        try:
            with session.get(
                url,
                timeout=timeout,
                allow_redirects=follow_redirects,
                verify=verify_ssl,
                stream=True,
            ) as resp:
                body = _decode_slice(resp, max_body_bytes)
        except requests.RequestException as exc:
            profile.notes.append(f"Calibration probe {probe_path} failed: {exc}")
            continue

        norm_text = normalize_body_text(
            body, reflected_tokens=(probe_path, token, probe_path.rstrip("/"))
        )
        final_parsed = urlparse(resp.url)
        sample = BaselineSample(
            probe_path=probe_path,
            status_code=resp.status_code,
            content_length=response_content_length(resp),
            normalized_text=norm_text,
            text_hash=compute_text_hash(norm_text),
            title=extract_title(body),
            final_url=resp.url,
            final_path=final_parsed.path or "/",
            content_type=resp.headers.get("Content-Type", "").split(";")[0].strip().lower(),
        )
        profile.samples.append(sample)
        lengths.append(sample.content_length)

        if sample.status_code not in (404, 410):
            profile.soft_404_detected = True
            profile.catch_all_statuses.add(sample.status_code)
            if resp.history or sample.final_path != f"/{probe_path}":
                profile.redirect_target_paths.add(sample.final_path)

    if lengths:
        min_len = min(lengths)
        max_len = max(lengths)
        tolerance = max(120, int(max_len * 0.12))
        profile.length_min = max(0, min_len - tolerance)
        profile.length_max = max_len + tolerance

    if profile.soft_404_detected:
        statuses = ", ".join(str(s) for s in sorted(profile.catch_all_statuses))
        profile.notes.append(
            f"Catch-all / soft-404 behavior detected on random probes (status: {statuses})."
        )
    elif profile.samples:
        profile.notes.append("Target returns standard 404/410 for non-existent paths.")
    else:
        profile.notes.append("Baseline calibration received no HTTP responses.")

    return profile


def match_baseline(
    status_code: int,
    content_length: int,
    normalized_text: str,
    text_hash: str,
    final_path: str,
    baseline: Optional[BaselineProfile],
) -> tuple[bool, float, str]:
    """Check whether a response matches the soft-404 baseline profile.

    Returns (is_soft_404, best_similarity, reason).
    """
    from panel_scout.utils import text_similarity

    if not baseline or not baseline.samples:
        return False, 0.0, ""

    best_sim = 0.0
    for sample in baseline.samples:
        if status_code != sample.status_code:
            continue

        if text_hash == sample.text_hash:
            return True, 1.0, f"Matches soft-404 baseline hash (HTTP {status_code})"

        if (
            baseline.redirect_target_paths
            and final_path in baseline.redirect_target_paths
            and status_code in baseline.catch_all_statuses
        ):
            sim = text_similarity(normalized_text, sample.normalized_text)
            if sim >= 0.70:
                return (
                    True,
                    sim,
                    f"Matches baseline redirect target {final_path!r} ({sim:.0%} similar)",
                )

        sim = text_similarity(normalized_text, sample.normalized_text)
        best_sim = max(best_sim, sim)
        if sim >= 0.85:
            return (
                True,
                sim,
                f"Matches soft-404 baseline body ({sim:.0%} similar, HTTP {status_code})",
            )

        if (
            baseline.soft_404_detected
            and baseline.length_min <= content_length <= baseline.length_max
            and sim >= 0.72
        ):
            return (
                True,
                sim,
                f"Matches catch-all length band & body ({sim:.0%} similar)",
            )

    return False, best_sim, ""
