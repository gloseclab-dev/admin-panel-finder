"""Optional lightweight tkinter GUI sharing the core ReconEngine."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from panel_scout import __version__
from panel_scout.cli import LEGAL_NOTICE, parse_headers
from panel_scout.engine import ReconEngine
from panel_scout.export import export_csv, export_json
from panel_scout.models import (
    DEFAULT_EXTENSIONS,
    DEFAULT_USER_AGENT,
    BaselineProfile,
    ProbeResult,
    ScanConfig,
    ScanSummary,
)
from panel_scout.wordlist import parse_extensions


class PanelScoutApp:
    """Tkinter desktop interface for Panel Scout."""

    def __init__(self, root: tk.Tk, initial_config: Optional[ScanConfig] = None) -> None:
        self.root = root
        self.root.title(f"Panel Scout v{__version__} — Authorized Recon")
        self.root.geometry("980x680")
        self.root.minsize(820, 560)

        cfg = initial_config or ScanConfig(target_url="")
        self._events: queue.Queue[tuple[str, object]] = queue.Queue()
        self._engine: Optional[ReconEngine] = None
        self._worker: Optional[threading.Thread] = None
        self._findings: list[ProbeResult] = []
        self._findings_by_iid: dict[str, ProbeResult] = {}
        self._summary: Optional[ScanSummary] = None
        self._sort_reverse: dict[str, bool] = {}

        self._build_ui(cfg)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._poll_events)

    def _build_ui(self, cfg: ScanConfig) -> None:
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill=tk.BOTH, expand=True)

        notice = ttk.Label(
            outer,
            text=LEGAL_NOTICE,
            foreground="#8a4b00",
            wraplength=920,
        )
        notice.pack(fill=tk.X, pady=(0, 8))

        # Configuration frame
        form = ttk.LabelFrame(outer, text="Scan Configuration", padding=8)
        form.pack(fill=tk.X, pady=(0, 8))
        form.columnconfigure(1, weight=3)
        form.columnconfigure(3, weight=1)
        form.columnconfigure(5, weight=1)

        self.var_url = tk.StringVar(value=cfg.target_url)
        self.var_wordlist = tk.StringVar(value=cfg.wordlist_path)
        self.var_threads = tk.StringVar(value=str(cfg.threads))
        self.var_timeout = tk.StringVar(value=str(cfg.timeout))
        self.var_delay = tk.StringVar(value=str(cfg.delay))
        self.var_min_conf = tk.StringVar(value=str(cfg.min_confidence))
        self.var_extensions = tk.StringVar(
            value=",".join(cfg.extensions or DEFAULT_EXTENSIONS)
        )
        self.var_user_agent = tk.StringVar(value=cfg.user_agent or DEFAULT_USER_AGENT)
        self.var_expand = tk.BooleanVar(value=cfg.expand_related)
        self.var_verify_ssl = tk.BooleanVar(value=cfg.verify_ssl)
        self.var_follow_redirects = tk.BooleanVar(value=cfg.follow_redirects)
        self.var_include_soft404 = tk.BooleanVar(value=cfg.include_soft_404)

        ttk.Label(form, text="Target URL:").grid(row=0, column=0, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_url).grid(
            row=0, column=1, columnspan=3, sticky=tk.EW, padx=4, pady=3
        )
        ttk.Label(form, text="Threads:").grid(row=0, column=4, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_threads, width=8).grid(
            row=0, column=5, sticky=tk.W, padx=4, pady=3
        )

        ttk.Label(form, text="Wordlist:").grid(row=1, column=0, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_wordlist).grid(
            row=1, column=1, columnspan=2, sticky=tk.EW, padx=4, pady=3
        )
        ttk.Button(form, text="Browse...", command=self._browse_wordlist).grid(
            row=1, column=3, sticky=tk.W, padx=4, pady=3
        )
        ttk.Label(form, text="Timeout (s):").grid(row=1, column=4, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_timeout, width=8).grid(
            row=1, column=5, sticky=tk.W, padx=4, pady=3
        )

        ttk.Label(form, text="User-Agent:").grid(row=2, column=0, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_user_agent).grid(
            row=2, column=1, columnspan=3, sticky=tk.EW, padx=4, pady=3
        )
        ttk.Label(form, text="Delay (s):").grid(row=2, column=4, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_delay, width=8).grid(
            row=2, column=5, sticky=tk.W, padx=4, pady=3
        )

        ttk.Label(form, text="Extensions:").grid(row=3, column=0, sticky=tk.W, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_extensions).grid(
            row=3, column=1, sticky=tk.EW, padx=4, pady=3
        )
        ttk.Label(form, text="Min Confidence:").grid(row=3, column=2, sticky=tk.E, padx=4, pady=3)
        ttk.Entry(form, textvariable=self.var_min_conf, width=8).grid(
            row=3, column=3, sticky=tk.W, padx=4, pady=3
        )

        options = ttk.Frame(form)
        options.grid(row=4, column=0, columnspan=6, sticky=tk.W, pady=(4, 2))
        ttk.Checkbutton(options, text="Smart path expansion", variable=self.var_expand).pack(
            side=tk.LEFT, padx=(0, 12)
        )
        ttk.Checkbutton(options, text="Verify SSL", variable=self.var_verify_ssl).pack(
            side=tk.LEFT, padx=(0, 12)
        )
        ttk.Checkbutton(
            options, text="Follow redirects", variable=self.var_follow_redirects
        ).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Checkbutton(
            options, text="Include soft-404", variable=self.var_include_soft404
        ).pack(side=tk.LEFT)

        ttk.Label(form, text="Headers (Name: Value):").grid(
            row=5, column=0, sticky=tk.NW, padx=4, pady=3
        )
        self.txt_headers = tk.Text(form, height=2, width=40)
        self.txt_headers.grid(row=5, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=3)
        if cfg.headers:
            self.txt_headers.insert(
                "1.0", "\n".join(f"{k}: {v}" for k, v in cfg.headers.items())
            )

        # Action & progress bar
        controls = ttk.Frame(outer)
        controls.pack(fill=tk.X, pady=(0, 8))

        self.btn_start = ttk.Button(controls, text="Start Scan", command=self._start_scan)
        self.btn_start.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_stop = ttk.Button(
            controls, text="Stop", command=self._stop_scan, state=tk.DISABLED
        )
        self.btn_stop.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_export_json = ttk.Button(
            controls, text="Export JSON", command=self._export_json, state=tk.DISABLED
        )
        self.btn_export_json.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_export_csv = ttk.Button(
            controls, text="Export CSV", command=self._export_csv, state=tk.DISABLED
        )
        self.btn_export_csv.pack(side=tk.LEFT, padx=(0, 12))

        self.var_progress = tk.DoubleVar(value=0.0)
        self.progress = ttk.Progressbar(
            controls, variable=self.var_progress, maximum=100.0
        )
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))

        self.var_status = tk.StringVar(value="Idle")
        ttk.Label(controls, textvariable=self.var_status).pack(side=tk.RIGHT)

        # Results table + details split
        paned = ttk.PanedWindow(outer, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True)

        table_frame = ttk.Frame(paned)
        columns = ("confidence", "status", "category", "path", "title", "final_url")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings")
        headings = {
            "confidence": ("Conf %", 65),
            "status": ("Status", 60),
            "category": ("Category", 125),
            "path": ("Path", 180),
            "title": ("Title", 220),
            "final_url": ("Final URL", 280),
        }
        for col, (label, width) in headings.items():
            self.tree.heading(col, text=label, command=lambda c=col: self._sort_column(c))
            self.tree.column(col, width=width, anchor=tk.W)

        yscroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self._on_select_row)
        paned.add(table_frame, weight=3)

        detail_frame = ttk.LabelFrame(paned, text="Finding Details", padding=6)
        self.txt_details = tk.Text(detail_frame, height=7, state=tk.DISABLED, wrap=tk.WORD)
        self.txt_details.pack(fill=tk.BOTH, expand=True)
        paned.add(detail_frame, weight=1)

    def _browse_wordlist(self) -> None:
        selected = filedialog.askopenfilename(
            title="Select Wordlist",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if selected:
            self.var_wordlist.set(selected)

    def _build_config_from_ui(self) -> ScanConfig:
        raw_headers = [
            line.strip()
            for line in self.txt_headers.get("1.0", tk.END).splitlines()
            if line.strip()
        ]
        headers = parse_headers(raw_headers)
        return ScanConfig(
            target_url=self.var_url.get().strip(),
            wordlist_path=self.var_wordlist.get().strip() or "link.txt",
            threads=max(1, int(self.var_threads.get())),
            timeout=max(0.5, float(self.var_timeout.get())),
            delay=max(0.0, float(self.var_delay.get())),
            user_agent=self.var_user_agent.get().strip() or DEFAULT_USER_AGENT,
            headers=headers,
            extensions=parse_extensions(self.var_extensions.get()),
            expand_related=self.var_expand.get(),
            verify_ssl=self.var_verify_ssl.get(),
            follow_redirects=self.var_follow_redirects.get(),
            min_confidence=max(0, min(100, int(self.var_min_conf.get()))),
            include_soft_404=self.var_include_soft404.get(),
        )

    def _start_scan(self) -> None:
        try:
            config = self._build_config_from_ui()
            if not config.target_url:
                raise ValueError("Please enter a target URL or hostname.")
        except Exception as exc:
            messagebox.showerror("Invalid Configuration", str(exc))
            return

        self._findings.clear()
        self._findings_by_iid.clear()
        self._summary = None
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self._set_details("")
        self.var_progress.set(0.0)
        self.var_status.set("Starting scan...")
        self.btn_start.configure(state=tk.DISABLED)
        self.btn_stop.configure(state=tk.NORMAL)
        self.btn_export_json.configure(state=tk.DISABLED)
        self.btn_export_csv.configure(state=tk.DISABLED)

        self._engine = ReconEngine(
            config=config,
            on_event=lambda kind, payload: self._events.put((kind, payload)),
        )

        def runner() -> None:
            assert self._engine is not None
            try:
                findings, summary = self._engine.run()
                self._events.put(("done_payload", (findings, summary)))
            except Exception as exc:
                self._events.put(("error", str(exc)))

        self._worker = threading.Thread(target=runner, daemon=True)
        self._worker.start()

    def _stop_scan(self) -> None:
        if self._engine:
            self._engine.stop()
            self.var_status.set("Stopping...")

    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self._events.get_nowait()
                self._handle_event(kind, payload)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_events)

    def _handle_event(self, kind: str, payload: object) -> None:
        if kind == "status":
            self.var_status.set(str(payload))
        elif kind == "calibration" and isinstance(payload, BaselineProfile):
            note = payload.notes[0] if payload.notes else "Baseline calibrated."
            self.var_status.set(note)
        elif kind == "finding" and isinstance(payload, ProbeResult):
            self._findings.append(payload)
            iid = self.tree.insert(
                "",
                tk.END,
                values=(
                    payload.confidence,
                    payload.status_code if payload.status_code is not None else "ERR",
                    payload.category.value,
                    payload.path,
                    payload.title,
                    payload.final_url,
                ),
            )
            self._findings_by_iid[iid] = payload
        elif kind == "progress" and isinstance(payload, dict):
            total = max(1, int(payload.get("total", 1)))
            completed = int(payload.get("completed", 0))
            self.var_progress.set((completed / total) * 100.0)
            self.var_status.set(
                f"{completed}/{total} | Hits: {payload.get('findings', 0)} | "
                f"Soft-404 filtered: {payload.get('soft_404_suppressed', 0)}"
            )
        elif kind == "rate_limit" and isinstance(payload, dict):
            self.var_status.set(
                f"Throttled ({payload.get('reason')}), pausing {payload.get('pause_seconds')}s"
            )
        elif kind == "done_payload" and isinstance(payload, tuple):
            findings, summary = payload
            self._findings = findings
            self._summary = summary
            self.var_progress.set(100.0 if not summary.aborted else self.var_progress.get())
            state = "Stopped" if summary.aborted else "Done"
            self.var_status.set(
                f"{state}: {summary.findings_count} findings in {summary.elapsed_seconds:.1f}s "
                f"(soft-404 filtered: {summary.soft_404_suppressed})"
            )
            self._reset_buttons()
        elif kind == "error":
            messagebox.showerror("Scan Error", str(payload))
            self.var_status.set("Error")
            self._reset_buttons()

    def _reset_buttons(self) -> None:
        self.btn_start.configure(state=tk.NORMAL)
        self.btn_stop.configure(state=tk.DISABLED)
        export_state = tk.NORMAL if self._findings else tk.DISABLED
        self.btn_export_json.configure(state=export_state)
        self.btn_export_csv.configure(state=export_state)

    def _on_select_row(self, _event: object) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        finding = self._findings_by_iid.get(selection[0])
        if not finding:
            return
        hops = " -> ".join(f"{h.status_code}:{h.url}" for h in finding.redirect_chain)
        lines = [
            f"URL: {finding.url}",
            f"Final URL: {finding.final_url}",
            f"Status: {finding.status_code} | Category: {finding.category.value} | Confidence: {finding.confidence}%",
            f"Title: {finding.title or '(none)'} | Length: {finding.content_length} bytes | Time: {finding.response_time_ms:.1f} ms",
            f"Reasons: {', '.join(finding.reasons)}",
        ]
        if hops:
            lines.append(f"Redirects: {hops}")
        if finding.expanded_from:
            lines.append(f"Expanded From: {finding.expanded_from}")
        self._set_details("\n".join(lines))

    def _set_details(self, text: str) -> None:
        self.txt_details.configure(state=tk.NORMAL)
        self.txt_details.delete("1.0", tk.END)
        self.txt_details.insert("1.0", text)
        self.txt_details.configure(state=tk.DISABLED)

    def _sort_column(self, col: str) -> None:
        reverse = not self._sort_reverse.get(col, False)
        self._sort_reverse[col] = reverse
        rows = [(self.tree.set(iid, col), iid) for iid in self.tree.get_children("")]
        if col in ("confidence", "status"):
            rows.sort(
                key=lambda item: int(item[0]) if str(item[0]).isdigit() else -1,
                reverse=reverse,
            )
        else:
            rows.sort(key=lambda item: str(item[0]).lower(), reverse=reverse)
        for index, (_, iid) in enumerate(rows):
            self.tree.move(iid, "", index)

    def _export_json(self) -> None:
        if not self._summary:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
        )
        if path:
            export_json(path, self._findings, self._summary)
            messagebox.showinfo("Export Complete", f"Saved JSON report to {path}")

    def _export_csv(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if path:
            export_csv(path, self._findings)
            messagebox.showinfo("Export Complete", f"Saved CSV report to {path}")

    def _on_close(self) -> None:
        if self._engine:
            self._engine.stop()
        self.root.destroy()


def launch_gui(initial_config: Optional[ScanConfig] = None) -> None:
    """Create and run the Panel Scout desktop GUI."""
    root = tk.Tk()
    PanelScoutApp(root, initial_config=initial_config)
    root.mainloop()
