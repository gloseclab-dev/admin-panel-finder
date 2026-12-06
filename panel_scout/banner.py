"""Vibrant TrueColor ANSI startup banner with Windows VT and ASCII fallbacks."""

from __future__ import annotations

import os
import sys
from typing import Optional, TextIO

from panel_scout import __version__

RESET = "\033[0m"
BOLD = "\033[1m"

# Palette RGB tuples
RGB_DOT_RED = (0xFF, 0x5F, 0x56)      # #FF5F56
RGB_DOT_YELLOW = (0xFF, 0xBD, 0x2E)   # #FFBD2E
RGB_DOT_GREEN = (0x27, 0xC9, 0x3F)    # #27C93F
RGB_CYAN = (0x22, 0xD3, 0xEE)         # #22D3EE
RGB_INDIGO = (0x81, 0x8C, 0xF8)       # #818CF8
RGB_EMERALD = (0x10, 0xB9, 0x81)      # #10B981
RGB_PURPLE = (0xA8, 0x55, 0xF7)       # #A855F7
RGB_MAGENTA = (0xEC, 0x48, 0x99)      # #EC4899
RGB_GOLD = (0xF5, 0x9E, 0x0B)         # #F59E0B
RGB_WHITE = (0xE2, 0xE8, 0xF0)        # #E2E8F0
RGB_VIOLET = (0xC0, 0x84, 0xFC)       # #C084FC
RGB_SLATE = (0x64, 0x74, 0x8B)        # #64748B

_PANEL_LINES = (
    "█▀█ ▄▀█ █▄ █ █▀▀ █    ",
    "█▀▀ █▀█ █ ▀█ █▀  █    ",
    "▀   ▀ ▀ ▀  ▀ ▀▀▀ ▀▀▀  ",
)

_SCOUT_LINES = (
    "█▀▀ █▀▀ █▀█ █ █ ▀█▀",
    "▀▀█ █   █ █ █ █  █ ",
    "▀▀▀ ▀▀▀ ▀▀▀ ▀▀▀  ▀ ",
)


def _fg(rgb: tuple[int, int, int], bold: bool = False) -> str:
    r, g, b = rgb
    prefix = BOLD if bold else ""
    return f"{prefix}\033[38;2;{r};{g};{b}m"


def _lerp_rgb(
    start: tuple[int, int, int],
    end: tuple[int, int, int],
    t: float,
) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        round(start[0] + (end[0] - start[0]) * t),
        round(start[1] + (end[1] - start[1]) * t),
        round(start[2] + (end[2] - start[2]) * t),
    )


def _gradient_text(
    text: str,
    start_rgb: tuple[int, int, int],
    end_rgb: tuple[int, int, int],
    use_color: bool,
    bold: bool = False,
) -> str:
    if not use_color or not text:
        return text
    length = len(text)
    denom = max(1, length - 1)
    parts: list[str] = []
    for idx, ch in enumerate(text):
        if ch == " ":
            parts.append(" ")
        else:
            rgb = _lerp_rgb(start_rgb, end_rgb, idx / denom)
            parts.append(f"{_fg(rgb, bold=bold)}{ch}")
    parts.append(RESET)
    return "".join(parts)


