"""Single-server card renderer (PIL image or plain text)."""

from __future__ import annotations

import asyncio
import io
from functools import lru_cache

from a2s import Player
from PIL import Image, ImageDraw, ImageFont

from ..config import config
from .fonts import core_font
from .theme import AMBER, INK, PAPER, TEAL, WIDTH, fit, header, status, theme_font

# 单张图片宽度（像素），超长行会按像素宽度自动换行
MARGIN = 16
LINE_SPACING = 7
FONT_SIZE = 18

# 兼容旧版通用文字卡的底色
DEFAULT_CARD_BG_COLOR = (73, 109, 137)


def _resolve_card_background(img_w: int, img_h: int) -> Image.Image:
    """通用文字卡使用纯色背景。"""
    return Image.new("RGB", (img_w, img_h), DEFAULT_CARD_BG_COLOR)


@lru_cache(maxsize=16)
def _load_font(size: int) -> ImageFont.FreeTypeFont:
    """复用 ``render.fonts.core_font``，保证 L4_FONT 对所有出图路径一致生效。"""
    return core_font(size)


def _format_dur(seconds: float) -> str:
    """Format seconds as ``Hh Mm Ss`` (zero components omitted)."""
    total = int(seconds)
    m, s = divmod(total, 60)
    h, m = divmod(m, 60)
    out = ""
    if h:
        out += f"{h}h "
    if m:
        out += f"{m}m "
    return out + f"{s}s"


def _measure(font: ImageFont.FreeTypeFont, text: str) -> int:
    """Rendered pixel width of ``text``."""
    return font.getbbox(text)[2]


