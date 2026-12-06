"""Shared URL, HTML, and text-fingerprinting helpers."""

from __future__ import annotations

import hashlib
import html
import re
from difflib import SequenceMatcher
from typing import Iterable
from urllib.parse import urljoin, urlparse, urlunparse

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
    """Join a normalized base URL and candidate relative path safely."""
    clean_path = path.lstrip("/")
    return urljoin(f"{base_url.rstrip('/')}/", clean_path)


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
