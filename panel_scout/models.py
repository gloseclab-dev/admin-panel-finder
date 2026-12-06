"""Data models for Panel Scout configuration, calibration, and scan results."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional


class Category(str, Enum):
    """Classification buckets for probed URLs."""

    LOGIN_PANEL = "login_panel"
    ADMIN_INDICATOR = "admin_indicator"
    AUTH_WALL = "auth_wall"
    REDIRECT = "redirect"
    INTERESTING = "interesting"
    SOFT_404 = "soft_404"
    NOT_FOUND = "not_found"
    RATE_LIMITED = "rate_limited"
    ERROR = "error"


DEFAULT_USER_AGENT = (
    "PanelScout/3.0 (+https://github.com/authorized-security-testing)"
)
DEFAULT_EXTENSIONS = ("php", "asp", "aspx", "html", "js")
DEFAULT_STATUS_FILTERS = (200, 201, 204, 301, 302, 303, 307, 308, 401, 403, 500)


@dataclass
class ScanConfig:
    """Configuration for a reconnaissance run."""

    target_url: str
    wordlist_path: str = "link.txt"
    threads: int = 10
    timeout: float = 8.0
    delay: float = 0.05
    user_agent: str = DEFAULT_USER_AGENT
    headers: dict[str, str] = field(default_factory=dict)
    extensions: tuple[str, ...] = DEFAULT_EXTENSIONS
    expand_related: bool = False
    max_expanded_per_hit: int = 6
    follow_redirects: bool = True
    max_redirects: int = 5
    verify_ssl: bool = True
    proxy: Optional[str] = None
    min_confidence: int = 40
    status_filter: Optional[set[int]] = None
    category_filter: Optional[set[Category]] = None
    include_soft_404: bool = False
    include_errors: bool = False
    calibration_probes: int = 3
    max_body_bytes: int = 65536


@dataclass
class BaselineSample:
    """Single HTTP observation of a known-nonexistent path."""

    probe_path: str
    status_code: int
    content_length: int
    normalized_text: str
    text_hash: str
    title: str
    final_url: str
    final_path: str
    content_type: str


@dataclass
class BaselineProfile:
    """Aggregated soft-404 baseline signature derived from random probe paths."""

    samples: list[BaselineSample] = field(default_factory=list)
    soft_404_detected: bool = False
    catch_all_statuses: set[int] = field(default_factory=set)
    redirect_target_paths: set[str] = field(default_factory=set)
    length_min: int = 0
    length_max: int = 0
    notes: list[str] = field(default_factory=list)


@dataclass
class RedirectHop:
    """One hop in an HTTP redirect chain."""

    url: str
    status_code: int


@dataclass
class ProbeResult:
    """Classified result for a single candidate path."""

    path: str
    url: str
    final_url: str
    status_code: Optional[int]
    content_length: int
    response_time_ms: float
    title: str
    category: Category
    confidence: int
    reasons: list[str] = field(default_factory=list)
    redirect_chain: list[RedirectHop] = field(default_factory=list)
    server_header: str = ""
    auth_header: str = ""
    content_type: str = ""
    is_soft_404: bool = False
    expanded_from: Optional[str] = None
    error: Optional[str] = None

    def to_dict(self) -> dict[str, object]:
        """Serialize result to a JSON/CSV-friendly dictionary."""
        return {
            "path": self.path,
            "url": self.url,
            "final_url": self.final_url,
            "status_code": self.status_code,
            "content_length": self.content_length,
            "response_time_ms": round(self.response_time_ms, 2),
            "title": self.title,
            "category": self.category.value,
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "redirect_chain": [
                {"url": hop.url, "status_code": hop.status_code}
                for hop in self.redirect_chain
            ],
            "server_header": self.server_header,
            "auth_header": self.auth_header,
            "content_type": self.content_type,
            "is_soft_404": self.is_soft_404,
            "expanded_from": self.expanded_from,
            "error": self.error,
        }


@dataclass
class ScanSummary:
    """Aggregate statistics for a completed or stopped scan."""

    target_url: str
    total_candidates: int = 0
    completed: int = 0
    findings_count: int = 0
    soft_404_suppressed: int = 0
    errors_count: int = 0
    rate_limit_events: int = 0
    expanded_added: int = 0
    elapsed_seconds: float = 0.0
    aborted: bool = False
    baseline: Optional[BaselineProfile] = None


ScanEventCallback = Callable[[str, object], None]
