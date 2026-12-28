"""Server-list HTML rendering.

两种渲染后端，靠 ``L4_RENDER_ENGINE`` 选择：

- ``litehtml``（默认）：``nonebot-plugin-htmlkit``，纯本地 C 渲染，无浏览器依赖。
  在部分旧发行版上 litehtml 的 CSS 支持与当前版本不一致（状态胶囊丢失、
  地图名跑到右边、emoji 变成方块），排版不可控。
- ``playwright``：``nonebot-plugin-htmlrender`` + Chromium，排版与浏览器完全一致，
  代价是多 ~150MB 浏览器和每次出图 1-3s。
- ``auto``：装了 htmlrender + playwright 就用 playwright，否则退回 litehtml。

htmlrender 是**可选依赖**：这里用 try/except 导入，没装也不影响插件加载，
选到 playwright 时只是打一条 warning 并退回 litehtml。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import time
from copy import copy
from functools import lru_cache
from io import BytesIO
from typing import Optional

from a2s.players import Player
from jinja2 import Environment, FileSystemLoader
from nonebot.log import logger
from nonebot_plugin_htmlkit import html_to_pic
from PIL import Image, ImageDraw

from ..config import config
from ..consts import RENDER_TEMPLATES_PATH
from .background import pick_random_user_background
from .engine import ENGINE_PLAYWRIGHT, render_with_playwright, resolve_engine
from .images import convert_duration
from .theme import INK, WIDTH, fit, header, status

_template_env: Environment | None = None

# litehtml 在 C 层同步渲染且占住 GIL，并发出图只会互相拖慢。
# Chromium 后端本身可以并发，但两条后端共用这把锁，出图频率本就很低（一次查服
# 一页一张），保持串行更省内存，也能避免两种后端交替启动浏览器。
_render_lock = asyncio.Lock()

_screenshot_cache: dict[str, tuple[float, bytes]] = {}


def clear_render_cache() -> None:
    _screenshot_cache.clear()


def _clip(text: object, length: int = 22) -> str:
    """按字符数截断，尾部补 ``...``。

    不能只靠 CSS 的 ``text-overflow: ellipsis``：旧版 litehtml 不实现该属性，
    长服务器名会直接顶出卡片被硬切掉（旧 Linux 机器上的表现就是这个）。
    这里在 Python 侧先截断，任何渲染器下都不会溢出。
    """
    s = "" if text is None else str(text)
    if len(s) <= length:
        return s
    return s[: max(1, length - 3)] + "..."


def _get_env() -> Environment:
    global _template_env
    if _template_env is None:
        _template_env = Environment(
            loader=FileSystemLoader(str(RENDER_TEMPLATES_PATH)),
            enable_async=True,
            autoescape=True,
        )
        _template_env.filters["clip"] = _clip
    return _template_env


def _background_uri() -> str:
    """背景图的 ``file://`` URI：``custom_backgrounds/`` 随机一张，空则用主题底色。

    直接引用原文件，不复制进包目录——插件装在只读位置时复制会抛 PermissionError。
    """
    src = pick_random_user_background()
    # 同 base_url：htmlkit 只认 ``file:// + 绝对路径``，``as_uri()`` 的三斜杠
    # 在 Windows 上会变成 ``/E:/...`` 读不到文件。
    return f"file://{src.as_posix()}" if src and src.is_file() else ""


@lru_cache(maxsize=12)
def _banner(title: str, heading: str) -> str:
    image = Image.new("RGB", (WIDTH, 238), INK)
    header(ImageDraw.Draw(image), title, heading)
    buf = BytesIO()
    image.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _entry(item: dict) -> dict:
    srv = item["server"]
    count, cap = srv.player_count or 0, srv.max_players or 0
    state, label, _ = status(count, cap)
    ping = getattr(srv, "ping", None)
    name = item.get("name") or srv.server_name
    tag = str(item["command"]) + str(item["id_"])
    return dict(
        item,
        tag=tag,
        short_tag=tag if fit(tag, 30, 132) == tag else f"#{item['id_']}",
        short_name=fit(name, 30, 493),
        name=name,
        map_label=fit(srv.map_name, 23, 296),
        latency=f"{ping * 1000:.0f} ms" if ping is not None else "—",
        state=state,
        label=label,
    )


async def _build_html(
    server_dict: list[dict],
    *,
    heading: str,
    caption: tuple[str, str] | None = None,
    hint: str,
    offline_ids: list[str],
) -> str:
    env = _get_env()
    template_name = "normal.html" if config.l4_style == "default" else "normal_old.html"
    template = env.get_template(template_name)

    return await template.render_async(
        servers=[_entry(s) for s in server_dict]
        if config.l4_style == "default"
        else server_dict,
        banner=await asyncio.to_thread(_banner, *(caption or ("服务器列表", heading)))
        if config.l4_style == "default"
        else "",
        max_count=config.l4_players,
        bg_url=_background_uri(),
        heading=heading,
        hint=hint,
        offline_ids=offline_ids,
    )


async def _screenshot(content: str) -> Optional[bytes]:
    """按 ``L4_RENDER_ENGINE`` 选后端出图；超时直接放弃，其它异常重试一次。

    超时对两条后端都生效：Chromium 冷启动 + 缺系统库时可能卡很久，不能让它
    把整次查服拖死。
    """
    ttl = int(config.l4_render_cache_ttl)
    key = (
        hashlib.blake2b(content.encode("utf-8"), digest_size=16).hexdigest()
        if ttl > 0
        else None
    )
    if key:
        hit = _screenshot_cache.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]

    timeout = float(config.l4_render_timeout)
    engine = resolve_engine()

    async def render_locked():
        async with _render_lock:
            return await _render_once(engine, content)

    deadline = time.monotonic() + timeout
    for attempt in (1, 2):
        try:
            pic = await asyncio.wait_for(
                render_locked(),
                timeout=max(0, deadline - time.monotonic()),
            )
        except asyncio.TimeoutError:
            logger.warning(f"渲染服务器列表超时（>{timeout:g}s，后端 {engine}）")
            return None
        except Exception as exc:
            logger.warning(
                f"渲染服务器列表失败（第 {attempt} 次，后端 {engine}）: {exc!r}",
            )
            continue
        if pic:
            if key:
                if len(_screenshot_cache) > 16:
                    _screenshot_cache.clear()
                _screenshot_cache[key] = (time.monotonic() + ttl, pic)
            return pic
        logger.warning(f"渲染服务器列表返回空字节（第 {attempt} 次，后端 {engine}）")
    return None


async def _render_once(engine: str, content: str) -> Optional[bytes]:
    """按后端渲染一次。playwright 失败时当场回落到 litehtml。"""
    base_url = f"file://{RENDER_TEMPLATES_PATH.as_posix()}/"
    if engine == ENGINE_PLAYWRIGHT:
        try:
            return await render_with_playwright(
                content,
                base_url=base_url,
                image_format="jpeg",
                jpeg_quality=int(config.l4_jpeg_quality),
            )
        except Exception as exc:  # noqa: BLE001 - Chromium 起不来不该让查服挂掉
            logger.warning(
                f"playwright 出图失败，本次改用 litehtml（{exc!r}）。"
                "常见原因：未执行 playwright install chromium，"
                "或缺少 libnss3 / libatk / libgbm 等系统库",
            )
    return await html_to_pic(
        content,
        base_url=base_url,
        image_format="jpeg",
        jpeg_quality=int(config.l4_jpeg_quality),
        max_width=920,
        allow_refit=True,
    )


async def render_server_list(
    server_dict: list[dict],
    *,
    heading: str,
    caption: tuple[str, str] | None = None,
    hint: str = "",
    offline_ids: list[str] | None = None,
) -> Optional[bytes]:
    """Render one page of the server list as an HTML image (bytes).

    ``server_dict`` 应只包含本页要画卡片的在线条目；调用方负责过滤和分页。
    卡片上的服务器名取条目的 ``name``（缺省用 A2S 原名）。``heading`` /
    ``hint`` 是标题和标题下的小字提示。``offline_ids`` 在图片底部以文字区块
    展示（见 ``templates/normal.html``），分页时只传给最后一页。
    失败 / 超时返回 ``None``，由调用方兜底。
    """
    server_dict = [dict(entry) for entry in server_dict]
    for server_info in server_dict:
        server = server_info["server"] = copy(server_info["server"])
        server.player_count = server.player_count or 0
        server.max_players = server.max_players or 0
        if server_info.get("player"):
            sorted_players: list[Player] = sorted(
                server_info["player"],
                key=lambda p: p.score,
                reverse=True,
            )[: config.l4_players]
            display = []
            for player in sorted_players:
                dur = await convert_duration(player.duration)
                row = copy(player)
                nickname = (
                    fit(row.name, 22, 207) if config.l4_style == "default" else row.name
                )
                row.name = f"{nickname}  /  {dur}"
                display.append(row)
            server_info["player"] = display
        else:
            server_info["player"] = []

    try:
        content = await _build_html(
            server_dict,
            heading=heading,
            caption=caption,
            hint=hint,
            offline_ids=list(offline_ids or []),
        )
    except Exception as exc:
        logger.warning(f"生成服务器列表 HTML 失败: {exc!r}")
        return None
    return await _screenshot(content)
