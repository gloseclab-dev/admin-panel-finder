"""Tests for custom GUI icon assets and dark-mode PanelScoutApp behavior."""

from __future__ import annotations

from pathlib import Path
import tkinter as tk
import unittest

from PIL import Image

from panel_scout.gui import ICON_ICO_PATH, ICON_PNG_PATH, PanelScoutApp
from panel_scout.models import BaselineProfile, Category, ProbeResult, ScanConfig, ScanSummary


class GuiAndAssetsTests(unittest.TestCase):
    def test_icon_assets_exist_with_transparency_and_multires_ico(self) -> None:
        self.assertTrue(ICON_PNG_PATH.is_file(), f"Missing {ICON_PNG_PATH}")
        self.assertTrue(ICON_ICO_PATH.is_file(), f"Missing {ICON_ICO_PATH}")

        with Image.open(ICON_PNG_PATH) as png:
            self.assertEqual(png.size, (256, 256))
            self.assertEqual(png.mode, "RGBA")
            self.assertEqual(png.getpixel((0, 0))[3], 0)

        with Image.open(ICON_ICO_PATH) as ico:
            sizes = set(ico.info.get("sizes", ()))
            self.assertTrue(
                {(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)}.issubset(
                    sizes
                )
            )

    def test_gui_events_filtering_kpi_and_inspector(self) -> None:
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
            return

        root.withdraw()
        app = PanelScoutApp(root, initial_config=ScanConfig(target_url="https://example.com"))
        try:
            baseline = BaselineProfile(
                soft_404_detected=True,
                notes=["Catch-all detected"],
            )
            app._handle_event("calibration", baseline)
            self.assertEqual(app.lbl_state_badge.cget("text"), "SCANNING")

            hit_login = ProbeResult(
                path="admin/login.php",
                url="https://example.com/admin/login.php",
                final_url="https://example.com/admin/login.php",
                status_code=200,
                content_length=1024,
                response_time_ms=22.5,
                title="Admin Login",
                category=Category.LOGIN_PANEL,
                confidence=90,
                reasons=["HTTP 200 OK", "Password input field detected"],
            )
            hit_auth = ProbeResult(
                path="cpanel",
                url="https://example.com/cpanel",
                final_url="https://example.com/cpanel",
                status_code=401,
                content_length=256,
                response_time_ms=15.0,
                title="Unauthorized",
                category=Category.AUTH_WALL,
                confidence=75,
                reasons=["HTTP 401 Unauthorized"],
            )

            app._handle_event("finding", hit_login)
            app._handle_event("finding", hit_auth)
            app._handle_event(
                "progress",
                {"completed": 2, "total": 4, "findings": 2, "soft_404_suppressed": 1},
            )
            app._handle_event(
                "rate_limit",
                {"path": "cpanel", "reason": "HTTP 429", "pause_seconds": 0.5, "current_delay": 0.5},
            )
            summary = ScanSummary(
                target_url="https://example.com",
                total_candidates=4,
                completed=4,
                findings_count=2,
                soft_404_suppressed=1,
                rate_limit_events=1,
                elapsed_seconds=1.2,
                baseline=baseline,
            )
            app._handle_event("done_payload", ([hit_login, hit_auth], summary))

            self.assertEqual(app.lbl_state_badge.cget("text"), "COMPLETED")
            self.assertEqual(app.var_kpi_hits.get(), "2")
            self.assertEqual(app.var_kpi_auth.get(), "1")
            self.assertEqual(len(app.tree.get_children()), 2)

            # Filter by category
            app.var_filter_cat.set("auth_wall")
            root.update_idletasks()
            self.assertEqual(len(app.tree.get_children()), 1)

            # Filter by search text
            app.var_filter_cat.set("All")
            app.var_search.set("admin")
            root.update_idletasks()
            children = app.tree.get_children()
            self.assertEqual(len(children), 1)

            # Select row and verify Finding Inspector populates
            app.tree.selection_set(children[0])
            app._on_select_row(None)
            details = app.txt_details.get("1.0", tk.END)
            self.assertIn("Admin Login", details)
            self.assertIn("Password input field detected", details)

            # Verify Live Terminal captured baseline + hit + summary
            term_text = app.txt_terminal.get("1.0", tk.END)
            self.assertIn("[baseline] Catch-all detected", term_text)
            self.assertIn("[HIT 90%]", term_text)

            # Clear resets table and KPIs
            app._clear_results()
            self.assertEqual(len(app.tree.get_children()), 0)
            self.assertEqual(app.var_kpi_hits.get(), "0")
        finally:
            app._on_close()


if __name__ == "__main__":
    unittest.main()
