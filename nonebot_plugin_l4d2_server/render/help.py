"""Two compact command sheets. Render off the event loop and cache encoded images."""

from __future__ import annotations

import asyncio
import json
from functools import lru_cache
from io import BytesIO

from nonebot.log import logger
from PIL import Image, ImageDraw

from ..consts import HELP_DATA_PATH
from .fonts import resolve_font_path
from .theme import AMBER, INK, PAPER, TEAL, WIDTH, header, theme_font

ROW = 70


def _label(d, x, y, text, width, size, color, *, bold=False):
    while size > 20 and theme_font(size).getlength(text) > width - 6:
        size -= 1
    if theme_font(size).getlength(text) > width - 6:
        raise ValueError(f"帮助条目过长：{text}")
    d.text(
        (x, y),
        text,
        anchor="lm",
        font=theme_font(size),
        fill=color,
        stroke_width=int(bold),
    )


@lru_cache(maxsize=4)
def _render(page: str, raw: str, _font_path: str | None) -> bytes:
    sections = json.loads(raw)[page]
    height = 266 + sum(100 + ROW * len(rows) for _, rows in sections) + 100
    image = Image.new("RGB", (WIDTH, height), PAPER)
    d = ImageDraw.Draw(image)
    header(
        d,
        f"{page}指令",
        "示例中的「云」可换成你的组名"
        if page == "玩家"
        else "服组需超级用户权限，地图按配置授权",
    )
    y = 266
    for index, (section, rows) in enumerate(sections, 1):
        bottom = y + 76 + ROW * len(rows)
        d.rounded_rectangle((32, y, 968, bottom), radius=16, fill="#FFFFFF")
        d.rounded_rectangle((32, y, 968, y + 70), radius=16, fill="#D6E5DE")
        d.rectangle((32, y + 40, 968, y + 70), fill="#D6E5DE")
        d.rounded_rectangle((53, y + 13, 115, y + 57), radius=7, fill=TEAL)
        d.text(
            (84, y + 35),
            f"{index:02d}",
            anchor="mm",
            font=theme_font(27),
            fill="white",
        )
        _label(d, 135, y + 35, section, 550, 35, INK, bold=True)
        _label(d, 788, y + 35, "指令示例", 166, 26, TEAL)
        y += 70
        for command, description in rows:
            _label(d, 60, y + ROW // 2, description, 399, 31, "#35464D")
            _label(d, 486, y + ROW // 2, command, 464, 34, TEAL, bold=True)
            y += ROW
            if y < bottom - 6:
                d.line((59, y, 941, y), fill="#E3EBE8", width=2)
        y = bottom + 24
    d.rectangle((0, y, WIDTH, height), fill=INK)
    other = "l4d2帮助 管理" if page == "玩家" else "l4d2帮助"
    hint = "查看管理指令" if page == "玩家" else "返回玩家指令"
    _label(d, 49, y + 50, hint, 400, 31, PAPER)
    _label(d, 486, y + 50, other, 460, 35, AMBER, bold=True)
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _build(page: str, as_text: bool) -> bytes | str:
    try:
        raw = HELP_DATA_PATH.read_text(encoding="utf8")
        sections = json.loads(raw)[page]
    except (OSError, ValueError, KeyError, TypeError):
        logger.exception("无法加载帮助数据")
        return "帮助数据不可用，请检查 render/help/Help.json"
    if not as_text:
        try:
            return _render(page, raw, resolve_font_path())
        except Exception:
            logger.exception("帮助图渲染失败，改用文字")
    lines = [f"L4D2 · {page}指令（云为示例组名）"]
    for section, rows in sections:
        lines.append(f"\n【{section}】")
        lines.extend(f"{cmd}  {desc}" for cmd, desc in rows)
    lines.append("\nl4d2帮助 管理" if page == "玩家" else "\nl4d2帮助")
    return "\n".join(lines)


async def build_help_image(page: str = "玩家", *, as_text: bool = False) -> bytes | str:
    return await asyncio.to_thread(_build, page, as_text)
