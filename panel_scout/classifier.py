"""Smart HTTP response classification and confidence scoring."""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlparse

import requests

from panel_scout.calibration import match_baseline
from panel_scout.models import BaselineProfile, Category, ProbeResult, RedirectHop
from panel_scout.utils import (
    compute_text_hash,
    extract_title,
    normalize_body_text,
    response_content_length,
)

_PASSWORD_INPUT_RE = re.compile(
    r"<input\b[^>]*\btype\s*=\s*['\"]?password['\"]?", re.IGNORECASE
)
_FORM_RE = re.compile(r"<form\b[^>]*>", re.IGNORECASE)
_USERNAME_INPUT_RE = re.compile(
    r"<input\b[^>]*\b(?:name|id)\s*=\s*['\"]?(?:user(?:name)?|login|email|admin|uname|log)['\"]?",
    re.IGNORECASE,
)
_CSRF_RE = re.compile(r"(?:csrf|_token|authenticity_token|__viewstate)", re.IGNORECASE)
_DIR_LISTING_RE = re.compile(r"<title>\s*index of /", re.IGNORECASE)

_ADMIN_TITLE_KEYWORDS = (
    "admin",
    "administrator",
    "administration",
    "control panel",
    "cpanel",
    "dashboard",
    "phpmyadmin",
    "webmail",
    "webadmin",
    "typo3",
    "plesk",
    "directadmin",
    "portainer",
    "grafana",
    "jenkins",
)

_LOGIN_TEXT_KEYWORDS = (
    "sign in",
    "log in",
    "login",
    "username",
    "password",
    "forgot password",
    "wp-login",
    "two-factor",
    "2fa",
    "authentication required",
)

_SOFT_404_PHRASES = (
    "page not found",
    "404 not found",
    "cannot be found",
    "does not exist",
    "the requested url was not found",
    "no such file or directory",
)

_AUTH_REDIRECT_TOKENS = (
    "login",
    "signin",
    "sign-in",
    "auth",
    "sso",
    "oauth",
    "saml",
    "cas/",
)

_ADMIN_PATH_HINTS = (
    "admin",
    "cpanel",
    "manage",
    "dashboard",
    "phpmyadmin",
    "wp-login",
    "control",
    "console",
    "portal",
    "supervisor",
    "sysadm",
)