def _wrap_line(line: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    """按像素宽度把一行拆成多行；单字符超宽时也保留为单字符行避免死循环。"""
    if not line:
        return [""]
    if _measure(font, line) <= max_width:
        return [line]

    chunks: list[str] = []
    pos = 0
    n = len(line)
    while pos < n:
        best = pos
        end = best + 1
        while end <= n:
            if _measure(font, line[pos:end]) > max_width:
                break
            best = end
            end += 1
        if best == pos:
            best = pos + 1  # 单字符超宽，强制推进避免死循环
        chunks.append(line[pos:best])
        pos = best
    return chunks


def _wrap_lines(
    lines: list[str],
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> list[str]:
    """对一组行做按像素宽度的换行，返回扁平行列表。"""
    out: list[str] = []
    for line in lines:
        out.extend(_wrap_line(line, font, max_width))
    return out


def _build_text_message(server, host: str, port: int) -> str:
    """Plain-text server description (no image)."""
    vac = "启用" if server.vac_enabled else "禁用"
    msg = (
        f"-{server.server_name}-\n"
        f"游戏: {server.folder}\n"
        f"地图: {server.map_name}\n"
        f"人数: {server.player_count} / {server.max_players}"
    )
    if server.ping is not None:
        msg += f"\n延迟: {server.ping * 1000:.0f} ms\nVAC : {vac}\n"
    if config.l4_show_ip:
        msg += f"\nconnect {host}:{port}"
    return msg


def _write(d, x, y, text, size, color=INK, *, anchor="lm", bold=False):
    d.text(
        (x, y),
        str(text),
        font=theme_font(size),
        fill=color,
        anchor=anchor,
        stroke_width=int(bold),
    )


def _encode(image: Image.Image, fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    image.save(buf, format=fmt, quality=config.l4_jpeg_quality, subsampling=0)
    return buf.getvalue()


def _ping(server) -> str:
    latency = getattr(server, "ping", None)
    return f"{latency * 1000:.0f} ms" if latency is not None else "未测得"


def _render_server_image(server, players, address: str | None) -> bytes:
    name_lines = _wrap_line(" ".join(server.server_name.split()), theme_font(36), 870)
    map_lines = _wrap_line(" ".join(server.map_name.split()), theme_font(29), 875)
    connect_lines = _wrap_line(address, theme_font(31), 904) if address else []
    top = 264
    metrics = top + 48 * len(name_lines) + 41 * len(map_lines) + 54
    table = metrics + 149
    bottom = table + 78 + max(len(players), 1) * 70 + 24
    h = bottom + (46 + len(connect_lines) * 44 if connect_lines else 0)
    img = Image.new("RGB", (WIDTH, h), PAPER)
    d = ImageDraw.Draw(img)
    vac = "已启用" if getattr(server, "vac_enabled", False) else "未启用"
    access = "需要密码" if getattr(server, "password_protected", False) else "公开"
    header(d, "服务器详情", f"{server.folder}     /     {access}     /     VAC {vac}")
    d.rounded_rectangle((32, top, 968, metrics - 15), radius=16, fill="white")
    y = top + 43
    for line in name_lines:
        _write(d, 60, y, line, 36, bold=True)
        y += 48
    for line in map_lines:
        _write(d, 60, y, line, 29, TEAL)
        y += 41
    count, cap = server.player_count, server.max_players
    _, label, color = status(count, cap)
    for i, (key, value, fill) in enumerate(
        [
            ("在线人数", f"{count} / {cap}", TEAL),
            ("服务器状态", label, color),
            ("查询延迟", _ping(server), INK),
        ],
    ):
        x = 32 + i * 318
        d.rounded_rectangle(
            (x, metrics, x + 300, metrics + 130),
            radius=16,
            fill="white",
        )
        _write(d, x + 150, metrics + 36, key, 26, "#506573", anchor="mm")
        _write(
            d,
            x + 150,
            metrics + 88,
            fit(value, 39, 275),
            39,
            fill,
            anchor="mm",
            bold=True,
        )
    d.rounded_rectangle((51, metrics + 115, 313, metrics + 122), 3, fill="#DCE8E4")
    if count and cap:
        d.rounded_rectangle(
            (
                51,
                metrics + 115,
                51 + max(7, int(262 * min(count / cap, 1))),
                metrics + 122,
            ),
            3,
            fill=color,
        )
    d.rounded_rectangle((32, table, 968, bottom - 24), radius=16, fill="white")
    d.rounded_rectangle((51, metrics + 115, 313, metrics + 122), 3, fill="#DCE8E4")
    if count and cap:
        d.rounded_rectangle(
            (
                51,
                metrics + 115,
                51 + max(7, int(262 * min(count / cap, 1))),
                metrics + 122,
            ),
            3,
            fill=color,
        )
    d.rounded_rectangle((32, table, 968, table + 70), radius=16, fill="#D6E5DE")
    d.rectangle((32, table + 36, 968, table + 70), fill="#D6E5DE")
    for x, text, anchor in [
        (60, f"玩家名单 · {len(players)}", "lm"),
        (618, "得分", "rm"),
        (924, "在线时长", "rm"),
    ]:
        _write(d, x, table + 35, text, 30, TEAL, anchor=anchor, bold=True)
    y = table + 105
    if not players:
        _write(d, 60, y, "暂未收到玩家名单" if count else "当前没有玩家", 30, "#506573")
    for i, player in enumerate(players):
        if i:
            d.line((56, y - 35, 940, y - 35), fill="#E3EBE8", width=2)
        d.rounded_rectangle((55, y - 21, 104, y + 21), 8, fill="#D6E5DE")
        _write(d, 80, y, f"{i + 1:02}", 21, TEAL, anchor="mm", bold=True)
        _write(d, 120, y, fit(player.name, 30, 359) or "匿名玩家", 30, bold=True)
        _write(d, 618, y, fit(player.score, 31, 122), 31, TEAL, anchor="rm", bold=True)
        _write(
            d,
            924,
            y,
            fit(_format_dur(player.duration), 29, 270),
            29,
            TEAL,
            anchor="rm",
            bold=True,
        )
        y += 70
    if connect_lines:
        d.rectangle((0, bottom, WIDTH, h), fill=INK)
        for i, line in enumerate(connect_lines):
            _write(d, 48, bottom + 45 + 44 * i, line, 31, AMBER, bold=True)
    return _encode(img)


def _compact_cell(d, item: dict, x: int, y: int) -> None:
    srv = item["server"]
    count, cap = srv.player_count, srv.max_players
    state, label, color = status(count, cap)
    bg = {"full": "#FCE8D9", "open": "#D9F0E7"}.get(state, "#E7EBED")
    d.rounded_rectangle((x, y, x + 472, y + 70), 10, fill="white")
    d.rounded_rectangle((x + 5, y + 5, x + 91, y + 65), 8, fill=bg)
    tag = f"{item['command']}{item['id_']}"
    if fit(tag, 24, 81) != tag:
        tag = f"#{item['id_']}"
    _write(d, x + 48, y + 35, tag, 24, color, anchor="mm", bold=True)
    name = item.get("name") or srv.server_name
    _write(d, x + 103, y + 19, fit(name, 22, 258), 22, bold=True)
    _write(d, x + 103, y + 51, fit(srv.map_name, 19, 175), 19, "#506573")
    _write(d, x + 361, y + 51, fit(_ping(srv), 17, 80), 17, "#506573", anchor="rm")
    _write(d, x + 418, y + 19, f"{count}/{cap}", 24, color, anchor="mm", bold=True)
    _write(d, x + 418, y + 50, label, 19, color, anchor="mm")


def render_simple_list(
    title: str,
    hint: str,
    servers: list[dict],
    offline_ids: list[str],
    caption: tuple[str, str] | None = None,
    *,
    compact: bool = False,
) -> bytes:
    """Compact fallback for large groups without player details."""
    offline = (
        _wrap_line("   ".join(offline_ids), theme_font(26), 865) if offline_ids else []
    )
    height = 78 * ((len(servers) + 1) // 2) if compact else 119 * len(servers)
    bottom = 324 + height + (90 + 40 * len(offline) if offline else 0)
    img = Image.new("RGB", (WIDTH, bottom + 84), PAPER)
    d = ImageDraw.Draw(img)
    header(d, *(caption or ("服务器列表", title)))
    d.rectangle((0, 238, WIDTH, 308), fill="#D6E5DE")
    capacity = sum(s["server"].max_players for s in servers)
    total = sum(s["server"].player_count for s in servers)
    full = sum(s["server"].player_count >= s["server"].max_players for s in servers)
    _write(
        d,
        500,
        273,
        f"本页在线 {len(servers)} 台     /     玩家 {total}/{capacity} 人     /     满员 {full} 台",
        28,
        TEAL,
        anchor="mm",
        bold=True,
    )
    y = 324
    for index, item in enumerate(servers):
        if compact:
            _compact_cell(d, item, 20 + 488 * (index % 2), 324 + 78 * (index // 2))
            continue
        srv = item["server"]
        count, cap = srv.player_count, srv.max_players
        _, label, color = status(count, cap)
        d.rounded_rectangle((28, y, 972, y + 105), radius=14, fill="white")
        d.rounded_rectangle((43, y + 12, 189, y + 93), radius=10, fill="#E4F1EB")
        tag = f"{item['command']}{item['id_']}"
        _write(
            d,
            116,
            y + 52,
            tag if fit(tag, 30, 137) == tag else f"#{item['id_']}",
            30,
            TEAL,
            anchor="mm",
            bold=True,
        )
        _write(
            d,
            212,
            y + 32,
            fit(item.get("name") or srv.server_name, 30, 558),
            30,
            bold=True,
        )
        meta = f"{fit(srv.map_name, 24, 347)}    /    {_ping(srv)}"
        _write(d, 212, y + 75, meta, 24, "#506573")
        _write(d, 867, y + 26, label, 23, color, anchor="mm", bold=True)
        _write(d, 867, y + 65, f"{count} / {cap}", 30, anchor="mm", bold=True)
        d.rectangle((790, y + 90, 944, y + 95), fill="#DAE5E3")
        if count and cap:
            d.rectangle(
                (790, y + 90, 790 + int(154 * min(count / cap, 1)), y + 95),
                fill=color,
            )
        y += 119
    y = 324 + height
    if offline:
        d.rounded_rectangle((28, y, 972, bottom - 16), radius=14, fill="#FFEED9")
        _write(
            d,
            58,
            y + 35,
            f"无响应 · {len(offline_ids)} 台",
            28,
            "#843C22",
            bold=True,
        )
        for i, line in enumerate(offline):
            _write(d, 58, y + 78 + i * 40, line, 26, "#543E37")
    d.rectangle((0, bottom, WIDTH, bottom + 84), fill=INK)
    _write(
        d,
        43,
        bottom + 42,
        fit(hint or "发送组名和编号，查看单服详情", 28, 910),
        28,
        AMBER,
    )
    return _encode(img, "JPEG")


TEXT_CARD_WIDTH = 900


def render_text_card(title: str, lines: list[str]) -> bytes:
    """纯 PIL 画「标题 + 多行文字」的 JPEG，不依赖浏览器。

    保留兼容的通用文字卡接口，服组降级出图使用 render_simple_list。
    超宽的行按像素宽度自动换行。
    """
    font = _load_font(FONT_SIZE)
    title_font = _load_font(FONT_SIZE + 4)
    text_max_w = TEXT_CARD_WIDTH - 2 * MARGIN
    title_lines = _wrap_line(title, title_font, text_max_w)
    body_lines = _wrap_lines(lines, font, text_max_w)
    title_h = FONT_SIZE + 4 + LINE_SPACING
    line_h = FONT_SIZE + LINE_SPACING

    img_h = MARGIN * 3 + title_h * len(title_lines) + line_h * len(body_lines)
    img = _resolve_card_background(TEXT_CARD_WIDTH, img_h)
    draw = ImageDraw.Draw(img)
    y = MARGIN
    for line in title_lines:
        draw.text((MARGIN, y), line, font=title_font, fill=(255, 255, 255))
        y += title_h
    y += MARGIN
    for line in body_lines:
        draw.text((MARGIN, y), line, font=font, fill=(235, 240, 245))
        y += line_h

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


async def render_server_card(
    server,
    players: list[Player],
    host: str,
    port: int,
    *,
    is_img: bool,
    draw_address: bool = True,
) -> str | bytes:
    """Render single-server output. Returns bytes for image mode or str otherwise."""
    if not is_img:
        return _build_text_message(server, host, port)
    address = f"connect {host}:{port}" if draw_address and config.l4_show_ip else None
    return await asyncio.to_thread(_render_server_image, server, players, address)
