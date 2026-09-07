"""Title and credit cards rendered with Pillow."""
from __future__ import annotations

from pathlib import Path
from typing import List

from PIL import Image, ImageDraw, ImageFont


def load_font(size: int):
    for candidate in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                      "DejaVuSerif.ttf", "Arial.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render_card(lines: List[str], path: Path, *, width: int, height: int,
                title: bool = False, bg=(6, 6, 8), fg=(232, 228, 218)) -> Path:
    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)
    big = load_font(int(height * (0.11 if title else 0.045)))
    small = load_font(int(height * 0.035))
    rendered = []
    for i, line in enumerate(lines):
        font = big if (title and i == 0) else small
        rendered.append((line, font, font.size * 1.5 if line else font.size * 0.8))
    total = sum(h for _, _, h in rendered)
    y = (height - total) / 2
    for line, font, h in rendered:
        if line:
            w = draw.textlength(line, font=font)
            draw.text(((width - w) / 2, y), line, fill=fg, font=font)
        y += h
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "PNG")
    return path


def paginate(lines: List[str], per_page: int = 14) -> List[List[str]]:
    pages, cur = [], []
    for line in lines:
        cur.append(line)
        if len(cur) >= per_page:
            pages.append(cur)
            cur = []
    if cur:
        pages.append(cur)
    return pages or [[]]
