"""JSON and CSV export helpers shared by the CLI and GUI."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Sequence

from panel_scout.models import ProbeResult, ScanSummary

CSV_FIELDS = (
    "path",
    "url",
    "final_url",
    "status_code",
    "category",
    "confidence",
    "title",
    "content_length",
    "response_time_ms",
    "is_soft_404",
    "expanded_from",
    "reasons",
    "redirect_chain",
    "server_header",
    "auth_header",
    "content_type",
    "error",
)


def export_json(
    output_path: str | Path,
    findings: Sequence[ProbeResult],
    summary: ScanSummary,
) -> Path:
    """Write scan summary and classified findings to a JSON file."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "target_url": summary.target_url,
        "summary": {
            "total_candidates": summary.total_candidates,
            "completed": summary.completed,
            "findings_count": summary.findings_count,
            "soft_404_suppressed": summary.soft_404_suppressed,
            "errors_count": summary.errors_count,
            "rate_limit_events": summary.rate_limit_events,
            "expanded_added": summary.expanded_added,
            "elapsed_seconds": summary.elapsed_seconds,
            "aborted": summary.aborted,
            "soft_404_baseline_detected": (
                summary.baseline.soft_404_detected if summary.baseline else False
            ),
            "baseline_notes": summary.baseline.notes if summary.baseline else [],
        },
        "findings": [item.to_dict() for item in findings],
    }
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    return path


def export_csv(
    output_path: str | Path,
    findings: Sequence[ProbeResult],
) -> Path:
    """Write classified findings to a CSV file."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for item in findings:
            row = item.to_dict()
            row["reasons"] = "; ".join(item.reasons)
            row["redirect_chain"] = " -> ".join(
                f"{hop.status_code}:{hop.url}" for hop in item.redirect_chain
            )
            writer.writerow({key: row.get(key, "") for key in CSV_FIELDS})
    return path