def classify_response(
    path: str,
    url: str,
    resp: requests.Response,
    response_time_ms: float,
    baseline: Optional[BaselineProfile] = None,
    max_body_bytes: int = 65536,
    expanded_from: Optional[str] = None,
) -> ProbeResult:
    """Classify an HTTP response and assign a 0-100 confidence score with reasons."""
    raw_slice = resp.content[:max_body_bytes]
    encoding = resp.encoding or resp.apparent_encoding or "utf-8"
    body = raw_slice.decode(encoding, errors="replace")

    title = extract_title(body)
    title_lower = title.lower()
    body_lower = body.lower()
    content_length = response_content_length(resp)
    final_parsed = urlparse(resp.url)
    final_path = final_parsed.path or "/"
    content_type = (
        resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
    )
    server_header = resp.headers.get("Server", "").strip()
    auth_header = resp.headers.get("WWW-Authenticate", "").strip()

    redirect_chain = [
        RedirectHop(url=hop.url, status_code=hop.status_code)
        for hop in resp.history
    ]

    norm_text = normalize_body_text(
        body, reflected_tokens=(path, path.strip("/"))
    )
    text_hash = compute_text_hash(norm_text)

    reasons: list[str] = []
    score = 0
    status = resp.status_code

    # Fast exits for hard 404/410 and rate limiting.
    if status in (404, 410):
        return ProbeResult(
            path=path,
            url=url,
            final_url=resp.url,
            status_code=status,
            content_length=content_length,
            response_time_ms=response_time_ms,
            title=title,
            category=Category.NOT_FOUND,
            confidence=0,
            reasons=[f"HTTP {status} Not Found"],
            redirect_chain=redirect_chain,
            server_header=server_header,
            auth_header=auth_header,
            content_type=content_type,
            expanded_from=expanded_from,
        )

    if status == 429:
        return ProbeResult(
            path=path,
            url=url,
            final_url=resp.url,
            status_code=status,
            content_length=content_length,
            response_time_ms=response_time_ms,
            title=title,
            category=Category.RATE_LIMITED,
            confidence=0,
            reasons=["HTTP 429 Too Many Requests"],
            redirect_chain=redirect_chain,
            server_header=server_header,
            auth_header=auth_header,
            content_type=content_type,
            expanded_from=expanded_from,
        )

    # Check soft-404 baseline first.
    is_baseline_match, _sim, baseline_reason = match_baseline(
        status_code=status,
        content_length=content_length,
        normalized_text=norm_text,
        text_hash=text_hash,
        final_path=final_path,
        baseline=baseline,
    )

    has_password_input = bool(_PASSWORD_INPUT_RE.search(body))
    has_form = bool(_FORM_RE.search(body))
    has_user_input = bool(_USERNAME_INPUT_RE.search(body))
    has_csrf = bool(_CSRF_RE.search(body))
    has_dir_listing = bool(_DIR_LISTING_RE.search(body))

    admin_title_hits = [kw for kw in _ADMIN_TITLE_KEYWORDS if kw in title_lower]
    login_body_hits = [kw for kw in _LOGIN_TEXT_KEYWORDS if kw in body_lower]
    soft_404_phrase_hits = [p for p in _SOFT_404_PHRASES if p in norm_text]

    # Auth walls (401 / 403).
    if status in (401, 403):
        if is_baseline_match:
            reasons.append(baseline_reason)
            return ProbeResult(
                path=path,
                url=url,
                final_url=resp.url,
                status_code=status,
                content_length=content_length,
                response_time_ms=response_time_ms,
                title=title,
                category=Category.SOFT_404,
                confidence=5,
                reasons=reasons,
                redirect_chain=redirect_chain,
                server_header=server_header,
                auth_header=auth_header,
                content_type=content_type,
                is_soft_404=True,
                expanded_from=expanded_from,
            )

        if status == 401:
            score += 75
            reasons.append("HTTP 401 Unauthorized")
        else:
            score += 55
            reasons.append("HTTP 403 Forbidden (protected resource)")

        if auth_header:
            score += 15
            reasons.append(f"WWW-Authenticate: {auth_header[:60]}")
        if any(h in path.lower() for h in _ADMIN_PATH_HINTS):
            score += 10
            reasons.append("Admin-like path behind auth wall")
        if admin_title_hits:
            score += 10
            reasons.append(f"Admin title indicator ({admin_title_hits[0]})")

        return ProbeResult(
            path=path,
            url=url,
            final_url=resp.url,
            status_code=status,
            content_length=content_length,
            response_time_ms=response_time_ms,
            title=title,
            category=Category.AUTH_WALL,
            confidence=min(100, score),
            reasons=reasons,
            redirect_chain=redirect_chain,
            server_header=server_header,
            auth_header=auth_header,
            content_type=content_type,
            expanded_from=expanded_from,
        )

    # Check redirects (either unfollowed 3xx or followed chain).
    redirected_to_root = bool(redirect_chain) and final_path in ("/", "/index.html", "/index.php")
    redirected_to_auth = (
        bool(redirect_chain) or 300 <= status < 400
    ) and any(tok in final_path.lower() or tok in resp.headers.get("Location", "").lower() for tok in _AUTH_REDIRECT_TOKENS)

    if is_baseline_match and not has_password_input:
        reasons.append(baseline_reason)
        return ProbeResult(
            path=path,
            url=url,
            final_url=resp.url,
            status_code=status,
            content_length=content_length,
            response_time_ms=response_time_ms,
            title=title,
            category=Category.SOFT_404,
            confidence=5,
            reasons=reasons,
            redirect_chain=redirect_chain,
            server_header=server_header,
            auth_header=auth_header,
            content_type=content_type,
            is_soft_404=True,
            expanded_from=expanded_from,
        )

    if redirected_to_root and not has_password_input and not admin_title_hits:
        reasons.append("Redirected to site root without login indicators")
        return ProbeResult(
            path=path,
            url=url,
            final_url=resp.url,
            status_code=status,
            content_length=content_length,
            response_time_ms=response_time_ms,
            title=title,
            category=Category.SOFT_404,
            confidence=10,
            reasons=reasons,
            redirect_chain=redirect_chain,
            server_header=server_header,
            auth_header=auth_header,
            content_type=content_type,
            is_soft_404=True,
            expanded_from=expanded_from,
        )

    if soft_404_phrase_hits and not has_password_input and not admin_title_hits:
        reasons.append(f"Soft-404 body text ({soft_404_phrase_hits[0]!r})")
        return ProbeResult(
            path=path,
            url=url,
            final_url=resp.url,
            status_code=status,
            content_length=content_length,
            response_time_ms=response_time_ms,
            title=title,
            category=Category.SOFT_404,
            confidence=10,
            reasons=reasons,
            redirect_chain=redirect_chain,
            server_header=server_header,
            auth_header=auth_header,
            content_type=content_type,
            is_soft_404=True,
            expanded_from=expanded_from,
        )

    # Positive indicator scoring.
    if 200 <= status < 300:
        score += 20
        reasons.append(f"HTTP {status} OK")
    elif 300 <= status < 400:
        score += 15
        location = resp.headers.get("Location", "")
        reasons.append(f"HTTP {status} redirect -> {location or resp.url}")
    elif status >= 500:
        score += 15
        reasons.append(f"HTTP {status} server error")

    if baseline and status not in baseline.catch_all_statuses and baseline.samples:
        score += 15
        reasons.append("Differs from baseline status")

    if has_password_input:
        score += 40
        reasons.append("Password input field detected")
    if has_form and has_user_input:
        score += 15
        reasons.append("Login username/email form field")
    if has_csrf:
        score += 5
        reasons.append("Form CSRF/state token present")
    if admin_title_hits:
        score += 20
        reasons.append(f"Admin title keyword: {admin_title_hits[0]}")
    if len(login_body_hits) >= 2:
        score += 10
        reasons.append(f"Login keywords: {', '.join(login_body_hits[:3])}")
    if has_dir_listing:
        score += 25
        reasons.append("Directory listing exposed")
    if redirected_to_auth:
        score += 20
        reasons.append(f"Redirect chain targets auth path ({final_path})")
    if is_baseline_match and has_password_input:
        score -= 20
        reasons.append("Body resembles baseline despite password input")

    score = max(0, min(100, score))

    # Assign final category.
    if has_password_input and (score >= 55 or admin_title_hits or len(login_body_hits) >= 2):
        category = Category.LOGIN_PANEL
    elif admin_title_hits or (has_form and has_user_input and score >= 45):
        category = Category.ADMIN_INDICATOR
    elif redirected_to_auth:
        category = Category.AUTH_WALL if 300 <= status < 400 else Category.LOGIN_PANEL
    elif redirect_chain or 300 <= status < 400:
        category = Category.REDIRECT
    else:
        category = Category.INTERESTING

    return ProbeResult(
        path=path,
        url=url,
        final_url=resp.url,
        status_code=status,
        content_length=content_length,
        response_time_ms=response_time_ms,
        title=title,
        category=category,
        confidence=score,
        reasons=reasons,
        redirect_chain=redirect_chain,
        server_header=server_header,
        auth_header=auth_header,
        content_type=content_type,
        is_soft_404=False,
        expanded_from=expanded_from,
    )
