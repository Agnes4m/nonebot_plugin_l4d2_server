"""Server query service: A2S queries, single-server output, group summaries."""

from __future__ import annotations

import asyncio
import time
from copy import deepcopy
from typing import AsyncIterator, List, Optional, Tuple, cast

from nonebot.log import logger

from ..api import L4API, AllServer, OutServer
from ..config import config
from ..http_helpers import split_maohao
from ..messages import Sm as MsgSm
from ..messages import split_message
from ..registry import registry
from ..render import render_server_card, render_server_list
from ..render.server_card import render_simple_list
from . import blocklist
from .maps import map_label
from .query_text import (
    _calc_stats,
    _format_summary,
    _server_line,
    display_name,
    text_page,
)

_snapshots: dict[str, tuple[float, tuple, list]] = {}


def clear_snapshots() -> None:
    _snapshots.clear()


async def warm_groups() -> None:
    for name in dict.fromkeys(config.l4_warm_groups):
        if name in registry.group_names:
            try:
                await query_group_servers(name, want_players=False)
            except Exception as exc:
                logger.warning(f"[l4] 预热 {name} 失败 {exc!r}")


async def query_group_servers(
    group_name: str,
    *,
    want_players: bool = True,
) -> List[OutServer]:
    """Query A2S info for every server in ``group_name``.

    服务器名命中 ``l4_block_keywords`` 的整台去掉，玩家名命中的只去掉该玩家；
    敏感词库命中的词在显示名 / 玩家名里替换成 ``*``。
    """
    servers = registry.get(group_name)
    if not servers:
        return []

    ip_list: List[Tuple[str, int]] = [(s["host"], int(s["port"])) for s in servers]
    # 整组查询用快扫：两轮短超时 + 离线负缓存，避免几台死服拖满整个超时。
    results = await L4API.a2s_info_batch(ip_list, probe=True, want_players=want_players)

    # Pad missing entries with empty SourceInfo for stable indexing.
    out: List[OutServer] = []
    for (server, players), srv in zip(results, servers):
        server.map_name = map_label(server.map_name)
        name = display_name(server.server_name)
        # 不在线的服名字是占位的「服务器无响应」，不参与屏蔽 / 打码，照常进不在线列表
        if server.max_players != 0:
            if blocklist.is_blocked(server.server_name):
                continue
            name = blocklist.mask(name)
        out.append(
            cast(
                OutServer,
                {
                    "server": server,
                    "player": blocklist.visible_players(players),
                    "host": srv["host"],
                    "port": srv["port"],
                    "command": group_name,
                    "id_": srv["id"],
                    "name": name,
                },
            ),
        )
    return out


async def scan_groups(names: list[str], *, want_players: bool):
    # Bound group fan-out as well as the per-endpoint A2S semaphore.
    for start in range(0, len(names), 4):
        batch = names[start : start + 4]
        results = await asyncio.gather(
            *(query_group_servers(g, want_players=want_players) for g in batch),
            return_exceptions=True,
        )
        for group, servers in zip(batch, results):
            if isinstance(servers, Exception):
                logger.warning(f"{group} 查询失败: {servers}")
                yield group, None
            elif isinstance(servers, BaseException):
                raise servers
            else:
                yield group, servers


async def find_players(
    name: str,
    group: str | None,
    page: int,
    *,
    plain: bool,
) -> str | bytes:
    names = list(registry.group_names) if group is None else [group]
    hits = []
    missing = 0
    failures = 0
    async for tag, servers in scan_groups(names, want_players=True):
        if servers is None:
            failures += 1
            continue
        for item in servers:
            if not item["server"].max_players:
                missing += 1
                continue
            matches = [
                p.name for p in item["player"] if name.casefold() in p.name.casefold()
            ]
            if matches:
                hits.append(
                    (
                        item,
                        f"{tag}{item['id_']} · {item['name']} · {', '.join(matches)}",
                    ),
                )
    if len(hits) == 1 and page == 1 and not plain and not missing and not failures:
        item = hits[0][0]
        return await get_ip_server(f"{item['host']}:{item['port']}")
    title = f"匹配 {len(hits)} 台 · 无响应 {missing} 台 · 查询失败 {failures} 组"
    return text_page(
        [line for _, line in hits] or ["未找到匹配玩家"],
        page,
        config.l4_text_page_size,
        title,
    )


