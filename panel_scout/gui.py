"""Optional modern dark-mode SOC/Recon desktop GUI sharing ReconEngine."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Optional
import webbrowser

try:
    from PIL import Image, ImageTk
except ImportError:  # pragma: no cover - optional runtime fallback
    Image = None  # type: ignore[assignment]
    ImageTk = None  # type: ignore[assignment]

from panel_scout import __version__
from panel_scout.cli import LEGAL_NOTICE, parse_headers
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

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
ICON_ICO_PATH = ASSETS_DIR / "panel_scout.ico"
ICON_PNG_PATH = ASSETS_DIR / "panel_scout.png"
APP_USER_MODEL_ID = "gloseclab.panelscout.gui.3"

# Dark Cybersecurity SOC Color Palette
BG_ROOT = "#080C14"
BG_SURFACE = "#0F172A"
BG_ELEVATED = "#0B1120"
BG_ROW_ALT = "#0E1629"
BG_SELECT = "#164E63"
BORDER = "#1E293B"
FG_PRIMARY = "#F1F5F9"
FG_MUTED = "#94A3B8"
FG_DIM = "#64748B"

ACCENT_CYAN = "#22D3EE"
ACCENT_EMERALD = "#10B981"
ACCENT_AMBER = "#F59E0B"
ACCENT_ROSE = "#F43F5E"
ACCENT_SKY = "#38BDF8"

FONT_UI = ("Segoe UI", 9) if sys.platform == "win32" else ("TkDefaultFont", 9)
FONT_UI_BOLD = ("Segoe UI", 9, "bold") if sys.platform == "win32" else ("TkDefaultFont", 9, "bold")
FONT_TITLE = ("Segoe UI", 14, "bold") if sys.platform == "win32" else ("TkDefaultFont", 14, "bold")
FONT_KPI = ("Segoe UI", 14, "bold") if sys.platform == "win32" else ("TkDefaultFont", 14, "bold")
FONT_MONO = ("Consolas", 9) if sys.platform == "win32" else ("TkFixedFont", 9)


def _set_windows_app_id() -> None:
    """Ensure Windows groups the window under Panel Scout's own taskbar identity."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def _apply_windows_dark_titlebar(root: tk.Tk) -> None:
    """Enable native Windows 10/11 immersive dark title bar when supported."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
        value = ctypes.c_int(1)
        for attr in (20, 19):
            res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
            )
            if res == 0:
                break
    except Exception:
        pass


class PanelScoutApp:
    """Modern dark-mode tkinter desktop interface for Panel Scout."""

    def __init__(self, root: tk.Tk, initial_config: Optional[ScanConfig] = None) -> None:
        self.root = root
        self.root.title(f"Panel Scout v{__version__} — Authorized Recon")
        self.root.geometry("1220x780")
        self.root.minsize(960, 640)
        self.root.configure(bg=BG_ROOT)

        cfg = initial_config or ScanConfig(target_url="")
        self._events: queue.Queue[tuple[str, object]] = queue.Queue()
        self._engine: Optional[ReconEngine] = None
        self._worker: Optional[threading.Thread] = None
        self._findings: list[ProbeResult] = []
        self._findings_by_iid: dict[str, ProbeResult] = {}
        self._summary: Optional[ScanSummary] = None
        self._sort_reverse: dict[str, bool] = {}
        self._poll_job: Optional[str] = None

        self._app_icon_photo: Optional[object] = None
        self._header_icon_photo: Optional[object] = None

        # Live KPI counters
        self._kpi_high_conf = 0
        self._kpi_auth_redir = 0
        self._kpi_throttles = 0
        self._kpi_soft404 = 0
        self._kpi_delay = cfg.delay

        self._apply_window_branding()
        self._configure_styles()
        self._build_ui(cfg)
        _apply_windows_dark_titlebar(self.root)

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._log_terminal(
            f"Panel Scout v{__version__} initialized. {LEGAL_NOTICE}",
            tag="info",
        )
        self._poll_job = self.root.after(100, self._poll_events)

    def _apply_window_branding(self) -> None:
        """Apply custom .ico and .png window/taskbar icons with safe fallbacks."""
        if ICON_ICO_PATH.is_file():
            try:
                self.root.iconbitmap(default=str(ICON_ICO_PATH))
            except Exception:
                pass

        if ICON_PNG_PATH.is_file():
            try:
                if Image is not None and ImageTk is not None:
                    img = Image.open(ICON_PNG_PATH).convert("RGBA")
                    self._app_icon_photo = ImageTk.PhotoImage(img)
                    header_img = img.resize((32, 32), Image.Resampling.LANCZOS)
                    self._header_icon_photo = ImageTk.PhotoImage(header_img)
                else:
                    raw_photo = tk.PhotoImage(file=str(ICON_PNG_PATH))
                    self._app_icon_photo = raw_photo
                    self._header_icon_photo = raw_photo.subsample(8, 8)
                self.root.iconphoto(True, self._app_icon_photo)  # type: ignore[arg-type]
            except Exception:
                pass

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", background=BG_ROOT, foreground=FG_PRIMARY, font=FONT_UI)
        style.configure("Root.TFrame", background=BG_ROOT)
        style.configure("Surface.TFrame", background=BG_SURFACE)
        style.configure("Elevated.TFrame", background=BG_ELEVATED)

        style.configure(
            "Card.TFrame",
            background=BG_SURFACE,
            borderwidth=1,
            relief="solid",
        )

        style.configure("Header.TLabel", background=BG_SURFACE, foreground=FG_PRIMARY, font=FONT_TITLE)
        style.configure("Surface.TLabel", background=BG_SURFACE, foreground=FG_PRIMARY, font=FONT_UI)
        style.configure("Muted.TLabel", background=BG_SURFACE, foreground=FG_MUTED, font=FONT_UI)
        style.configure("Section.TLabel", background=BG_SURFACE, foreground=ACCENT_CYAN, font=FONT_UI_BOLD)
        style.configure("KpiLabel.TLabel", background=BG_SURFACE, foreground=FG_MUTED, font=("Segoe UI", 8, "bold") if sys.platform == "win32" else FONT_UI_BOLD)
        style.configure("KpiSub.TLabel", background=BG_SURFACE, foreground=FG_DIM, font=("Segoe UI", 8) if sys.platform == "win32" else FONT_UI)

        style.configure(
            "Dark.TEntry",
            fieldbackground=BG_ELEVATED,
            foreground=FG_PRIMARY,
            insertcolor=ACCENT_CYAN,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=5,
        )
        style.map(
            "Dark.TEntry",
            bordercolor=[("focus", ACCENT_CYAN)],
            lightcolor=[("focus", ACCENT_CYAN)],
        )

        style.configure(
            "Dark.TCombobox",
            fieldbackground=BG_ELEVATED,
            background=BG_SURFACE,
            foreground=FG_PRIMARY,
            arrowcolor=ACCENT_CYAN,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=4,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", BG_ELEVATED)],
            foreground=[("readonly", FG_PRIMARY)],
            bordercolor=[("focus", ACCENT_CYAN)],
        )
        # Style the dropdown listbox of Comboboxes globally
        self.root.option_add("*TCombobox*Listbox.background", BG_ELEVATED)
        self.root.option_add("*TCombobox*Listbox.foreground", FG_PRIMARY)
        self.root.option_add("*TCombobox*Listbox.selectBackground", BG_SELECT)
        self.root.option_add("*TCombobox*Listbox.selectForeground", FG_PRIMARY)

        style.configure(
            "Dark.TCheckbutton",
            background=BG_SURFACE,
            foreground=FG_PRIMARY,
            indicatorbackground=BG_ELEVATED,
            indicatorforeground=ACCENT_CYAN,
            focuscolor=BG_SURFACE,
        )
        style.map(
            "Dark.TCheckbutton",
            background=[("active", BG_SURFACE)],
            foreground=[("active", ACCENT_CYAN)],
            indicatorbackground=[("selected", BG_ELEVATED), ("active", BORDER)],
        )

        style.configure(
            "Secondary.TButton",
            background="#1E293B",
            foreground=FG_PRIMARY,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=(10, 5),
            font=FONT_UI_BOLD,
        )
        style.map(
            "Secondary.TButton",
            background=[("active", "#334155"), ("disabled", "#0F172A")],
            foreground=[("disabled", FG_DIM)],
        )

        style.configure(
            "Accent.Horizontal.TProgressbar",
            troughcolor=BG_ELEVATED,
            background=ACCENT_CYAN,
            bordercolor=BORDER,
            lightcolor=ACCENT_CYAN,
            darkcolor=ACCENT_CYAN,
            thickness=6,
        )

        style.configure(
            "Dark.Treeview",
            background=BG_ELEVATED,
            fieldbackground=BG_ELEVATED,
            foreground=FG_PRIMARY,
            bordercolor=BORDER,
            rowheight=26,
            font=FONT_UI,
        )
        style.map(
            "Dark.Treeview",
            background=[("selected", BG_SELECT)],
            foreground=[("selected", "#FFFFFF")],
        )
        style.configure(
            "Dark.Treeview.Heading",
            background=BG_SURFACE,
            foreground=FG_MUTED,
            bordercolor=BORDER,
            relief="flat",
            font=FONT_UI_BOLD,
            padding=(6, 6),
        )
        style.map(
            "Dark.Treeview.Heading",
            background=[("active", "#1E293B")],
            foreground=[("active", ACCENT_CYAN)],
        )

        style.configure("Dark.TNotebook", background=BG_SURFACE, bordercolor=BORDER, tabmargins=(0, 0, 0, 0))
        style.configure(
            "Dark.TNotebook.Tab",
            background=BG_ELEVATED,
            foreground=FG_MUTED,
            bordercolor=BORDER,
            padding=(12, 6),
            font=FONT_UI_BOLD,
        )
        style.map(
            "Dark.TNotebook.Tab",
            background=[("selected", BG_SURFACE), ("active", "#1E293B")],
            foreground=[("selected", ACCENT_CYAN), ("active", FG_PRIMARY)],
        )

        style.configure(
            "Dark.Vertical.TScrollbar",
            background="#1E293B",
            troughcolor=BG_ELEVATED,
            bordercolor=BG_ELEVATED,
            arrowcolor=FG_MUTED,
        )

    def _make_card(self, parent: tk.Widget, **pack_or_grid: object) -> tk.Frame:
        return tk.Frame(
            parent,
            bg=BG_SURFACE,
            highlightbackground=BORDER,
            highlightthickness=1,
            bd=0,
        )

    def _build_ui(self, cfg: ScanConfig) -> None:
        root_wrap = tk.Frame(self.root, bg=BG_ROOT, padx=12, pady=10)
        root_wrap.pack(fill=tk.BOTH, expand=True)

        # 1. Top Header Bar
        header = self._make_card(root_wrap)
        header.pack(fill=tk.X, pady=(0, 10))
        header_inner = tk.Frame(header, bg=BG_SURFACE, padx=14, pady=10)
        header_inner.pack(fill=tk.X)

        left_hdr = tk.Frame(header_inner, bg=BG_SURFACE)
        left_hdr.pack(side=tk.LEFT)

        if self._header_icon_photo is not None:
            icon_lbl = tk.Label(
                left_hdr,
                image=self._header_icon_photo,  # type: ignore[arg-type]
                bg=BG_SURFACE,
                bd=0,
            )
            icon_lbl.pack(side=tk.LEFT, padx=(0, 10))

        title_block = tk.Frame(left_hdr, bg=BG_SURFACE)
        title_block.pack(side=tk.LEFT)

        title_row = tk.Frame(title_block, bg=BG_SURFACE)
        title_row.pack(anchor=tk.W)
        tk.Label(
            title_row,
            text="PANEL SCOUT",
            bg=BG_SURFACE,
            fg=FG_PRIMARY,
            font=FONT_TITLE,
        ).pack(side=tk.LEFT)
        tk.Label(
            title_row,
            text=f"v{__version__}",
            bg="#083344",
            fg=ACCENT_CYAN,
            font=("Segoe UI", 8, "bold") if sys.platform == "win32" else FONT_UI_BOLD,
            padx=7,
            pady=2,
        ).pack(side=tk.LEFT, padx=(8, 0))
        tk.Label(
            title_block,
            text="Smart Admin & Auth Panel Reconnaissance Console",
            bg=BG_SURFACE,
            fg=FG_MUTED,
            font=("Segoe UI", 8) if sys.platform == "win32" else FONT_UI,
        ).pack(anchor=tk.W)

        right_hdr = tk.Frame(header_inner, bg=BG_SURFACE)
        right_hdr.pack(side=tk.RIGHT)

        self.lbl_state_badge = tk.Label(
            right_hdr,
            text="IDLE",
            bg="#1E293B",
            fg=FG_MUTED,
            font=("Segoe UI", 8, "bold") if sys.platform == "win32" else FONT_UI_BOLD,
            padx=10,
            pady=4,
        )
        self.lbl_state_badge.pack(side=tk.RIGHT)

        tk.Label(
            right_hdr,
            text="AUTHORIZED TESTING ONLY",
            bg="#1F1709",
            fg=ACCENT_AMBER,
            highlightbackground="#78350F",
            highlightthickness=1,
            font=("Segoe UI", 8, "bold") if sys.platform == "win32" else FONT_UI_BOLD,
            padx=9,
            pady=3,
        ).pack(side=tk.RIGHT, padx=(0, 10))

        # 2. Live KPI Metrics Strip (4 dark stat cards)
        kpi_row = tk.Frame(root_wrap, bg=BG_ROOT)
        kpi_row.pack(fill=tk.X, pady=(0, 10))
        for col in range(4):
            kpi_row.columnconfigure(col, weight=1, uniform="kpi")

        self.var_kpi_progress = tk.StringVar(value="0 / 0 (0%)")
        self.var_kpi_progress_sub = tk.StringVar(value="Awaiting target")
        self.var_kpi_hits = tk.StringVar(value="0")
        self.var_kpi_hits_sub = tk.StringVar(value="Login & admin >=70%")
        self.var_kpi_auth = tk.StringVar(value="0")
        self.var_kpi_auth_sub = tk.StringVar(value="401/403 walls & redirects")
        self.var_kpi_rate = tk.StringVar(value=f"{cfg.delay:.2f}s delay")
        self.var_kpi_rate_sub = tk.StringVar(value="0 throttles | 0 soft-404")

        self._create_kpi_card(
            kpi_row, 0, "SCANNED / PROGRESS", self.var_kpi_progress, self.var_kpi_progress_sub, ACCENT_CYAN
        )
        self._create_kpi_card(
            kpi_row, 1, "HIGH-CONFIDENCE HITS", self.var_kpi_hits, self.var_kpi_hits_sub, ACCENT_EMERALD
        )
        self._create_kpi_card(
            kpi_row, 2, "AUTH WALLS & REDIRECTS", self.var_kpi_auth, self.var_kpi_auth_sub, ACCENT_AMBER
        )
        self._create_kpi_card(
            kpi_row, 3, "ACTIVE RATE & FILTER", self.var_kpi_rate, self.var_kpi_rate_sub, ACCENT_ROSE, is_last=True
        )

        # 3. Two-Column Split Workspace
        workspace = tk.Frame(root_wrap, bg=BG_ROOT)
        workspace.pack(fill=tk.BOTH, expand=True)

        # Left Sidebar (~330px)
        sidebar = self._make_card(workspace)
        sidebar.configure(width=336)
        sidebar.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        sidebar.pack_propagate(False)

        self._build_sidebar(sidebar, cfg)

        # Right Main Panel
        main_col = tk.Frame(workspace, bg=BG_ROOT)
        main_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self._build_main_panel(main_col)

    def _create_kpi_card(
        self,
        parent: tk.Frame,
        col: int,
        title: str,
        value_var: tk.StringVar,
        sub_var: tk.StringVar,
        accent: str,
        is_last: bool = False,
    ) -> None:
        card = self._make_card(parent)
        card.grid(row=0, column=col, sticky=tk.EW, padx=(0, 0 if is_last else 8))
        strip = tk.Frame(card, bg=accent, height=2)
        strip.pack(fill=tk.X)
        inner = tk.Frame(card, bg=BG_SURFACE, padx=12, pady=8)
        inner.pack(fill=tk.X)
        tk.Label(
            inner,
            text=title,
            bg=BG_SURFACE,
            fg=FG_MUTED,
            font=("Segoe UI", 8, "bold") if sys.platform == "win32" else FONT_UI_BOLD,
        ).pack(anchor=tk.W)
        tk.Label(
            inner,
            textvariable=value_var,
            bg=BG_SURFACE,
            fg=FG_PRIMARY,
            font=FONT_KPI,
        ).pack(anchor=tk.W, pady=(2, 0))
        tk.Label(
            inner,
            textvariable=sub_var,
            bg=BG_SURFACE,
            fg=FG_DIM,
            font=("Segoe UI", 8) if sys.platform == "win32" else FONT_UI,
        ).pack(anchor=tk.W)

    def _build_sidebar(self, sidebar: tk.Frame, cfg: ScanConfig) -> None:
        # Pinned action footer at bottom of sidebar
        footer = tk.Frame(sidebar, bg=BG_SURFACE, padx=12, pady=10)
        footer.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Frame(sidebar, bg=BORDER, height=1).pack(side=tk.BOTTOM, fill=tk.X)

        btn_row = tk.Frame(footer, bg=BG_SURFACE)
        btn_row.pack(fill=tk.X, pady=(0, 8))
        btn_row.columnconfigure(0, weight=3)
        btn_row.columnconfigure(1, weight=2)

        self.btn_start = tk.Button(
            btn_row,
            text="Start Scan",
            command=self._start_scan,
            bg=ACCENT_EMERALD,
            fg="#041E17",
            activebackground="#34D399",
            activeforeground="#041E17",
            disabledforeground="#064E3B",
            relief="flat",
            bd=0,
            pady=7,
            cursor="hand2",
            font=FONT_UI_BOLD,
        )
        self.btn_start.grid(row=0, column=0, sticky=tk.EW, padx=(0, 6))

        self.btn_stop = tk.Button(
            btn_row,
            text="Stop",
            command=self._stop_scan,
            bg="#3B121D",
            fg=ACCENT_ROSE,
            activebackground=ACCENT_ROSE,
            activeforeground="#FFFFFF",
            disabledforeground="#64748B",
            relief="flat",
            bd=0,
            pady=7,
            state=tk.DISABLED,
            font=FONT_UI_BOLD,
        )
        self.btn_stop.grid(row=0, column=1, sticky=tk.EW)

        self.var_progress = tk.DoubleVar(value=0.0)
        self.progress = ttk.Progressbar(
            footer,
            variable=self.var_progress,
            maximum=100.0,
            style="Accent.Horizontal.TProgressbar",
        )
        self.progress.pack(fill=tk.X, pady=(0, 5))

        self.var_status = tk.StringVar(value="Idle")
        tk.Label(
            footer,
            textvariable=self.var_status,
            bg=BG_SURFACE,
            fg=FG_MUTED,
            anchor=tk.W,
            wraplength=308,
            font=("Segoe UI", 8) if sys.platform == "win32" else FONT_UI,
        ).pack(fill=tk.X)

        # Scrollable configuration fields area
        canvas = tk.Canvas(sidebar, bg=BG_SURFACE, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(
            sidebar, orient=tk.VERTICAL, command=canvas.yview, style="Dark.Vertical.TScrollbar"
        )
        form = tk.Frame(canvas, bg=BG_SURFACE, padx=12, pady=10)
        form.bind(
            "<Configure>",
            lambda _e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        win_id = canvas.create_window((0, 0), window=form, anchor=tk.NW)
        canvas.bind(
            "<Configure>",
            lambda e: canvas.itemconfigure(win_id, width=e.width),
        )
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        # Keep existing public StringVar/BooleanVar attribute names intact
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

        # Section 1: Target & Wordlist
        ttk.Label(form, text="TARGET & WORDLIST", style="Section.TLabel").pack(anchor=tk.W, pady=(0, 6))
        ttk.Label(form, text="Target URL / Host", style="Muted.TLabel").pack(anchor=tk.W)
        ttk.Entry(form, textvariable=self.var_url, style="Dark.TEntry").pack(
            fill=tk.X, pady=(2, 8)
        )

        ttk.Label(form, text="Wordlist Path", style="Muted.TLabel").pack(anchor=tk.W)
        wl_row = tk.Frame(form, bg=BG_SURFACE)
        wl_row.pack(fill=tk.X, pady=(2, 10))
        ttk.Entry(wl_row, textvariable=self.var_wordlist, style="Dark.TEntry").pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6)
        )
        ttk.Button(
            wl_row, text="Browse", command=self._browse_wordlist, style="Secondary.TButton"
        ).pack(side=tk.RIGHT)

        tk.Frame(form, bg=BORDER, height=1).pack(fill=tk.X, pady=(2, 10))

        # Section 2: Engine Tuning
        ttk.Label(form, text="ENGINE TUNING", style="Section.TLabel").pack(anchor=tk.W, pady=(0, 6))
        grid = tk.Frame(form, bg=BG_SURFACE)
        grid.pack(fill=tk.X, pady=(0, 6))
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        ttk.Label(grid, text="Threads", style="Muted.TLabel").grid(row=0, column=0, sticky=tk.W, padx=(0, 6))
        ttk.Label(grid, text="Timeout (s)", style="Muted.TLabel").grid(row=0, column=1, sticky=tk.W)
        ttk.Entry(grid, textvariable=self.var_threads, style="Dark.TEntry").grid(
            row=1, column=0, sticky=tk.EW, padx=(0, 6), pady=(2, 6)
        )
        ttk.Entry(grid, textvariable=self.var_timeout, style="Dark.TEntry").grid(
            row=1, column=1, sticky=tk.EW, pady=(2, 6)
        )

        ttk.Label(grid, text="Delay (s)", style="Muted.TLabel").grid(row=2, column=0, sticky=tk.W, padx=(0, 6))
        ttk.Label(grid, text="Min Confidence %", style="Muted.TLabel").grid(row=2, column=1, sticky=tk.W)
        ttk.Entry(grid, textvariable=self.var_delay, style="Dark.TEntry").grid(
            row=3, column=0, sticky=tk.EW, padx=(0, 6), pady=(2, 6)
        )
        ttk.Entry(grid, textvariable=self.var_min_conf, style="Dark.TEntry").grid(
            row=3, column=1, sticky=tk.EW, pady=(2, 6)
        )

        ttk.Label(form, text="Extensions (%EXT%)", style="Muted.TLabel").pack(anchor=tk.W)
        ttk.Entry(form, textvariable=self.var_extensions, style="Dark.TEntry").pack(
            fill=tk.X, pady=(2, 8)
        )

        checks = tk.Frame(form, bg=BG_SURFACE)
        checks.pack(fill=tk.X, pady=(0, 8))
        ttk.Checkbutton(
            checks, text="Smart related-path expansion", variable=self.var_expand, style="Dark.TCheckbutton"
        ).pack(anchor=tk.W, pady=2)
        ttk.Checkbutton(
            checks, text="Verify TLS/SSL certificates", variable=self.var_verify_ssl, style="Dark.TCheckbutton"
        ).pack(anchor=tk.W, pady=2)
        ttk.Checkbutton(
            checks, text="Follow HTTP redirects", variable=self.var_follow_redirects, style="Dark.TCheckbutton"
        ).pack(anchor=tk.W, pady=2)
        ttk.Checkbutton(
            checks, text="Include soft-404 responses", variable=self.var_include_soft404, style="Dark.TCheckbutton"
        ).pack(anchor=tk.W, pady=2)

        tk.Frame(form, bg=BORDER, height=1).pack(fill=tk.X, pady=(4, 10))

        # Section 3: Identity & Headers
        ttk.Label(form, text="IDENTITY & HEADERS", style="Section.TLabel").pack(anchor=tk.W, pady=(0, 6))
        ttk.Label(form, text="User-Agent", style="Muted.TLabel").pack(anchor=tk.W)
        ttk.Entry(form, textvariable=self.var_user_agent, style="Dark.TEntry").pack(
            fill=tk.X, pady=(2, 8)
        )
        ttk.Label(form, text="Custom Headers (Name: Value)", style="Muted.TLabel").pack(anchor=tk.W)
        self.txt_headers = tk.Text(
            form,
            height=3,
            bg=BG_ELEVATED,
            fg=FG_PRIMARY,
            insertbackground=ACCENT_CYAN,
            highlightbackground=BORDER,
            highlightthickness=1,
            relief="flat",
            bd=4,
            font=FONT_MONO,
        )
        self.txt_headers.pack(fill=tk.X, pady=(2, 4))
        if cfg.headers:
            self.txt_headers.insert(
                "1.0", "\n".join(f"{k}: {v}" for k, v in cfg.headers.items())
            )

    def _build_main_panel(self, main_col: tk.Frame) -> None:
        # Filter & Action Toolbar
        toolbar = self._make_card(main_col)
        toolbar.pack(fill=tk.X, pady=(0, 10))
        tb_inner = tk.Frame(toolbar, bg=BG_SURFACE, padx=10, pady=8)
        tb_inner.pack(fill=tk.X)

        self.var_search = tk.StringVar(value="")
        self.var_filter_conf = tk.StringVar(value="0")
        self.var_filter_cat = tk.StringVar(value="All")

        self.var_search.trace_add("write", lambda *_: self._refresh_table())
        self.var_filter_conf.trace_add("write", lambda *_: self._refresh_table())
        self.var_filter_cat.trace_add("write", lambda *_: self._refresh_table())

        ttk.Label(tb_inner, text="Search:", style="Muted.TLabel").pack(side=tk.LEFT, padx=(0, 5))
        ttk.Entry(
            tb_inner, textvariable=self.var_search, width=22, style="Dark.TEntry"
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(tb_inner, text="Min Conf:", style="Muted.TLabel").pack(side=tk.LEFT, padx=(0, 5))
        ttk.Entry(
            tb_inner, textvariable=self.var_filter_conf, width=5, style="Dark.TEntry"
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(tb_inner, text="Category:", style="Muted.TLabel").pack(side=tk.LEFT, padx=(0, 5))
        cat_choices = ["All"] + [c.value for c in Category if c not in (Category.NOT_FOUND, Category.ERROR)]
        self.cmb_category = ttk.Combobox(
            tb_inner,
            textvariable=self.var_filter_cat,
            values=cat_choices,
            state="readonly",
            width=16,
            style="Dark.TCombobox",
        )
        self.cmb_category.pack(side=tk.LEFT, padx=(0, 10))
        self.cmb_category.bind("<<ComboboxSelected>>", lambda _e: self._refresh_table())

        self.btn_clear = ttk.Button(
            tb_inner, text="Clear", command=self._clear_results, style="Secondary.TButton"
        )
        self.btn_clear.pack(side=tk.RIGHT)

        self.btn_export_csv = ttk.Button(
            tb_inner,
            text="Export CSV",
            command=self._export_csv,
            state=tk.DISABLED,
            style="Secondary.TButton",
        )
        self.btn_export_csv.pack(side=tk.RIGHT, padx=(0, 6))

        self.btn_export_json = ttk.Button(
            tb_inner,
            text="Export JSON",
            command=self._export_json,
            state=tk.DISABLED,
            style="Secondary.TButton",
        )
        self.btn_export_json.pack(side=tk.RIGHT, padx=(0, 6))

        # Split Table & Bottom Tabs
        paned = tk.PanedWindow(
            main_col,
            orient=tk.VERTICAL,
            bg=BG_ROOT,
            sashwidth=6,
            sashrelief="flat",
            bd=0,
        )
        paned.pack(fill=tk.BOTH, expand=True)

        # Results Treeview Card
        table_card = self._make_card(paned)
        columns = ("confidence", "status", "category", "path", "title", "final_url")
        self.tree = ttk.Treeview(
            table_card, columns=columns, show="headings", style="Dark.Treeview"
        )
        headings = {
            "confidence": ("Conf %", 65),
            "status": ("Status", 60),
            "category": ("Category", 125),
            "path": ("Path", 185),
            "title": ("Title", 210),
            "final_url": ("Final URL", 260),
        }
        for col, (label, width) in headings.items():
            self.tree.heading(col, text=label, command=lambda c=col: self._sort_column(c))
            self.tree.column(col, width=width, anchor=tk.W)

        # Color-coded tags + subtle striping
        self.tree.tag_configure("even", background=BG_ELEVATED)
        self.tree.tag_configure("odd", background=BG_ROW_ALT)
        self.tree.tag_configure("cat_login_panel", foreground=ACCENT_EMERALD)
        self.tree.tag_configure("cat_admin_indicator", foreground=ACCENT_CYAN)
        self.tree.tag_configure("cat_auth_wall", foreground=ACCENT_AMBER)
        self.tree.tag_configure("cat_redirect", foreground=ACCENT_SKY)
        self.tree.tag_configure("cat_interesting", foreground=FG_PRIMARY)
        self.tree.tag_configure("cat_soft_404", foreground=FG_DIM)
        self.tree.tag_configure("cat_rate_limited", foreground=ACCENT_ROSE)
        self.tree.tag_configure("cat_error", foreground=ACCENT_ROSE)

        yscroll = ttk.Scrollbar(
            table_card,
            orient=tk.VERTICAL,
            command=self.tree.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<<TreeviewSelect>>", self._on_select_row)
        self.tree.bind("<Double-1>", self._on_double_click_row)
        self.tree.bind("<Button-3>", self._on_right_click_row)

        # Context menu
        self._ctx_menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=BG_SURFACE,
            fg=FG_PRIMARY,
            activebackground=BG_SELECT,
            activeforeground="#FFFFFF",
            bd=1,
        )
        self._ctx_menu.add_command(label="Copy URL", command=self._ctx_copy_url)
        self._ctx_menu.add_command(label="Copy Path", command=self._ctx_copy_path)
        self._ctx_menu.add_separator()
        self._ctx_menu.add_command(label="Open in Browser", command=self._ctx_open_browser)

        paned.add(table_card, minsize=220, stretch="always")

        # Bottom Tabbed Panel (Finding Inspector + Live Terminal)
        bottom_card = self._make_card(paned)
        self.notebook = ttk.Notebook(bottom_card, style="Dark.TNotebook")
        self.notebook.pack(fill=tk.BOTH, expand=True)

        inspector_tab = tk.Frame(self.notebook, bg=BG_ELEVATED)
        self.txt_details = tk.Text(
            inspector_tab,
            height=9,
            bg=BG_ELEVATED,
            fg=FG_PRIMARY,
            insertbackground=ACCENT_CYAN,
            relief="flat",
            bd=8,
            wrap=tk.WORD,
            font=FONT_MONO,
            state=tk.DISABLED,
        )
        insp_scroll = ttk.Scrollbar(
            inspector_tab,
            orient=tk.VERTICAL,
            command=self.txt_details.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.txt_details.configure(yscrollcommand=insp_scroll.set)
        self.txt_details.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        insp_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        terminal_tab = tk.Frame(self.notebook, bg=BG_ELEVATED)
        self.txt_terminal = tk.Text(
            terminal_tab,
            height=9,
            bg=BG_ELEVATED,
            fg=FG_PRIMARY,
            insertbackground=ACCENT_CYAN,
            relief="flat",
            bd=8,
            wrap=tk.WORD,
            font=FONT_MONO,
            state=tk.DISABLED,
        )
        self.txt_terminal.tag_configure("ts", foreground=FG_DIM)
        self.txt_terminal.tag_configure("info", foreground=ACCENT_CYAN)
        self.txt_terminal.tag_configure("success", foreground=ACCENT_EMERALD)
        self.txt_terminal.tag_configure("warn", foreground=ACCENT_AMBER)
        self.txt_terminal.tag_configure("error", foreground=ACCENT_ROSE)
        self.txt_terminal.tag_configure("muted", foreground=FG_MUTED)

        term_scroll = ttk.Scrollbar(
            terminal_tab,
            orient=tk.VERTICAL,
            command=self.txt_terminal.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.txt_terminal.configure(yscrollcommand=term_scroll.set)
        self.txt_terminal.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        term_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.notebook.add(inspector_tab, text="Finding Inspector")
        self.notebook.add(terminal_tab, text="Live Terminal")
        paned.add(bottom_card, minsize=165)

    def _set_state_badge(self, label: str, fg: str, bg: str) -> None:
        self.lbl_state_badge.configure(text=label, fg=fg, bg=bg)

    def _log_terminal(self, message: str, tag: str = "muted") -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.txt_terminal.configure(state=tk.NORMAL)
        self.txt_terminal.insert(tk.END, f"[{stamp}] ", "ts")
        self.txt_terminal.insert(tk.END, f"{message}\n", tag)
        self.txt_terminal.see(tk.END)
        self.txt_terminal.configure(state=tk.DISABLED)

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

    def _clear_results(self) -> None:
        self._findings.clear()
        self._findings_by_iid.clear()
        self._summary = None
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self._set_details("")
        self._kpi_high_conf = 0
        self._kpi_auth_redir = 0
        self._kpi_throttles = 0
        self._kpi_soft404 = 0
        self.var_progress.set(0.0)
        self.var_kpi_progress.set("0 / 0 (0%)")
        self.var_kpi_progress_sub.set("Cleared")
        self.var_kpi_hits.set("0")
        self.var_kpi_auth.set("0")
        self.var_kpi_rate_sub.set("0 throttles | 0 soft-404")
        self.btn_export_json.configure(state=tk.DISABLED)
        self.btn_export_csv.configure(state=tk.DISABLED)

    def _start_scan(self) -> None:
        try:
            config = self._build_config_from_ui()
            if not config.target_url:
                raise ValueError("Please enter a target URL or hostname.")
        except Exception as exc:
            messagebox.showerror("Invalid Configuration", str(exc))
            return

        self._clear_results()
        self._kpi_delay = config.delay
        self.var_kpi_rate.set(f"{config.delay:.2f}s delay")
        self.var_kpi_progress_sub.set("Calibrating baseline...")
        self.var_status.set("Starting scan...")
        self._set_state_badge("CALIBRATING", ACCENT_CYAN, "#083344")
        self._log_terminal(f"Starting scan against {config.target_url} (threads={config.threads})", "info")

        self.btn_start.configure(state=tk.DISABLED, bg="#064E3B")
        self.btn_stop.configure(state=tk.NORMAL, bg=ACCENT_ROSE, fg="#FFFFFF", cursor="hand2")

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
            self.var_status.set("Stopping workers...")
            self._set_state_badge("STOPPING", ACCENT_AMBER, "#2A1E08")
            self._log_terminal("Stop requested; draining active workers...", "warn")

    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self._events.get_nowait()
                self._handle_event(kind, payload)
        except queue.Empty:
            pass
        try:
            self._poll_job = self.root.after(100, self._poll_events)
        except tk.TclError:
            self._poll_job = None

    def _passes_toolbar_filter(self, result: ProbeResult) -> bool:
        query = self.var_search.get().strip().lower()
        if query:
            haystack = f"{result.path} {result.title} {result.final_url}".lower()
            if query not in haystack:
                return False

        selected_cat = self.var_filter_cat.get()
        if selected_cat and selected_cat != "All" and result.category.value != selected_cat:
            return False

        raw_min = self.var_filter_conf.get().strip()
        if raw_min:
            try:
                if result.confidence < int(raw_min):
                    return False
            except ValueError:
                pass
        return True

    def _insert_tree_row(self, result: ProbeResult, row_index: int) -> None:
        stripe = "even" if row_index % 2 == 0 else "odd"
        cat_tag = f"cat_{result.category.value}"
        iid = self.tree.insert(
            "",
            tk.END,
            values=(
                result.confidence,
                result.status_code if result.status_code is not None else "ERR",
                result.category.value,
                result.path,
                result.title,
                result.final_url,
            ),
            tags=(stripe, cat_tag),
        )
        self._findings_by_iid[iid] = result

    def _refresh_table(self) -> None:
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self._findings_by_iid.clear()
        idx = 0
        for item in self._findings:
            if self._passes_toolbar_filter(item):
                self._insert_tree_row(item, idx)
                idx += 1

    def _handle_event(self, kind: str, payload: object) -> None:
        if kind == "status":
            self.var_status.set(str(payload))
        elif kind == "calibration" and isinstance(payload, BaselineProfile):
            note = payload.notes[0] if payload.notes else "Baseline calibrated."
            self.var_status.set(note)
            self._set_state_badge("SCANNING", ACCENT_EMERALD, "#052E23")
            tag = "warn" if payload.soft_404_detected else "info"
            self._log_terminal(f"[baseline] {note}", tag=tag)
        elif kind == "finding" and isinstance(payload, ProbeResult):
            self._findings.append(payload)
            if payload.confidence >= 70 or payload.category in (
                Category.LOGIN_PANEL,
                Category.ADMIN_INDICATOR,
            ):
                self._kpi_high_conf += 1
                self.var_kpi_hits.set(str(self._kpi_high_conf))
            if payload.category in (Category.AUTH_WALL, Category.REDIRECT):
                self._kpi_auth_redir += 1
                self.var_kpi_auth.set(str(self._kpi_auth_redir))

            if self._passes_toolbar_filter(payload):
                self._insert_tree_row(payload, len(self.tree.get_children()))

            if payload.confidence >= 60:
                self._log_terminal(
                    f"[HIT {payload.confidence}%] [{payload.status_code}] "
                    f"[{payload.category.value}] {payload.url}",
                    tag="success" if payload.category == Category.LOGIN_PANEL else "info",
                )
        elif kind == "progress" and isinstance(payload, dict):
            total = max(1, int(payload.get("total", 1)))
            completed = int(payload.get("completed", 0))
            pct = min(100.0, (completed / total) * 100.0)
            self._kpi_soft404 = int(payload.get("soft_404_suppressed", 0))
            self.var_progress.set(pct)
            self.var_kpi_progress.set(f"{completed} / {total} ({pct:.0f}%)")
            self.var_kpi_progress_sub.set(f"{payload.get('findings', 0)} matched findings")
            self.var_kpi_rate_sub.set(
                f"{self._kpi_throttles} throttles | {self._kpi_soft404} soft-404"
            )
            self.var_status.set(
                f"Probing {completed}/{total} • Hits: {payload.get('findings', 0)}"
            )
        elif kind == "rate_limit" and isinstance(payload, dict):
            self._kpi_throttles += 1
            delay = payload.get("current_delay", self._kpi_delay)
            self.var_kpi_rate.set(f"{delay}s backoff")
            self.var_kpi_rate_sub.set(
                f"{self._kpi_throttles} throttles | {self._kpi_soft404} soft-404"
            )
            self._set_state_badge("RATE LIMITED", ACCENT_ROSE, "#3B121D")
            msg = (
                f"[throttle] {payload.get('reason')} on {payload.get('path')} -> "
                f"pause {payload.get('pause_seconds')}s (delay={delay}s)"
            )
            self.var_status.set(msg)
            self._log_terminal(msg, tag="warn")
        elif kind == "done_payload" and isinstance(payload, tuple):
            findings, summary = payload
            self._findings = findings
            self._summary = summary
            self._kpi_high_conf = sum(
                1
                for item in findings
                if item.confidence >= 70
                or item.category in (Category.LOGIN_PANEL, Category.ADMIN_INDICATOR)
            )
            self._kpi_auth_redir = sum(
                1
                for item in findings
                if item.category in (Category.AUTH_WALL, Category.REDIRECT)
            )
            self.var_kpi_hits.set(str(self._kpi_high_conf))
            self.var_kpi_auth.set(str(self._kpi_auth_redir))
            self._refresh_table()
            if not summary.aborted:
                self.var_progress.set(100.0)
                self._set_state_badge("COMPLETED", ACCENT_EMERALD, "#052E23")
                state = "Completed"
            else:
                self._set_state_badge("STOPPED", ACCENT_AMBER, "#2A1E08")
                state = "Stopped"
            self.var_kpi_progress.set(
                f"{summary.completed} / {summary.total_candidates} "
                f"({100 if not summary.aborted else int(self.var_progress.get())}%)"
            )
            self.var_kpi_progress_sub.set(f"Elapsed: {summary.elapsed_seconds:.2f}s")
            self.var_kpi_rate_sub.set(
                f"{summary.rate_limit_events} throttles | {summary.soft_404_suppressed} soft-404"
            )
            summary_msg = (
                f"{state}: {summary.findings_count} findings in {summary.elapsed_seconds:.2f}s "
                f"(soft-404 filtered: {summary.soft_404_suppressed}, throttles: {summary.rate_limit_events})"
            )
            self.var_status.set(summary_msg)
            self._log_terminal(summary_msg, tag="info")
            self._reset_buttons()
        elif kind == "error":
            self._set_state_badge("ERROR", ACCENT_ROSE, "#3B121D")
            self._log_terminal(f"Scan error: {payload}", tag="error")
            messagebox.showerror("Scan Error", str(payload))
            self.var_status.set("Error")
            self._reset_buttons()

    def _reset_buttons(self) -> None:
        self.btn_start.configure(state=tk.NORMAL, bg=ACCENT_EMERALD, fg="#041E17")
        self.btn_stop.configure(
            state=tk.DISABLED, bg="#3B121D", fg=ACCENT_ROSE, cursor=""
        )
        export_state = tk.NORMAL if self._findings else tk.DISABLED
        self.btn_export_json.configure(state=export_state)
        self.btn_export_csv.configure(state=export_state)

    def _selected_finding(self) -> Optional[ProbeResult]:
        selection = self.tree.selection()
        if not selection:
            return None
        return self._findings_by_iid.get(selection[0])

    def _on_select_row(self, _event: object) -> None:
        finding = self._selected_finding()
        if not finding:
            return
        hops = " -> ".join(f"{h.status_code}:{h.url}" for h in finding.redirect_chain)
        lines = [
            f"Target URL     : {finding.url}",
            f"Final URL      : {finding.final_url}",
            f"Status / Cat   : {finding.status_code} | {finding.category.value} | Confidence: {finding.confidence}%",
            f"Page Title     : {finding.title or '(none)'}",
            f"Metrics        : {finding.content_length} bytes | {finding.response_time_ms:.1f} ms | {finding.content_type or 'unknown'}",
        ]
        if hops:
            lines.append(f"Redirect Chain : {hops}")
        if finding.expanded_from:
            lines.append(f"Expanded From  : {finding.expanded_from}")
        if finding.auth_header:
            lines.append(f"WWW-Auth       : {finding.auth_header}")
        lines.append("Scoring Reasons:")
        for reason in finding.reasons:
            lines.append(f"  • {reason}")
        self._set_details("\n".join(lines))

    def _copy_to_clipboard(self, text: str, label: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.var_status.set(f"Copied {label} to clipboard")
        self._log_terminal(f"Copied {label}: {text}", tag="muted")

    def _on_double_click_row(self, _event: object) -> None:
        finding = self._selected_finding()
        if finding:
            self._copy_to_clipboard(finding.final_url, "URL")

    def _on_right_click_row(self, event: tk.Event) -> None:
        row_iid = self.tree.identify_row(event.y)
        if not row_iid:
            return
        self.tree.selection_set(row_iid)
        self._on_select_row(event)
        try:
            self._ctx_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._ctx_menu.grab_release()

    def _ctx_copy_url(self) -> None:
        finding = self._selected_finding()
        if finding:
            self._copy_to_clipboard(finding.final_url, "URL")

    def _ctx_copy_path(self) -> None:
        finding = self._selected_finding()
        if finding:
            self._copy_to_clipboard(finding.path, "path")

    def _ctx_open_browser(self) -> None:
        finding = self._selected_finding()
        if finding:
            webbrowser.open(finding.final_url)
            self._log_terminal(f"Opened in browser: {finding.final_url}", tag="info")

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
            existing_tags = [t for t in self.tree.item(iid, "tags") if t not in ("even", "odd")]
            existing_tags.insert(0, "even" if index % 2 == 0 else "odd")
            self.tree.item(iid, tags=tuple(existing_tags))

    def _export_json(self) -> None:
        if not self._summary:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
        )
        if path:
            export_json(path, self._findings, self._summary)
            self._log_terminal(f"Exported JSON report to {path}", tag="info")
            messagebox.showinfo("Export Complete", f"Saved JSON report to {path}")

    def _export_csv(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if path:
            export_csv(path, self._findings)
            self._log_terminal(f"Exported CSV report to {path}", tag="info")
            messagebox.showinfo("Export Complete", f"Saved CSV report to {path}")

    def _on_close(self) -> None:
        if self._poll_job is not None:
            try:
                self.root.after_cancel(self._poll_job)
            except tk.TclError:
                pass
            self._poll_job = None
        if self._engine:
            self._engine.stop()
        self.root.destroy()


def launch_gui(initial_config: Optional[ScanConfig] = None) -> None:
    """Create and run the Panel Scout desktop GUI."""
    _set_windows_app_id()
    root = tk.Tk()
    PanelScoutApp(root, initial_config=initial_config)
    root.mainloop()
