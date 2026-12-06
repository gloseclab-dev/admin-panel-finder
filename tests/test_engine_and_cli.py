"""End-to-end tests for calibration, classification, engine, CLI, exports, and GUI."""

from __future__ import annotations

import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from panel_scout.cli import main as cli_main
from panel_scout.engine import ReconEngine
from panel_scout.models import Category, ScanConfig
from panel_scout.utils import build_candidate_url, read_response_body


class _StubReconHandler(BaseHTTPRequestHandler):
    throttle_counter = 0
    lock = threading.Lock()

    def log_message(self, format: str, *args: object) -> None:
        return

    def _send(
        self,
        status: int,
        body: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        payload = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        if headers:
            for k, v in headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]

        if path == "/admin/login.php":
            self._send(
                200,
                """
                <html><head><title>Admin Panel Login</title></head>
                <body>
                  <h1>Control Panel</h1>
                  <form method="post" action="/admin/login.php">
                    <input type="hidden" name="csrf_token" value="abc123">
                    <input type="text" name="username">
                    <input type="password" name="password">
                  </form>
                </body></html>
                """,
            )
            return

        if path == "/cpanel":
            self._send(
                401,
                "<html><head><title>401 Authorization Required</title></head><body>Auth required</body></html>",
                headers={"WWW-Authenticate": 'Basic realm="cPanel"'},
            )
            return

        if path == "/adm":
            self._send(302, "", headers={"Location": "/admin/login.php"})
            return

        if path == "/portal":
            self._send(
                200,
                "<html><head><title>Management Dashboard</title></head><body>Welcome to Portal</body></html>",
            )
            return

        if path == "/portal/login.php":
            self._send(
                200,
                """
                <html><head><title>Portal Sign In</title></head>
                <body><form><input name="email"><input type="password" name="pw"></form></body></html>
                """,
            )
            return

        if path == "/throttled":
            with self.lock:
                _StubReconHandler.throttle_counter += 1
                count = _StubReconHandler.throttle_counter
            if count == 1:
                self._send(429, "Rate limit exceeded", headers={"Retry-After": "0.05"})
            else:
                self._send(
                    200,
                    "<html><head><title>Admin Console</title></head><body><form><input type='password'></form></body></html>",
                )
            return

        if path == "/legacy-404":
            self._send(404, "Not found")
            return

        # Soft-404 catch-all for everything else (reflecting path + timestamp)
        self._send(
            200,
            f"""
            <html><head><title>Welcome</title></head>
            <body>
              <div class="notice">Requested path {path} could not be rendered at {int(time.time() * 1000)}.</div>
              <p>Standard fallback marketing page content.</p>
            </body></html>
            """,
        )


class EngineAndCliTests(unittest.TestCase):
    server: ThreadingHTTPServer
    base_url: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _StubReconHandler)
        port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{port}"
        cls._thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        with _StubReconHandler.lock:
            _StubReconHandler.throttle_counter = 0

    def test_engine_calibration_classification_expansion_and_backoff(self) -> None:
        config = ScanConfig(
            target_url=self.base_url,
            threads=3,
            delay=0.0,
            timeout=3.0,
            expand_related=True,
            extensions=("php",),
            min_confidence=40,
        )
        candidates = [
            "admin/login.php",
            "cpanel",
            "adm",
            "portal",
            "throttled",
            "random-missing-page",
            "legacy-404",
        ]
        engine = ReconEngine(config=config)
        findings, summary = engine.run(candidates_override=candidates)

        self.assertIsNotNone(summary.baseline)
        assert summary.baseline is not None
        self.assertTrue(summary.baseline.soft_404_detected)
        self.assertGreaterEqual(summary.soft_404_suppressed, 1)
        self.assertGreaterEqual(summary.rate_limit_events, 1)
        self.assertGreater(summary.expanded_added, 0)

        by_path = {item.path: item for item in findings}
        self.assertNotIn("random-missing-page", by_path)
        self.assertNotIn("legacy-404", by_path)

        self.assertEqual(by_path["admin/login.php"].category, Category.LOGIN_PANEL)
        self.assertGreaterEqual(by_path["admin/login.php"].confidence, 70)

        self.assertEqual(by_path["cpanel"].category, Category.AUTH_WALL)
        self.assertEqual(by_path["cpanel"].status_code, 401)

        self.assertIn("adm", by_path)
        self.assertTrue(by_path["adm"].final_url.endswith("/admin/login.php"))

        self.assertIn("portal/login.php", by_path)
        self.assertEqual(by_path["portal/login.php"].expanded_from, "portal")
        self.assertEqual(by_path["portal/login.php"].category, Category.LOGIN_PANEL)

        self.assertIn("throttled", by_path)
        self.assertEqual(by_path["throttled"].status_code, 200)

    def test_out_of_scope_wordlist_candidates_are_rejected_and_not_scanned(self) -> None:
        for candidate in (
            "https://other.example/admin",
            "//other.example/admin",
        ):
            with self.assertRaises(ValueError):
                build_candidate_url(self.base_url, candidate)

        engine = ReconEngine(
            ScanConfig(target_url=self.base_url, threads=1, delay=0.0)
        )
        findings, summary = engine.run(
            candidates_override=[
                "https://other.example/admin",
                "//other.example/admin",
            ]
        )
        self.assertEqual(findings, [])
        self.assertEqual(summary.total_candidates, 0)
        self.assertEqual(summary.completed, 0)

    def test_streamed_response_body_is_capped_while_reading(self) -> None:
        class ChunkedResponse:
            def __init__(self, body: bytes) -> None:
                self.body = body
                self.bytes_yielded = 0
                self._content = False
                self._content_consumed = False

            def iter_content(self, chunk_size: int):
                for offset in range(0, len(self.body), chunk_size):
                    chunk = self.body[offset : offset + chunk_size]
                    self.bytes_yielded += len(chunk)
                    yield chunk

        response = ChunkedResponse(b"x" * 100_000)
        content = read_response_body(response, 1024)  # type: ignore[arg-type]
        self.assertEqual(len(content), 1024)
        self.assertEqual(response.bytes_yielded, 1024)
        self.assertTrue(response._content_consumed)

    def test_cli_filters_and_exports_json_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            wordlist = tmp_dir / "words.txt"
            wordlist.write_text(
                "admin/login.php\ncpanel\nrandom-missing-page\n", encoding="utf-8"
            )
            json_out = tmp_dir / "out.json"
            csv_out = tmp_dir / "out.csv"

            exit_code = cli_main(
                [
                    "-u",
                    self.base_url,
                    "-w",
                    str(wordlist),
                    "-t",
                    "2",
                    "--delay",
                    "0",
                    "-H",
                    "X-Test-Header: authorized",
                    "--category",
                    "login_panel,auth_wall",
                    "--json",
                    str(json_out),
                    "--csv",
                    str(csv_out),
                    "--quiet",
                ]
            )
            self.assertEqual(exit_code, 0)

            data = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(data["target_url"], self.base_url)
            self.assertTrue(data["summary"]["soft_404_baseline_detected"])
            exported_paths = {f["path"] for f in data["findings"]}
            self.assertEqual(exported_paths, {"admin/login.php", "cpanel"})

            with csv_out.open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual({row["path"] for row in rows}, {"admin/login.php", "cpanel"})

    def test_gui_smoke_initialization(self) -> None:
        import tkinter as tk
        from panel_scout.gui import PanelScoutApp

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
            return
        try:
            root.withdraw()
            app = PanelScoutApp(root, initial_config=ScanConfig(target_url=self.base_url))
            root.update_idletasks()
            self.assertEqual(app.var_url.get(), self.base_url)
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
