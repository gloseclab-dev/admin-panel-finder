#!/usr/bin/env python3
"""Legacy entrypoint wrapper preserved for backward compatibility.

Use `python panel_scout.py` or `python -m panel_scout.cli` for new invocations.
"""

from __future__ import annotations

import sys

from panel_scout.cli import main

if __name__ == "__main__":
    sys.exit(main())
