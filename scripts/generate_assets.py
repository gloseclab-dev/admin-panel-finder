#!/usr/bin/env python3
"""Generate transparent multi-resolution PNG and ICO icons for Panel Scout."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
ICO_SIZES = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def render_icon(size: int = 512) -> Image.Image:
    """Render a transparent obsidian terminal + cyan/emerald radar-reticle icon."""
    s = size
    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # Subtle outer cyan glow behind the rounded terminal card
    margin = int(s * 0.08)
    radius = int(s * 0.17)
    box = (margin, margin, s - margin, s - margin)

    glow_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow_layer)
    glow_draw.rounded_rectangle(
        box,
        radius=radius,
        outline=(34, 211, 238, 150),
        width=max(2, int(s * 0.028)),
    )
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=max(1, s * 0.022)))
    canvas = Image.alpha_composite(canvas, glow_layer)

    # Main obsidian terminal window body (#0B1120)
    card_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card_layer)
    draw.rounded_rectangle(
        box,
        radius=radius,
        fill=(11, 17, 32, 255),
        outline=(34, 211, 238, 235),
        width=max(2, int(s * 0.018)),
    )

    # Top titlebar divider & 3 minimal window dots
    header_y = int(s * 0.23)
    draw.line(
        [(margin + int(s * 0.02), header_y), (s - margin - int(s * 0.02), header_y)],
        fill=(30, 41, 59, 255),
        width=max(1, int(s * 0.008)),
    )
    dot_r = max(2, int(s * 0.019))
    dot_y = int(s * 0.158)
    dot_start_x = margin + int(s * 0.095)
    dot_gap = int(s * 0.062)
    dot_colors = [
        (244, 63, 94, 235),   # Rose
        (245, 158, 11, 235),  # Amber
        (16, 185, 129, 235),  # Emerald
    ]
    for idx, color in enumerate(dot_colors):
        cx = dot_start_x + idx * dot_gap
        draw.ellipse((cx - dot_r, dot_y - dot_r, cx + dot_r, dot_y + dot_r), fill=color)

    # Centered radar reticle below titlebar
    rcx = s // 2
    rcy = int(s * 0.56)
    outer_r = int(s * 0.24)
    inner_r = int(s * 0.15)
    stroke = max(2, int(s * 0.016))

    # Subtle radar sweep sector fill
    sweep_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sweep_draw = ImageDraw.Draw(sweep_layer)
    sweep_draw.pieslice(
        (rcx - outer_r, rcy - outer_r, rcx + outer_r, rcy + outer_r),
        start=305,
        end=360,
        fill=(16, 185, 129, 55),
    )
    card_layer = Image.alpha_composite(card_layer, sweep_layer)
    draw = ImageDraw.Draw(card_layer)

    # Concentric radar rings
    draw.ellipse(
        (rcx - outer_r, rcy - outer_r, rcx + outer_r, rcy + outer_r),
        outline=(34, 211, 238, 175),
        width=stroke,
    )
    draw.ellipse(
        (rcx - inner_r, rcy - inner_r, rcx + inner_r, rcy + inner_r),
        outline=(16, 185, 129, 130),
        width=max(1, int(stroke * 0.75)),
    )

    # Cardinal reticle ticks around outer ring
    tick_len = int(s * 0.045)
    tick_w = max(2, int(s * 0.015))
    tick_color = (34, 211, 238, 220)
    # Top, bottom, left, right ticks
    draw.line([(rcx, rcy - outer_r - tick_len // 2), (rcx, rcy - outer_r + tick_len)], fill=tick_color, width=tick_w)
    draw.line([(rcx, rcy + outer_r - tick_len), (rcx, rcy + outer_r + tick_len // 2)], fill=tick_color, width=tick_w)
    draw.line([(rcx - outer_r - tick_len // 2, rcy), (rcx - outer_r + tick_len, rcy)], fill=tick_color, width=tick_w)
    draw.line([(rcx + outer_r - tick_len, rcy), (rcx + outer_r + tick_len // 2, rcy)], fill=tick_color, width=tick_w)

    # Sharp ">_" prompt emblem centered inside the reticle
    prompt_w = max(3, int(s * 0.028))
    chev_left = rcx - int(s * 0.095)
    chev_right = rcx - int(s * 0.012)
    chev_top = rcy - int(s * 0.055)
    chev_bot = rcy + int(s * 0.055)
    draw.line(
        [(chev_left, chev_top), (chev_right, rcy), (chev_left, chev_bot)],
        fill=(34, 211, 238, 255),
        width=prompt_w,
        joint="curve",
    )

    # Underscore cursor bar in emerald
    bar_y = chev_bot + int(s * 0.005)
    bar_x1 = rcx + int(s * 0.015)
    bar_x2 = rcx + int(s * 0.105)
    draw.line(
        [(bar_x1, bar_y), (bar_x2, bar_y)],
        fill=(16, 185, 129, 255),
        width=prompt_w,
    )

    return Image.alpha_composite(canvas, card_layer)


def generate_assets(output_dir: Path = ASSETS_DIR) -> tuple[Path, Path]:
    """Write assets/panel_scout.png (256px) and multi-res assets/panel_scout.ico."""
    output_dir.mkdir(parents=True, exist_ok=True)
    master = render_icon(512)

    png_path = output_dir / "panel_scout.png"
    png_256 = master.resize((256, 256), Image.Resampling.LANCZOS)
    png_256.save(png_path, format="PNG")

    ico_path = output_dir / "panel_scout.ico"
    ico_frames = [
        master.resize(sz, Image.Resampling.LANCZOS) for sz in ICO_SIZES
    ]
    ico_frames[-1].save(
        ico_path,
        format="ICO",
        sizes=ICO_SIZES,
        append_images=ico_frames[:-1],
    )
    return png_path, ico_path


if __name__ == "__main__":
    png, ico = generate_assets()
    print(f"Generated {png} and {ico}")
