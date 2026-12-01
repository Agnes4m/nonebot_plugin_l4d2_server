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
import hashlib
import time
from typing import Optional

from a2s.players import Player
from jinja2 import Environment, FileSystemLoader
from nonebot.log import logger
from nonebot_plugin_htmlkit import html_to_pic

from ..config import config
from ..consts import RENDER_BACKGROUNDS_PATH, RENDER_TEMPLATES_PATH
from .background import pick_random_user_background
from .engine import ENGINE_PLAYWRIGHT, render_with_playwright, resolve_engine
from .images import convert_duration

_template_env: Environment | None = None

# litehtml 在 C 层同步渲染且占住 GIL，并发出图只会互相拖慢。
# Chromium 后端本身可以并发，但两条后端共用这把锁，出图频率本就很低（一次查服
# 一页一张），保持串行更省内存，也能避免两种后端交替启动浏览器。
_render_lock = asyncio.Lock()

_screenshot_cache: dict[str, tuple[float, bytes]] = {}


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
    """背景图的 ``file://`` URI：``custom_backgrounds/`` 随机一张，空则用内置图。

    直接引用原文件，不复制进包目录——插件装在只读位置时复制会抛 PermissionError。
    """
    src = pick_random_user_background() or RENDER_BACKGROUNDS_PATH / "background.jpg"
    # 同 base_url：htmlkit 只认 ``file:// + 绝对路径``，``as_uri()`` 的三斜杠
    # 在 Windows 上会变成 ``/E:/...`` 读不到文件。
    return f"file://{src.as_posix()}" if src.is_file() else ""


async def _build_html(
    server_dict: list[dict],
    *,
    heading: str,
    hint: str,
    offline_ids: list[str],
) -> str:
    env = _get_env()
    template_name = "normal.html" if config.l4_style == "default" else "normal_old.html"
    template = env.get_template(template_name)

    return await template.render_async(
        servers=server_dict,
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
    for attempt in (1, 2):
        try:
            async with _render_lock:
                pic = await asyncio.wait_for(
                    _render_once(engine, content),
                    timeout=timeout,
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
    for server_info in server_dict:
        server = server_info["server"]
        server.player_count = server.player_count or 0
        server.max_players = server.max_players or 0
        if server_info.get("player"):
            sorted_players: list[Player] = sorted(
                server_info["player"],
                key=lambda p: p.score,
                reverse=True,
            )[: config.l4_players]
            # async 推导需先物化为列表，max() 不能直接消费 async 生成器
            durations = [
                len(str(await convert_duration(p.duration))) for p in sorted_players
            ]
            max_duration = max(durations) if durations else 1
            for p in sorted_players:
                dur = "{:^{}}".format(await convert_duration(p.duration), max_duration)
                p.name = f"{p.name} | {dur}"
            server_info["player"] = sorted_players
        else:
            server_info["player"] = []

    try:
        content = await _build_html(
            server_dict,
            heading=heading,
            hint=hint,
            offline_ids=list(offline_ids or []),
        )
    except Exception as exc:
        logger.warning(f"生成服务器列表 HTML 失败: {exc!r}")
        return None
    return await _screenshot(content)
