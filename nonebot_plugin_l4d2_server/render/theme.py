"""Shared visual language for command sheets and server status."""

from __future__ import annotations

from functools import lru_cache

from PIL import ImageDraw, ImageFont

from ..config import config
from ..version import __version__
from .fonts import core_font

INK = "#10252B"
PAPER = "#EFF1EA"
AMBER = "#FFBA45"
TEAL = "#086461"
WIDTH = 1000


@lru_cache(maxsize=32)
def theme_font(size: int) -> ImageFont.FreeTypeFont:
    if not config.l4_font:
        for name in (
            "NotoSansCJK-Regular.ttc",
            "msyh.ttc",
            "SourceHanSansSC-Regular.otf",
        ):
            try:
                return ImageFont.truetype(name, size)
            except OSError:
                continue
    return core_font(size)


def header(d: ImageDraw.ImageDraw, title: str, note: str) -> None:
    d.rectangle((0, 0, WIDTH, 236), fill=INK)
    # A skyline and radio tower drawn at output resolution.
    for i, h in enumerate((29, 45, 34, 69, 93, 70, 123, 85, 105, 70, 88, 64, 42, 66)):
        x = 482 + i * 39
        d.rectangle((x, 236 - h, x + 39, 236), fill="#214049")
        for j in range(1, h // 18):
            if (j + i) % 3:
                d.rectangle(
                    (x + 12, 236 - j * 18, x + 18, 240 - j * 18),
                    fill="#547074",
                )
    x = 846
    for radius in (34, 55, 76):
        for start in (-42, 138):
            d.arc(
                (x - radius, 80 - radius, x + radius, 80 + radius),
                start,
                start + 84,
                fill="#78C2B8",
                width=5,
            )
    d.ellipse((x - 10, 70, x + 10, 90), fill=AMBER)
    for sign in (-1, 1):
        d.line((x, 85, x + sign * 42, 236), fill=PAPER, width=6)
    for j in range(3):
        y = 128 + j * 36
        r = 12 + j * 10
        d.line((x - r, y, x + r, y, x - r - 10, y + 36), fill=PAPER, width=4)
    d.rectangle((0, 230, WIDTH, 237), fill=AMBER)
    for i in range(16):
        left = 640 + i * 24
        d.polygon(
            [(left, 230), (left + 12, 230), (left + 6, 237), (left - 6, 237)],
            fill=INK,
        )
    d.rounded_rectangle((48, 33, 179, 80), radius=5, fill=AMBER)
    d.text(
        (113, 56),
        "L4D2",
        font=theme_font(34),
        fill=INK,
        anchor="mm",
        stroke_width=1,
    )
    d.text(
        (202, 56),
        f"求生之路 2    /    v{__version__}",
        font=theme_font(28),
        fill="#B5D0CA",
        anchor="lm",
    )

    d.text(
        (45, 130),
        fit(title, 58, 665),
        font=theme_font(58),
        fill=PAPER,
        anchor="lm",
        stroke_width=2,
    )
    size = 28 if theme_font(28).getlength(note) < 910 else 23
    d.text(
        (49, 197),
        fit(note, size, 910),
        font=theme_font(size),
        fill="#FFFFFF",
        anchor="lm",
    )


def fit(text: object, size: int, width: int) -> str:
    value = " ".join(str(text).split())
    font = theme_font(size)
    if font.getlength(value) <= width:
        return value
    lo, hi = 0, len(value)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if font.getlength(value[:mid] + "...") <= width:
            lo = mid
        else:
            hi = mid - 1
    return value[:lo] + "..."


def status(count: int, capacity: int) -> tuple[str, str, str]:
    if capacity <= 0:
        return "error", "无响应", "#A14334"
    if count >= capacity:
        return "full", "已满", "#AB4B24"
    if not count:
        return "none", "空服", "#506573"
    return "open", f"余 {capacity - count} 位", TEAL
