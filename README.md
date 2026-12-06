<p align="center">
  <img src="docs/banner.png" alt="Panel Scout Banner" width="560" />
</p>
<h1 align="center">Panel Scout v3.0</h1>

> **Authorized Testing Only**
>
> This tool is intended strictly for **authorized security assessments, bug bounty testing within defined scope, and defensive auditing** of systems you own or have explicit written permission to test. Do not run reconnaissance against third-party systems without authorization.

Panel Scout is a Python 3 admin and authentication-panel reconnaissance tool modernized from the original `admin-panel-finder` script. It pairs a multi-threaded **Smart Recon Engine** (baseline soft-404 calibration, confidence-scored classification, adaptive rate limiting, and structured JSON/CSV exports) with a **TrueColor ANSI CLI** and an optional **Dark SOC Desktop GUI**.

## Visual Preview

### Dark SOC Desktop GUI (`--gui`)

![Panel Scout Dark GUI](docs/gui-preview.png)

### TrueColor CLI Banner & Help

![Panel Scout CLI Banner](docs/cli-banner.png)

## Features

- **Baseline Soft-404 Calibration**: Probes randomized non-existent paths before scanning to fingerprint catch-all `200`/`302`/`403` responses and dynamic error templates (masking reflected paths, hex nonces, and timestamps).
- **Smart Classification & Confidence Scoring (`0–100%`)**:
  - `login_panel`: `<input type="password">`, login/username form fields, CSRF tokens, and login keywords.
  - `admin_indicator`: Admin/control-panel page titles and form indicators.
  - `auth_wall`: `401`/`403` responses, `WWW-Authenticate` headers, and SSO/auth redirects.
  - `redirect` / `interesting`: Non-baseline redirects and notable non-404 endpoints.
  - `soft_404`: Filtered automatically by default when responses match the baseline fingerprint, redirect to site root, or contain not-found markers.
- **Adaptive Rate Limiting & Backoff**: Automatically throttles and backs off (honoring `Retry-After` headers) on `429`, `503`, timeouts, and connection errors, then recovers pacing after clean responses.
- **Wordlist Normalization & Smart Expansion**: Strips whitespace, removes duplicates, expands `%EXT%` templates across configurable extensions, and optionally discovers related subpaths (`--expand`) on strong primary hits.
- **TrueColor CLI Banner & Fallbacks**: 24-bit TrueColor ANSI startup banner with Windows Virtual Terminal (`ENABLE_VIRTUAL_TERMINAL_PROCESSING`) support, automatic `NO_COLOR` / non-TTY stripping, pure ASCII encoding fallback, and `--no-banner` / `--quiet` suppression.
- **Dark SOC Desktop GUI (`--gui`)**: Built on `tkinter` (`clam` dark theme) sharing `ReconEngine` over thread-safe queue events, featuring custom transparent terminal+radar icons (`assets/panel_scout.ico` / `assets/panel_scout.png`), native Windows 10/11 dark title bar & taskbar AppUserModelID integration, live KPI cards, instant search/category/confidence filtering, Finding Inspector, Live Terminal console, and JSON/CSV exports.

## Installation

Requires Python 3.10+.

```bash
pip install -r requirements.txt
```

Minimal Linux/Kali environments may need the system Tk package to use the GUI:

```bash
sudo apt install python3-tk
```

## Usage

### CLI Examples

Display the TrueColor startup banner and full CLI help:

```bash
python panel_scout.py --help
```

Basic scan using the bundled `link.txt` wordlist:

```bash
python panel_scout.py -u https://target.example.com
```

Default scan settings are `--threads 10`, `--timeout 8.0` seconds,
`--delay 0.05` seconds, and `--min-confidence 40`.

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

Filter specifically for login panels and auth walls, or suppress the banner/chatter:

```bash
python panel_scout.py -u https://target.example.com --category login_panel,auth_wall --no-banner
python panel_scout.py -u https://target.example.com --quiet --json report.json
```

Additional options include `--proxy http://127.0.0.1:8080` to route requests
through a proxy, `--insecure` to disable TLS certificate verification,
`--no-redirects` to stop following redirects, `--include-soft404` to include
soft-404 responses, and `--include-errors` to include connection and timeout
errors in the results.

Legacy entrypoint `admin-panel-finder.py` also forwards to the new CLI.

### Optional Dark SOC GUI

Launch the desktop interface (optionally pre-filling CLI flags like `-u` or `-w`):

```bash
python panel_scout.py --gui
```

## Repository Structure

- `panel_scout.py` — Top-level CLI/GUI launcher
- `panel_scout/engine.py` — Concurrent `ReconEngine` orchestrating scans
- `panel_scout/calibration.py` — Soft-404 baseline probing & similarity matching
- `panel_scout/classifier.py` — Response classification & confidence scoring
- `panel_scout/ratelimit.py` — Adaptive AIMD rate limiter & `Retry-After` backoff
- `panel_scout/wordlist.py` — Wordlist cleanup, `%EXT%` expansion, related-path generation
- `panel_scout/export.py` — Shared JSON and CSV report writers
- `panel_scout/banner.py` — TrueColor ANSI startup banner with Windows VT & ASCII fallbacks
- `panel_scout/cli.py` & `panel_scout/gui.py` — CLI (`--no-banner`, `--gui`) and Dark SOC `tkinter` GUI
- `scripts/generate_assets.py` & `assets/` — Transparent PNG (`assets/panel_scout.png`) and multi-res ICO (`assets/panel_scout.ico`) app icons
- `docs/` — Banner (`docs/banner.png`), CLI preview (`docs/cli-banner.png`), and GUI preview (`docs/gui-preview.png`)
- `link.txt` — Default candidate path wordlist
- `tests/` — Unit and local-HTTP-server integration tests

## Credits

Originally created by **mustapha bellaaziz** (`panel-scout`), refactored and extended into **Panel Scout v3.0** (**GloSecLab**).

---

<p align="center">
  Built by <strong>GloSecLab</strong> — <a href="https://www.gloseclab.com">gloseclab.com</a>
</p>

