"""Shared URL, HTML, and text-fingerprinting helpers."""

from __future__ import annotations

import hashlib
import html
import re
from difflib import SequenceMatcher
from typing import Iterable
from urllib.parse import urljoin, urlparse, urlunparse

import requests

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_SCRIPT_STYLE_RE = re.compile(
    r"<(script|style|noscript)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL
)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_HEX_TOKEN_RE = re.compile(r"\b[0-9a-f]{16,64}\b", re.IGNORECASE)
_TIMESTAMP_RE = re.compile(r"\b\d{10,13}\b")


def normalize_base_url(raw_url: str) -> str:
    """Normalize a target domain or URL into a clean scheme://host[:port][/base] string."""
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("Target URL cannot be empty.")
    if "://" not in cleaned:
        cleaned = f"https://{cleaned}"
    parsed = urlparse(cleaned)
    if not parsed.netloc:
        raise ValueError(f"Invalid target URL: {raw_url!r}")
    path = parsed.path.rstrip("/")
    return urlunparse((parsed.scheme.lower(), parsed.netloc, path, "", "", ""))


def build_candidate_url(base_url: str, path: str) -> str:
    """Join a candidate path to the base URL without allowing origin changes."""
    if path.startswith("//"):
        raise ValueError(f"Protocol-relative candidate is not allowed: {path!r}")

    clean_path = path.lstrip("/")
    candidate_url = urljoin(f"{base_url.rstrip('/')}/", clean_path)
    base = urlparse(base_url)
    candidate = urlparse(candidate_url)
    try:
        same_origin = (
            base.scheme.lower() == candidate.scheme.lower()
            and (base.hostname or "").lower() == (candidate.hostname or "").lower()
            and base.port == candidate.port
        )
    except ValueError as exc:
        raise ValueError(f"Invalid candidate URL: {path!r}") from exc
    if not same_origin:
        raise ValueError(f"Candidate changes target origin: {path!r}")
    return candidate_url


def read_response_body(resp: requests.Response, max_bytes: int) -> bytes:
    """Read at most max_bytes from a streamed response and cache those bytes."""
    limit = max(0, max_bytes)
    chunks: list[bytes] = []
    total = 0
    if limit:
        for chunk in resp.iter_content(chunk_size=min(8192, limit)):
            if not chunk:
                continue
            remaining = limit - total
            chunks.append(chunk[:remaining])
            total += min(len(chunk), remaining)
            if total >= limit:
                break
    content = b"".join(chunks)
    # requests.Response.content now returns the bounded content without further reads.
    resp._content = content
    resp._content_consumed = True
    return content


def response_content_length(resp: requests.Response) -> int:
    """Return the advertised body size when valid, otherwise the cached byte count."""
    try:
        return max(0, int(resp.headers.get("Content-Length", len(resp.content))))
    except (TypeError, ValueError):
        return len(resp.content)


def extract_title(body: str) -> str:
    """Extract and sanitize the HTML <title> text if present."""
    match = _TITLE_RE.search(body)
    if not match:
        return ""
    raw = html.unescape(match.group(1))
    return _WS_RE.sub(" ", raw).strip()[:160]


def normalize_body_text(
    body: str,
    reflected_tokens: Iterable[str] = (),
    max_chars: int = 12000,
) -> str:
    """Strip markup and volatile tokens to create a stable text fingerprint."""
    stripped = _SCRIPT_STYLE_RE.sub(" ", body)
    stripped = _TAG_RE.sub(" ", stripped)
    stripped = html.unescape(stripped)
    for token in reflected_tokens:
        if token:
            stripped = stripped.replace(token, "<PROBE>")
    stripped = _HEX_TOKEN_RE.sub("<HEX>", stripped)
    stripped = _TIMESTAMP_RE.sub("<TS>", stripped)
    normalized = _WS_RE.sub(" ", stripped).strip().lower()
    return normalized[:max_chars]


def compute_text_hash(text: str) -> str:
    """Return a SHA-256 hex digest for normalized response text."""
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()


def text_similarity(a: str, b: str) -> float:
    """Compute similarity ratio [0.0, 1.0] between two normalized text strings."""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    # Bound comparison length so SequenceMatcher stays fast under concurrency.
    return SequenceMatcher(None, a[:4000], b[:4000]).ratio()
