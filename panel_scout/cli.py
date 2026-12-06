"""Command-line interface for Panel Scout."""

from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

import urllib3

from panel_scout import __version__
from panel_scout.banner import print_banner
from panel_scout.engine import ReconEngine
from panel_scout.export import export_csv, export_json
from panel_scout.models import (
    DEFAULT_EXTENSIONS,
    DEFAULT_USER_AGENT,
    BaselineProfile,
    Category,
    ProbeResult,
    ScanConfig,
    ScanSummary,
)
from panel_scout.wordlist import parse_extensions

LEGAL_NOTICE = (
    "AUTHORIZED TESTING ONLY: Only scan systems you own or have explicit "
    "written permission to assess."
)


def parse_headers(raw_headers: Sequence[str]) -> dict[str, str]:
    """Parse repeatable 'Name: Value' header flags into a dictionary."""
    headers: dict[str, str] = {}
    for item in raw_headers:
        if ":" not in item:
            raise argparse.ArgumentTypeError(
                f"Invalid header format {item!r}; expected 'Name: Value'."
            )
        name, value = item.split(":", 1)
        clean_name = name.strip()
        if not clean_name:
            raise argparse.ArgumentTypeError(
                f"Header name cannot be empty in {item!r}."
            )
        headers[clean_name] = value.strip()
    return headers


def parse_status_filter(raw: Optional[str]) -> Optional[set[int]]:
    """Parse comma-separated HTTP status codes."""
    if not raw:
        return None
    codes: set[int] = set()
    for part in raw.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        try:
            codes.add(int(cleaned))
        except ValueError as exc:
            raise argparse.ArgumentTypeError(
                f"Invalid HTTP status code: {cleaned!r}"
            ) from exc
    return codes or None


def parse_category_filter(raw: Optional[str]) -> Optional[set[Category]]:
    """Parse comma-separated finding category names."""
    if not raw:
        return None
    valid = {cat.value: cat for cat in Category}
    selected: set[Category] = set()
    for part in raw.split(","):
        cleaned = part.strip().lower()
        if not cleaned:
            continue
        if cleaned not in valid:
            choices = ", ".join(sorted(valid))
            raise argparse.ArgumentTypeError(
                f"Unknown category {cleaned!r}. Valid choices: {choices}"
            )
        selected.add(valid[cleaned])
    return selected or None


_BANNER_SUPPRESS_FLAGS = frozenset(
    {"--no-banner", "-q", "--quiet", "--gui", "--version"}
)


def _should_suppress_banner(raw_argv: Sequence[str]) -> bool:
    for token in raw_argv:
        if token in _BANNER_SUPPRESS_FLAGS:
            return True
        if token.startswith("-") and not token.startswith("--") and "q" in token[1:]:
            return True
    return False