def enable_windows_vt_processing() -> bool:
    """Enable ENABLE_VIRTUAL_TERMINAL_PROCESSING on Windows stdout console."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes

        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
        kernel32.GetStdHandle.restype = wintypes.HANDLE
        kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetConsoleMode.restype = wintypes.BOOL
        kernel32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.SetConsoleMode.restype = wintypes.BOOL

        handle = kernel32.GetStdHandle(0xFFFFFFF5)  # STD_OUTPUT_HANDLE (-11)
        if handle in (None, 0, ctypes.c_void_p(-1).value):
            return False
        mode = wintypes.DWORD()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        enable_vt = 0x0004
        if not (mode.value & enable_vt):
            if not kernel32.SetConsoleMode(handle, mode.value | enable_vt):
                return False
        return True
    except Exception:
        return False


def should_use_color(stream: Optional[TextIO] = None) -> bool:
    """Return True when ANSI colors should be emitted for the given output stream."""
    target = stream if stream is not None else sys.stdout
    if os.environ.get("NO_COLOR"):
        return False
    try:
        is_tty = bool(target.isatty())
    except Exception:
        is_tty = False
    if not is_tty:
        return False
    if sys.platform == "win32" and not enable_windows_vt_processing():
        return False
    return True


def _supports_unicode(stream: Optional[TextIO] = None) -> bool:
    target = stream if stream is not None else sys.stdout
    encoding = getattr(target, "encoding", None) or "utf-8"
    sample = "╭─ ● ● ● ─────╮ │ ( >_ ) ╰─────────────╯ █▀█"
    try:
        sample.encode(encoding)
        return True
    except (UnicodeEncodeError, LookupError):
        return False


def _colorize_box_line_0(use_color: bool, unicode_ok: bool) -> str:
    dots = ("●", "●", "●") if unicode_ok else ("*", "*", "*")
    left = "╭─ " if unicode_ok else "+- "
    right = " ─────╮" if unicode_ok else " -----+"
    if not use_color:
        return f"{left}{dots[0]} {dots[1]} {dots[2]}{right}"

    left_grad = _gradient_text(left, RGB_CYAN, _lerp_rgb(RGB_CYAN, RGB_INDIGO, 0.25), True)
    dot_str = (
        f"{_fg(RGB_DOT_RED)}{dots[0]} "
        f"{_fg(RGB_DOT_YELLOW)}{dots[1]} "
        f"{_fg(RGB_DOT_GREEN)}{dots[2]}{RESET}"
    )
    right_grad = _gradient_text(
        right, _lerp_rgb(RGB_CYAN, RGB_INDIGO, 0.45), _lerp_rgb(RGB_CYAN, RGB_INDIGO, 0.75), True
    )
    return f"{left_grad}{dot_str}{right_grad}"


def _colorize_box_line_1(use_color: bool, unicode_ok: bool) -> str:
    bar = "│" if unicode_ok else "|"
    if not use_color:
        return f"{bar}   ( >_ )    {bar}"

    left_bar = f"{_fg(_lerp_rgb(RGB_CYAN, RGB_INDIGO, 0.20))}{bar}{RESET}"
    right_bar = f"{_fg(_lerp_rgb(RGB_CYAN, RGB_INDIGO, 0.85))}{bar}{RESET}"
    prompt = (
        f"{_fg(RGB_CYAN)}({RESET} "
        f"{_fg(RGB_EMERALD, bold=True)}>_{RESET} "
        f"{_fg(RGB_CYAN)}){RESET}"
    )
    return f"{left_bar}   {prompt}    {right_bar}"


def _colorize_box_line_2(use_color: bool, unicode_ok: bool) -> str:
    bottom = "╰─────────────╯" if unicode_ok else "+-------------+"
    return _gradient_text(
        bottom,
        _lerp_rgb(RGB_CYAN, RGB_INDIGO, 0.35),
        RGB_INDIGO,
        use_color,
    )


def render_banner(
    version: str = __version__,
    use_color: Optional[bool] = None,
    use_unicode: Optional[bool] = None,
    stream: Optional[TextIO] = None,
) -> str:
    """Render the multi-line startup banner with TrueColor ANSI and ASCII fallback."""
    color = should_use_color(stream) if use_color is None else use_color
    unicode_ok = _supports_unicode(stream) if use_unicode is None else use_unicode

    box_lines = (
        _colorize_box_line_0(color, unicode_ok),
        _colorize_box_line_1(color, unicode_ok),
        _colorize_box_line_2(color, unicode_ok),
    )

    if unicode_ok:
        wordmark_lines = []
        for panel_part, scout_part in zip(_PANEL_LINES, _SCOUT_LINES):
            p_str = _gradient_text(panel_part, RGB_CYAN, RGB_PURPLE, color)
            s_str = _gradient_text(scout_part, RGB_MAGENTA, RGB_EMERALD, color)
            wordmark_lines.append(f"{p_str} {s_str}")
    else:
        p_ascii = _gradient_text("PANEL", RGB_CYAN, RGB_PURPLE, color, bold=True)
        s_ascii = _gradient_text("SCOUT", RGB_MAGENTA, RGB_EMERALD, color, bold=True)
        rule = _gradient_text("-----------", RGB_CYAN, RGB_EMERALD, color)
        wordmark_lines = [
            f"{p_ascii} {s_ascii}",
            rule,
            "",
        ]

    if color:
        sep = f"  {_fg(RGB_SLATE)}|{RESET}  "
        subtitle = (
            f"                 "
            f"{_fg(RGB_GOLD, bold=True)}v{version}{RESET}"
            f"{sep}"
            f"{_fg(RGB_WHITE)}Smart Recon Engine{RESET}"
            f"{sep}"
            f"{_fg(RGB_VIOLET, bold=True)}GloSecLab{RESET}"
        )
    else:
        subtitle = f"                 v{version}  |  Smart Recon Engine  |  GloSecLab"

    lines = [
        f"{box_lines[0]}  {wordmark_lines[0]}",
        f"{box_lines[1]}  {wordmark_lines[1]}",
        f"{box_lines[2]}  {wordmark_lines[2]}".rstrip(),
        subtitle,
    ]
    return "\n".join(lines)


def print_banner(
    version: str = __version__,
    stream: Optional[TextIO] = None,
) -> None:
    """Print the startup banner with a single leading and trailing blank line."""
    target = stream if stream is not None else sys.stdout
    print(f"\n{render_banner(version=version, stream=target)}\n", file=target)
