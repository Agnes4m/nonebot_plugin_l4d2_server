"""Pure formatting and aggregation for server lists."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import List, Optional, Tuple

from nonebot.log import logger

from ..api import AllServer, OutServer
from ..config import config


@lru_cache(maxsize=4)
def _name_prefix_re(pattern: str) -> Optional[re.Pattern[str]]:
    if not pattern:
        return None
    try:
        return re.compile(pattern)
    except re.error as exc:
        logger.warning(f"[l4] l4_name_strip_pattern 不是合法正则，已忽略: {exc}")
        return None


def display_name(server_name: str) -> str:
    """列表里显示的服务器名：去掉 ``l4_name_strip_pattern`` 匹配的前缀。

    默认把 ``Anne云服#57[普通药役][8特20秒]`` 显示成 ``[普通药役][8特20秒]``——
    卡片前面已经有 ``云57:``，前缀只会把模式 / 特感信息挤成省略号。
    去完为空时（名字只有前缀）保留原名。
    """
    pattern = _name_prefix_re(config.l4_name_strip_pattern)
    if pattern is None:
        return server_name
    return pattern.sub("", server_name, count=1).strip() or server_name


def _calc_stats(servers: List[OutServer]) -> Tuple[int, int, int, int]:
    active = [s for s in servers if s["server"].max_players != 0]
    return (
        len(active),
        len(servers),
        sum(s["server"].player_count for s in active),
        sum(s["server"].max_players for s in active),
    )


def _format_summary(items: List[AllServer]) -> str:
    return "\n".join(
        f"{s['command']} | 服务器{s['active_server']}/{s['max_server']} | "
        f"玩家{s['active_player']}/{s['max_player']} | 无响应{s['max_server'] - s['active_server']}"
        for s in items
    )


def text_page(lines: list[str], page: int, size: int, heading: str) -> str:
    count = max(1, (len(lines) + size - 1) // size)
    if not 1 <= page <= count:
        return f"页码超出范围，请输入 1～{count}"
    start = (page - 1) * size
    return "\n".join(
        [f"{heading} · 第 {page}/{count} 页", *lines[start : start + size]],
    )


def _server_line(s: OutServer) -> str:
    """一台服一行：编号 / 人数 / 地图放前面，名字最长、放最后。"""
    srv = s["server"]
    if srv.max_players == 0:
        return f"{s['command']}{s['id_']}  无响应"
    return (
        f"{s['command']}{s['id_']}  {srv.player_count}/{srv.max_players}  "
        f"{srv.map_name}  {s.get('name') or srv.server_name}"
    )