async def get_all_server_detail(page: int = 1) -> str:
    """Aggregated summary across every loaded group."""
    items: List[AllServer] = []
    failures = []
    async for group, servers in scan_groups(
        list(registry.group_names),
        want_players=False,
    ):
        if servers is None:
            failures.append(f"{group} | 查询失败")
            continue
        if not servers:
            continue
        active, total, active_p, max_p = _calc_stats(servers)
        items.append(
            cast(
                AllServer,
                {
                    "command": group,
                    "active_server": active,
                    "max_server": total,
                    "active_player": active_p,
                    "max_player": max_p,
                },
            ),
        )
    lines = _format_summary(items).splitlines() + failures
    missing = sum(s["max_server"] - s["active_server"] for s in items)
    return text_page(
        lines or ["暂无服务器组"],
        page,
        config.l4_text_page_size,
        f"全服 {len(lines)} 组 · 无响应 {missing} 台",
    )


async def get_server_detail(
    command: str,
    server_id: str,
    *,
    is_img: bool = True,
) -> str | bytes | None:
    """Render a single server of ``command`` group; ``None`` = 组或 id 不存在。"""
    msg, _ = await numbered_reply(command, server_id, is_img=is_img)
    return msg


async def numbered_reply(
    command: str,
    server_id: str,
    *,
    is_img: bool,
) -> tuple[bytes | str | None, str | None]:
    """同一次解析同时用于查服和复制地址，避免刷新组后编号变化。"""
    endpoint = find_endpoint(command, server_id)
    if endpoint is None:
        return None, None
    host, port = endpoint
    msg = await _render_single(host, port, is_img, draw_address=False)
    if isinstance(msg, bytes) and config.l4_connect and config.l4_show_ip:
        return msg, f"connect {host}:{port}"
    return msg, None


def recommend(rows):
    """Pick up to three unlocked rooms, preferring distinct maps."""

    def rank(row):
        srv = row["server"]
        latency = srv.ping if srv.ping is not None else 0.5
        return abs(srv.player_count / srv.max_players - 0.65) + min(latency, 1)

    ranked = sorted((r for r in rows if not r["server"].password_protected), key=rank)
    selected, repeats, seen = [], [], set()
    for row in ranked:
        name = row["server"].map_name
        (repeats if name in seen else selected).append(row)
        seen.add(name)
    return (selected + repeats)[:3]


GROUP_MODES = {"空": "空服", "缺": "有人且未满", "推荐": "推荐加入"}


