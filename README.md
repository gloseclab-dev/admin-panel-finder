# Panel Scout

> **Authorized Testing Only**
>
> This tool is intended strictly for **authorized security assessments, bug bounty testing within defined scope, and defensive auditing** of systems you own or have explicit written permission to test. Do not run reconnaissance against third-party systems without authorization.

Panel Scout is a Python 3 admin and authentication-panel reconnaissance tool modernized from the original `admin-panel-finder` script. It replaces blind single-threaded HTTP checks with baseline soft-404 calibration, confidence-scored response classification, adaptive rate limiting, structured JSON/CSV exports, and an optional lightweight desktop GUI.

## Features

- **Baseline Soft-404 Calibration**: Probes randomized non-existent paths before scanning to fingerprint catch-all 200/302/403 responses and dynamic error templates (masking reflected tokens, hex nonces, and timestamps).
- **Smart Classification & Confidence Scoring (`0–100%`)**:
  - `login_panel`: `<input type="password">`, login/username form fields, CSRF tokens, and login keywords.
  - `admin_indicator`: Admin/control-panel page titles and form indicators.
  - `auth_wall`: `401`/`403` responses, `WWW-Authenticate` headers, and SSO/auth redirects.
  - `redirect` / `interesting`: Non-baseline redirects and notable non-404 endpoints.
  - `soft_404`: Filtered automatically by default when responses match the baseline fingerprint, redirect to site root, or contain not-found markers.
- **Adaptive Rate Limiting & Backoff**: Automatically throttles and backs off (honoring `Retry-After` headers) on `429`, `503`, timeouts, and connection errors, then recovers pacing after clean responses.
- **Wordlist Normalization & Smart Expansion**: Strips whitespace, removes duplicates, expands `%EXT%` templates across configurable extensions, and optionally discovers related subpaths (`--expand`) on strong primary hits.
- **CLI & Optional GUI**: Full `argparse` CLI with confidence/status/category filters and JSON/CSV export, plus `--gui` (`tkinter`) sharing the exact same `ReconEngine`.

## Installation

Requires Python 3.10+.

```bash
pip install -r requirements.txt
```

## Usage

### CLI Examples

Basic scan using the bundled `link.txt` wordlist:

```bash
python panel_scout.py -u https://target.example.com
```

Custom concurrency, timeout, headers, extensions, related-path expansion, and exports:

```bash
python panel_scout.py -u https://target.example.com \
  -w link.txt \
  -t 15 \
  --timeout 6 \
  --delay 0.05 \
  -e php,asp,aspx,html \
  --expand \
  -A "AuthorizedAudit/1.0" \
  -H "X-Scope: BugBounty" \
  --min-confidence 50 \
  --status 200,302,401,403 \
  --json report.json \
  --csv report.csv
```

Filter specifically for login panels and auth walls:

```bash
python panel_scout.py -u https://target.example.com --category login_panel,auth_wall
```

Legacy entrypoint `admin-panel-finder.py` also forwards to the new CLI.

### Optional GUI

Launch the dark-mode SOC desktop interface (optionally pre-filling CLI flags like `-u` or `-w`):

```bash
python panel_scout.py --gui
```

The GUI includes live KPI cards, instant search/category/confidence filtering, color-coded findings, a Finding Inspector & Live Terminal console, JSON/CSV exports, and native Windows dark title bar + taskbar icon integration (`assets/panel_scout.ico`, regenerated via `python scripts/generate_assets.py`).

## Repository Structure

- `panel_scout.py` — Top-level CLI/GUI launcher
- `panel_scout/engine.py` — Concurrent `ReconEngine` orchestrating scans
- `panel_scout/calibration.py` — Soft-404 baseline probing & similarity matching
- `panel_scout/classifier.py` — Response classification & confidence scoring
- `panel_scout/ratelimit.py` — Adaptive AIMD rate limiter & `Retry-After` backoff
- `panel_scout/wordlist.py` — Wordlist cleanup, `%EXT%` expansion, related-path generation
- `panel_scout/export.py` — Shared JSON and CSV report writers
- `panel_scout/cli.py` & `panel_scout/gui.py` — CLI and optional dark-mode `tkinter` GUI
- `scripts/generate_assets.py` & `assets/` — Transparent PNG/ICO terminal+radar app icons
- `link.txt` — Default candidate path wordlist
- `docs/screenshot.png` — Historical screenshot from the original v2 release

![Legacy v2 Screenshot](docs/screenshot.png)

## Credits

Originally created by **mustapha blaziz** (`admin-panel-finder`), refactored and extended into **Panel Scout v3**.
