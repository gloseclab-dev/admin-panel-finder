"""Wordlist loading, normalization, %EXT% expansion, and related-path expansion."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence

from panel_scout.models import DEFAULT_EXTENSIONS

_RELATED_SUFFIXES = (
    "login",
    "login.php",
    "index.php",
    "dashboard",
    "admin",
    "auth",
    "signin",
)

_SKIP_RELATED_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".css",
    ".ico",
    ".svg",
    ".txt",
)


def parse_extensions(raw: str | Sequence[str]) -> tuple[str, ...]:
    """Parse a comma-separated string or sequence of file extensions."""
    if isinstance(raw, str):
        parts = [item.strip().lstrip(".") for item in raw.split(",")]
    else:
        parts = [str(item).strip().lstrip(".") for item in raw]
    seen: set[str] = set()
    cleaned: list[str] = []
    for ext in parts:
        if ext and ext not in seen:
            seen.add(ext)
            cleaned.append(ext)
    return tuple(cleaned)


def normalize_wordlist_lines(
    lines: Iterable[str],
    extensions: Sequence[str] = DEFAULT_EXTENSIONS,
) -> list[str]:
    """Clean, expand %EXT% placeholders, and deduplicate wordlist entries."""
    seen: set[str] = set()
    candidates: list[str] = []

    for raw_line in lines:
        entry = raw_line.strip()
        if not entry or entry.startswith("#"):
            continue
        entry = entry.lstrip("/")
        if not entry:
            continue

        if "%EXT%" in entry:
            expanded = [
                entry.replace("%EXT%", ext.lstrip("."))
                for ext in extensions
                if ext.strip()
            ]
        else:
            expanded = [entry]

        for item in expanded:
            if item not in seen:
                seen.add(item)
                candidates.append(item)

    return candidates


def load_wordlist(
    wordlist_path: str | Path,
    extensions: Sequence[str] = DEFAULT_EXTENSIONS,
) -> list[str]:
    """Load and normalize candidate paths from a wordlist file."""
    path = Path(wordlist_path)
    if not path.is_file():
        raise FileNotFoundError(f"Wordlist file not found: {path}")
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        return normalize_wordlist_lines(handle, extensions=extensions)


def generate_related_paths(
    hit_path: str,
    seen: set[str],
    extensions: Sequence[str] = DEFAULT_EXTENSIONS,
    max_items: int = 6,
) -> list[str]:
    """Derive bounded secondary paths from a promising directory or panel hit."""
    clean = hit_path.strip("/")
    if not clean or max_items <= 0:
        return []

    lower = clean.lower()
    if any(lower.endswith(ext) for ext in _SKIP_RELATED_EXTENSIONS):
        return []

    # If the hit looks like a file (e.g. admin/login.php), expand from its parent directory.
    last_segment = clean.rsplit("/", 1)[-1]
    if "." in last_segment:
        stem = clean.rsplit("/", 1)[0] if "/" in clean else ""
    else:
        stem = clean

    if not stem:
        return []

    dynamic_suffixes: list[str] = list(_RELATED_SUFFIXES)
    for ext in extensions[:2]:
        ext_clean = ext.lstrip(".")
        if ext_clean:
            dynamic_suffixes.append(f"login.{ext_clean}")
            dynamic_suffixes.append(f"admin.{ext_clean}")

    results: list[str] = []
    for suffix in dynamic_suffixes:
        candidate = f"{stem}/{suffix}"
        if candidate not in seen and candidate not in results:
            results.append(candidate)
        if len(results) >= max_items:
            break
    return results
