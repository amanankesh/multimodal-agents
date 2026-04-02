from __future__ import annotations

import io
import textwrap
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from ..schemas import PngSpec


def _get_font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size=size)
    except Exception:
        return ImageFont.load_default()


def generate_png(spec: PngSpec) -> bytes:
    """
    High-contrast, readable, simple layout PNG intended as a "document-like" image.
    """
    width, height = 1400, 1800
    margin = 80
    bg = (255, 255, 255)
    fg = (10, 10, 10)

    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    title_font = _get_font(52)
    subtitle_font = _get_font(32)
    heading_font = _get_font(34)
    body_font = _get_font(28)
    footer_font = _get_font(22)

    y = margin

    def write_wrapped(text: str, font: ImageFont.ImageFont, line_height: int, max_width: int) -> None:
        nonlocal y
        if not text:
            return
        avg_char_px = max(8, int(font.size * 0.55)) if hasattr(font, "size") else 14
        wrap_width = max(20, max_width // avg_char_px)
        for line in textwrap.wrap(text, width=wrap_width):
            draw.text((margin, y), line, fill=fg, font=font)
            y += line_height

    # Title
    write_wrapped(spec.title.strip() or "Document", title_font, 64, width - 2 * margin)
    y += 10

    # Subtitle
    if spec.subtitle:
        write_wrapped(spec.subtitle.strip(), subtitle_font, 44, width - 2 * margin)
        y += 18

    # Divider
    draw.line((margin, y, width - margin, y), fill=(210, 210, 210), width=3)
    y += 30

    # Sections
    for sec in spec.sections or []:
        heading = str(sec.get("heading") or "").strip()
        bullets = sec.get("bullets") or []

        if heading:
            write_wrapped(heading, heading_font, 48, width - 2 * margin)
            y += 6

        for b in bullets:
            btxt = str(b).strip()
            if not btxt:
                continue
            write_wrapped(f"• {btxt}", body_font, 40, width - 2 * margin)
        y += 18

        if y > height - 220:
            break

    # Footer
    if spec.footer:
        y = max(y, height - 160)
        draw.line((margin, y, width - margin, y), fill=(230, 230, 230), width=2)
        y += 18
        write_wrapped(spec.footer.strip(), footer_font, 30, width - 2 * margin)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()