class _PanelScoutArgumentParser(argparse.ArgumentParser):
    """ArgumentParser subclass that prints the startup banner before help output."""

    def __init__(self, *args: object, suppress_banner: bool = False, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.suppress_banner = suppress_banner
        self.banner_printed = False

    def print_help(self, file: Optional[object] = None) -> None:
        target = sys.stdout if file is None else file
        if not self.suppress_banner and not self.banner_printed:
            print_banner(version=__version__, stream=target)  # type: ignore[arg-type]
            self.banner_printed = True
        super().print_help(file)  # type: ignore[arg-type]


def build_parser(raw_argv: Optional[Sequence[str]] = None) -> _PanelScoutArgumentParser:
    """Create the argparse CLI parser."""
    suppress = _should_suppress_banner(raw_argv or ())
    parser = _PanelScoutArgumentParser(
        prog="panel-scout",
        suppress_banner=suppress,
        description=(
            "Smart admin & authentication panel reconnaissance tool with soft-404 "
            "calibration, confidence scoring, and adaptive rate limiting."
        ),
    )
    parser.add_argument(
        "-u",
        "--url",
        help="Target URL or hostname (e.g. https://example.com or example.com).",
    )
    parser.add_argument(
        "-w",
        "--wordlist",
        default="link.txt",
        help="Path to candidate wordlist (default: link.txt).",
    )
    parser.add_argument(
        "-e",
        "--extensions",
        default=",".join(DEFAULT_EXTENSIONS),
        help="Comma-separated extensions for %%EXT%% placeholders (default: php,asp,aspx,html,js).",
    )
    parser.add_argument(
        "--expand",
        action="store_true",
        help="Enable smart related-path expansion on strong primary hits.",
    )
    parser.add_argument(
        "-t",
        "--threads",
        type=int,
        default=10,
        help="Concurrent worker threads (default: 10).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=8.0,
        help="Per-request timeout in seconds (default: 8.0).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.05,
        help="Base delay between requests in seconds (default: 0.05).",
    )
    parser.add_argument(
        "-A",
        "--user-agent",
        default=DEFAULT_USER_AGENT,
        help="Custom User-Agent string.",
    )
    parser.add_argument(
        "-H",
        "--header",
        action="append",
        default=[],
        help="Custom HTTP header in 'Name: Value' format (repeatable).",
    )
    parser.add_argument(
        "--proxy",
        help="Optional HTTP/HTTPS proxy URL (e.g. http://127.0.0.1:8080).",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Disable TLS certificate verification.",
    )
    parser.add_argument(
        "--no-redirects",
        action="store_true",
        help="Do not follow HTTP redirects.",
    )
    parser.add_argument(
        "--min-confidence",
        type=int,
        default=40,
        help="Minimum confidence score (0-100) to report findings (default: 40).",
    )
    parser.add_argument(
        "--status",
        help="Filter findings by comma-separated status codes (e.g. 200,302,401,403).",
    )
    parser.add_argument(
        "--category",
        help="Filter findings by category (e.g. login_panel,admin_indicator,auth_wall).",
    )
    parser.add_argument(
        "--include-soft404",
        action="store_true",
        help="Include soft-404 responses in output.",
    )
    parser.add_argument(
        "--include-errors",
        action="store_true",
        help="Include connection/timeout errors in output.",
    )
    parser.add_argument(
        "--json",
        dest="json_out",
        help="Export scan summary and findings to a JSON file.",
    )
    parser.add_argument(
        "--csv",
        dest="csv_out",
        help="Export findings to a CSV file.",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress banner and progress chatter; print findings only.",
    )
    parser.add_argument(
        "--no-banner",
        action="store_true",
        help="Suppress the startup banner.",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Launch the optional lightweight desktop GUI.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def build_scan_config(args: argparse.Namespace) -> ScanConfig:
    """Convert parsed CLI arguments into a ScanConfig instance."""
    return ScanConfig(
        target_url=args.url or "",
        wordlist_path=args.wordlist,
        threads=max(1, args.threads),
        timeout=max(0.5, args.timeout),
        delay=max(0.0, args.delay),
        user_agent=args.user_agent,
        headers=parse_headers(args.header),
        extensions=parse_extensions(args.extensions),
        expand_related=args.expand,
        follow_redirects=not args.no_redirects,
        verify_ssl=not args.insecure,
        proxy=args.proxy,
        min_confidence=max(0, min(100, args.min_confidence)),
        status_filter=parse_status_filter(args.status),
        category_filter=parse_category_filter(args.category),
        include_soft_404=args.include_soft404,
        include_errors=args.include_errors,
    )


def _format_finding(result: ProbeResult) -> str:
    status = str(result.status_code) if result.status_code is not None else "ERR"
    title_part = f" | title={result.title!r}" if result.title else ""
    redirect_part = (
        f" -> {result.final_url}"
        if result.final_url and result.final_url != result.url
        else ""
    )
    reasons_part = "; ".join(result.reasons[:3])
    return (
        f"[{result.confidence:>3}%] [{status}] [{result.category.value}] "
        f"{result.url}{redirect_part}{title_part} ({reasons_part})"
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser(raw_argv=raw_argv)

    if not raw_argv:
        parser.print_help()
        return 0

    args = parser.parse_args(raw_argv)

    try:
        config = build_scan_config(args)
    except argparse.ArgumentTypeError as exc:
        parser.error(str(exc))

    if not config.verify_ssl:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    if args.gui:
        from panel_scout.gui import launch_gui

        launch_gui(initial_config=config)
        return 0

    if not config.target_url.strip():
        parser.error("the following arguments are required: -u/--url (unless --gui is used)")

    if not args.quiet:
        if not args.no_banner and not parser.banner_printed:
            print_banner(version=__version__)
            parser.banner_printed = True
        elif args.no_banner:
            print(f"Panel Scout v{__version__}")
        print(LEGAL_NOTICE)
        print("-" * 72)

    def on_event(event_type: str, payload: object) -> None:
        if event_type == "calibration" and isinstance(payload, BaselineProfile):
            if not args.quiet:
                for note in payload.notes:
                    print(f"[baseline] {note}")
        elif event_type == "rate_limit" and isinstance(payload, dict):
            if not args.quiet:
                print(
                    f"[throttle] {payload['reason']} on {payload['path']} -> "
                    f"pausing {payload['pause_seconds']}s (delay={payload['current_delay']}s)"
                )
        elif event_type == "finding" and isinstance(payload, ProbeResult):
            print(_format_finding(payload), flush=True)

    engine = ReconEngine(config=config, on_event=on_event)
    try:
        findings, summary = engine.run()
    except KeyboardInterrupt:
        if not args.quiet:
            print("\n[!] Interrupted by user; stopping workers...")
        engine.stop()
        return 130
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json_out:
        out_path = export_json(args.json_out, findings, summary)
        if not args.quiet:
            print(f"[export] JSON written to {out_path}")
    if args.csv_out:
        out_path = export_csv(args.csv_out, findings)
        if not args.quiet:
            print(f"[export] CSV written to {out_path}")

    if not args.quiet:
        print("-" * 72)
        print(
            f"Completed {summary.completed}/{summary.total_candidates} probes in "
            f"{summary.elapsed_seconds:.2f}s | Findings: {summary.findings_count} | "
            f"Soft-404 suppressed: {summary.soft_404_suppressed} | "
            f"Throttles: {summary.rate_limit_events} | Errors: {summary.errors_count}"
        )

    return 0