async def iter_group_output(
    command: str,
    *,
    is_img: bool = True,
    show_all: bool = False,
    mode: str = "",
) -> AsyncIterator[bytes | str]:
    """组查询输出，逐条产出（一页一张图 / 一段一条文字），调用方逐条发送。

    - 默认（``云``）只列有人的服务器；``show_all``（``云全``）列出全部在线服，
      并在最后一页附上不在线列表。
    - 图片：超出普通页容量时可改为双栏总览，超过总览容量再均匀分页。
    - 某页出图失败后，这一页和本次查询后面的页都改用纯 PIL
      简易图，不再每页各等一次超时。
    - 文字（``l4_image`` 关闭）：每台一行，按消息长度切成多条。

    组不存在或为空时什么都不产出；默认模式下一台有人的都没有时只产出一句提示。
    """
    t_total = time.perf_counter()
    group = registry.get(command) or []
    detail = (
        is_img
        and not config.l4_simple_list
        and len(group) <= config.l4_list_player_limit
    )
    out_servers = await query_group_servers(command, want_players=detail)
    if not out_servers:
        return
    a2s_ms = (time.perf_counter() - t_total) * 1000

    now = time.monotonic()
    stamp = ""
    signature = tuple((s["id"], s["host"], s["port"]) for s in group)
    previous = _snapshots.get(command)
    live = sum(bool(s["server"].max_players) for s in out_servers)
    logger.info(
        f"[l4] {command} a2s_ms={a2s_ms:.0f} online={live}/{len(out_servers)} detail={int(detail)}",
    )
    if signature and not live and not config.l4_stale_ttl:
        yield f"{command} 本次未收到服务器响应，请稍后再试"
        return
    if signature and config.l4_stale_ttl:
        if live:
            _snapshots[command] = (now, signature, deepcopy(out_servers))
        elif (
            previous
            and previous[1] == signature
            and now - previous[0] <= config.l4_stale_ttl
        ):
            out_servers = deepcopy(previous[2])
            stamp = f"【查询无响应 · {int(now - previous[0])} 秒前的列表】"
        else:
            _snapshots.pop(command, None)
            yield f"{command} 本次未收到服务器响应，请稍后再试"
            return

    # A2S 失败时 ``server.max_players == 0`` 作 sentinel：在线画卡片，离线写文字区。
    online = [s for s in out_servers if s["server"].max_players != 0]
    active = [s for s in online if s["server"].player_count > 0]
    offline_ids = [
        f"{s['command']}{s['id_']}" for s in out_servers if s["server"].max_players == 0
    ]
    counts = f"{stamp}在线 {len(online)}/{len(out_servers)} 台"
    active.sort(key=lambda r: r["server"].player_count >= r["server"].max_players)
    cards = online if show_all else active
    if mode in GROUP_MODES:
        if mode == "空":
            cards = [r for r in online if not r["server"].player_count]
        else:
            cards = [
                r for r in active if r["server"].player_count < r["server"].max_players
            ]
        if mode == "推荐":
            if stamp:
                yield f"{command} 暂无实时数据，稍后再试"
                return
            cards = recommend(cards)
        if not cards:
            yield f"{command} 暂无符合「{GROUP_MODES[mode]}」的服务器（{counts}）"
            return
        heading = f"{command} · {GROUP_MODES[mode]} {len(cards)} 台 ({counts})"
        hint = f"发送「{command}{cards[0]['id_']}」查看玩家和时长"
    elif show_all:
        heading = f"已加载服务器 {command} ({counts})"
        hint = ""
    elif active:
        heading = f"{command} 有人的服务器 {len(active)} 台 ({counts})"
        hint = f"只显示有人的服务器，发送「{command}全」查看全部"
    else:
        yield f"{command} 现在没有有人的服务器（{counts}），发送「{command}全」查看全部"
        return

    if not is_img:
        logger.info(
            f"[l4] {command} 组查询：{len(out_servers)} 服 / "
            f"A2S {a2s_ms:.0f}ms（仅文字模式）",
        )
        listed = out_servers if show_all else cards
        lines = [heading, *([hint] if hint else []), *map(_server_line, listed)]
        for chunk in split_message(lines):
            yield chunk
        return

    # 按服务器数硬阈值跳走图片（光 server 可设 ``L4_IMAGE_MAX_SERVERS``
    # 避免一次渲染太多卡片）。超过阈值时直接发简短提示，不出文字汇总——
    # 用户场景就是看图，文字堆没意义。
    max_servers = int(config.l4_image_max_servers)
    if max_servers > 0 and len(cards) > max_servers:
        logger.info(
            f"[l4] {command} 组查询：要画 {len(cards)} 服 > "
            f"l4_image_max_servers={max_servers}，跳过图片",
        )
        yield (
            f"⚠️ 组「{command}」要显示的服务器 {len(cards)} 台超过 "
            f"l4_image_max_servers={max_servers}，跳过图片。"
            f"如需查看请用 {command}<序号> 查单台。"
        )
        return

    size = int(config.l4_image_page_size)
    compact = bool(config.l4_compact_page_size and len(cards) > size)
    if compact:
        limit = config.l4_compact_page_size
        page_count = (len(cards) + limit - 1) // limit
        size = (len(cards) + page_count - 1) // page_count
        hint = f"发送「{command}{cards[0]['id_']}」查看玩家和时长"
        if not show_all:
            hint += f"    /    「{command}全」查看全部"
    pages = [cards[i : i + size] for i in range(0, len(cards), size)] or [[]]
    use_browser = not compact and not config.l4_simple_list
    for no, chunk in enumerate(pages, start=1):
        t_page = time.perf_counter()
        title = heading + (f" · 第 {no}/{len(pages)} 页" if len(pages) > 1 else "")
        page_label = f"   /   第 {no}/{len(pages)} 页" if len(pages) > 1 else ""
        caption = (
            f"{command} · 全部服务器"
            if show_all
            else f"{command} · {GROUP_MODES.get(mode, '有人游玩')}",
            f"{counts}   /   有人 {len(active)} 台{page_label}",
        )
        page_offline = offline_ids if show_all and no == len(pages) else []
        pic = None
        if use_browser:
            pic = await render_server_list(
                chunk,
                heading=title,
                caption=caption,
                hint=hint,
                offline_ids=page_offline,
            )
            if pic is None:
                use_browser = False
                logger.warning(f"[l4] {command} 第 {no} 页浏览器出图失败，改用简易图")
        if pic is None:
            pic = await asyncio.to_thread(
                render_simple_list,
                title,
                hint,
                chunk,
                page_offline,
                caption,
                compact=compact,
            )
        logger.info(
            f"[l4] {command} 组查询 第 {no}/{len(pages)} 页：{len(chunk)} 服 | "
            f"render_ms={(time.perf_counter() - t_page) * 1000:.0f} bytes={len(pic)} simple={int(not use_browser)}",
        )
        yield pic
    logger.info(
        f"[l4] {command} 组查询{'（全部）' if show_all else ''}：{len(out_servers)} 服 / "
        f"在线 {len(online)} / 有人 {len(active)} / 不在线 {len(offline_ids)} / "
        f"{len(pages)} 页 | "
        f"A2S {a2s_ms:.0f}ms，总计 {(time.perf_counter() - t_total) * 1000:.0f}ms",
    )


