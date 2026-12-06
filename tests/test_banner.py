"""Unit tests for the TrueColor startup banner and CLI banner flags."""

from __future__ import annotations

import contextlib
import io
import os
import re
import tempfile
from pathlib import Path
import unittest
from unittest import mock

from panel_scout import __version__
from panel_scout.banner import print_banner, render_banner, should_use_color
from panel_scout.cli import main as cli_main
from panel_scout.models import ScanSummary

_ANSI_RE = re.compile(r"\033\[[0-9;]*m")


class _FakeStream(io.StringIO):
    def __init__(self, *, tty: bool = True, encoding: str = "utf-8") -> None:
        super().__init__()
        self._tty = tty
        self._encoding = encoding

    def isatty(self) -> bool:
        return self._tty

    @property
    def encoding(self) -> str:
        return self._encoding


class BannerTests(unittest.TestCase):
    def test_truecolor_banner_contains_expected_ansi_and_text(self) -> None:
        rendered = render_banner(version="3.0.0", use_color=True, use_unicode=True)

        # Verify key TrueColor RGB sequences are present
        for expected_seq in (
            "\033[38;2;255;95;86m",    # #FF5F56 red dot
            "\033[38;2;255;189;46m",   # #FFBD2E yellow dot
            "\033[38;2;39;201;63m",    # #27C93F green dot
            "\033[38;2;34;211;238m",   # #22D3EE cyan
            "\033[38;2;16;185;129m",   # #10B981 emerald
            "\033[38;2;245;158;11m",   # #F59E0B gold version
            "\033[38;2;226;232;240m",  # #E2E8F0 white subtitle
            "\033[38;2;192;132;252m",  # #C084FC violet GloSecLab
            "\033[38;2;100;116;139m",  # #64748B slate separator
        ):
            self.assertIn(expected_seq, rendered)

        plain = _ANSI_RE.sub("", rendered)
        lines = plain.splitlines()
        self.assertEqual(len(lines), 4)
        self.assertIn("╭─ ● ● ● ─────╮", lines[0])
        self.assertIn("█▀█ ▄▀█ █▄ █ █▀▀ █", lines[0])
        self.assertIn("│   ( >_ )    │", lines[1])
        self.assertIn("╰─────────────╯", lines[2])
        self.assertEqual(
            lines[3],
            "                 v3.0.0  |  Smart Recon Engine  |  GloSecLab",
        )

    def test_print_banner_has_single_leading_and_trailing_blank_line(self) -> None:
        stream = _FakeStream(tty=False, encoding="utf-8")
        print_banner(version="3.0.0", stream=stream)
        raw = stream.getvalue()
        self.assertTrue(raw.startswith("\n╭─"))
        self.assertTrue(raw.endswith("GloSecLab\n\n"))
        self.assertFalse(raw.startswith("\n\n"))
        self.assertFalse(raw.endswith("\n\n\n"))

    def test_no_color_env_and_non_tty_disable_ansi(self) -> None:
        tty_stream = _FakeStream(tty=True, encoding="utf-8")
        non_tty_stream = _FakeStream(tty=False, encoding="utf-8")

        self.assertFalse(should_use_color(non_tty_stream))

        with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
            self.assertFalse(should_use_color(tty_stream))
            output = render_banner(stream=tty_stream)
            self.assertNotIn("\033[", output)

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NO_COLOR", None)
            with mock.patch(
                "panel_scout.banner.enable_windows_vt_processing", return_value=True
            ):
                self.assertTrue(should_use_color(tty_stream))

    def test_windows_vt_enable_failure_disables_ansi(self) -> None:
        stream = _FakeStream(tty=True, encoding="utf-8")
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch("panel_scout.banner.sys.platform", "win32"), mock.patch(
                "panel_scout.banner.enable_windows_vt_processing", return_value=False
            ) as enable_vt:
                self.assertFalse(should_use_color(stream))
                enable_vt.assert_called_once_with()

    def test_ascii_fallback_for_non_unicode_encoding(self) -> None:
        ascii_stream = _FakeStream(tty=False, encoding="ascii")
        rendered = render_banner(version=__version__, stream=ascii_stream)
        self.assertNotIn("\033[", rendered)
        rendered.encode("ascii")  # Must encode cleanly without UnicodeEncodeError
        self.assertIn("+- * * * -----+", rendered)
        self.assertIn("|   ( >_ )    |", rendered)
        self.assertIn("+-------------+", rendered)
        self.assertIn("PANEL SCOUT", rendered)
        self.assertIn(f"v{__version__}  |  Smart Recon Engine  |  GloSecLab", rendered)

    def test_cli_banner_and_suppression_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wl = Path(tmp) / "w.txt"
            wl.write_text("admin\n", encoding="utf-8")

            with mock.patch(
                "panel_scout.cli.ReconEngine.run",
                return_value=([], ScanSummary(target_url="https://example.com")),
            ):
                # Default CLI prints banner exactly once
                buf_default = io.StringIO()
                with contextlib.redirect_stdout(buf_default):
                    rc = cli_main(["-u", "https://example.com", "-w", str(wl)])
                self.assertEqual(rc, 0)
                self.assertEqual(buf_default.getvalue().count("Smart Recon Engine"), 1)

                # --no-banner suppresses banner but retains legal notice
                buf_nobanner = io.StringIO()
                with contextlib.redirect_stdout(buf_nobanner):
                    rc = cli_main(
                        ["-u", "https://example.com", "-w", str(wl), "--no-banner"]
                    )
                self.assertEqual(rc, 0)
                self.assertNotIn("Smart Recon Engine", buf_nobanner.getvalue())
                self.assertIn("AUTHORIZED TESTING ONLY", buf_nobanner.getvalue())

                # --quiet suppresses both banner and legal notice
                buf_quiet = io.StringIO()
                with contextlib.redirect_stdout(buf_quiet):
                    rc = cli_main(["-u", "https://example.com", "-w", str(wl), "--quiet"])
                self.assertEqual(rc, 0)
                self.assertEqual(buf_quiet.getvalue(), "")

                # --gui suppresses banner
                buf_gui = io.StringIO()
                with mock.patch("panel_scout.gui.launch_gui") as mock_gui:
                    with contextlib.redirect_stdout(buf_gui):
                        rc = cli_main(["--gui"])
                    self.assertEqual(rc, 0)
                    mock_gui.assert_called_once()
                self.assertEqual(buf_gui.getvalue(), "")

    def test_help_and_no_args_banner_behavior(self) -> None:
        # --help shows banner once before usage
        buf_help = io.StringIO()
        with contextlib.redirect_stdout(buf_help):
            with self.assertRaises(SystemExit) as ctx:
                cli_main(["--help"])
            self.assertEqual(ctx.exception.code, 0)
        help_out = buf_help.getvalue()
        self.assertEqual(help_out.count("Smart Recon Engine"), 1)
        self.assertIn("usage: panel-scout", help_out)
        self.assertLess(help_out.index("Smart Recon Engine"), help_out.index("usage: panel-scout"))

        # -h also shows banner
        buf_short_help = io.StringIO()
        with contextlib.redirect_stdout(buf_short_help):
            with self.assertRaises(SystemExit) as ctx:
                cli_main(["-h"])
            self.assertEqual(ctx.exception.code, 0)
        self.assertEqual(buf_short_help.getvalue().count("Smart Recon Engine"), 1)

        # No arguments shows banner once + help
        buf_no_args = io.StringIO()
        with contextlib.redirect_stdout(buf_no_args):
            rc = cli_main([])
        self.assertEqual(rc, 0)
        self.assertEqual(buf_no_args.getvalue().count("Smart Recon Engine"), 1)
        self.assertIn("usage: panel-scout", buf_no_args.getvalue())

        # --no-banner, -q, --gui, --version hide banner when combined with --help
        for flags in (
            ["--no-banner", "--help"],
            ["-q", "--help"],
            ["--gui", "--help"],
            ["--version"],
        ):
            buf_suppressed = io.StringIO()
            with contextlib.redirect_stdout(buf_suppressed):
                with self.assertRaises(SystemExit) as ctx:
                    cli_main(flags)
                self.assertEqual(ctx.exception.code, 0)
            self.assertNotIn("Smart Recon Engine", buf_suppressed.getvalue(), f"Failed for {flags}")


if __name__ == "__main__":
    unittest.main()