async def _render_single(
    host: str,
    port: int,
    is_img: bool,
    *,
    draw_address: bool = True,
) -> bytes | str:
    info = await L4API.a2s_info_batch([(host, port)])
    if not info:
        return MsgSm.server_outtime
    if info[0][0].max_players == 0:
        reason = getattr(info[0][0], "query_error", MsgSm.server_outtime)
        snapshot = L4API.health.snapshots.get((host, port))
        if snapshot and config.l4_stale_ttl:
            timestamp, name, map_name, count, cap = snapshot
            age = time.monotonic() - timestamp
            if age <= config.l4_stale_ttl and not blocklist.is_blocked(name):
                return (
                    f"{reason}\n【{int(age)} 秒前的快照，非实时】"
                    f"{blocklist.mask(name)} · {map_label(map_name)} · {count}/{cap}"
                )
        return reason
    server, players = info[0]
    if blocklist.is_blocked(server.server_name):
        return MsgSm.server_blocked
    # A2S 结果是独立拷贝（缓存里另存一份），可以直接改名字打码
    server.map_name = map_label(server.map_name)
    server.server_name = blocklist.mask(server.server_name)
    return await render_server_card(
        server,
        blocklist.visible_players(players),
        host,
        port,
        is_img=is_img,
        draw_address=draw_address,
    )


def _find_endpoint(servers: list[dict], server_id: str) -> Optional[Tuple[str, int]]:
    for server in servers:
        if str(server_id) == str(server.get("id")):
            return server["host"], int(server["port"])
    return None


def find_endpoint(command: str, server_id: str) -> Optional[Tuple[str, int]]:
    """Look up ``(host, port)`` for a specific server id in ``command`` group.

    返回 ``None`` 表示该组不存在或组里没有匹配 ``server_id`` 的服务器。
    """
    servers = registry.get(command)
    if not servers:
        return None
    return _find_endpoint(servers, server_id)


async def get_ip_server(ip: str) -> bytes | str:
    """Render a server by raw ``host:port``."""
    host, port = split_maohao(ip)
    if not host or not 0 < port <= 65535:
        return "地址格式错误，请使用 connect 主机:端口"
    return await _render_single(host, port, config.l4_image)
