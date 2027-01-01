"""One-shot vacancy reminders. Only one bot process owns this directory."""

from __future__ import annotations

import json
import time
from copy import copy
from uuid import uuid4

from nonebot import get_bots
from nonebot.adapters.onebot.v11 import Message, MessageSegment
from nonebot.log import logger
from pydantic import BaseModel, Field

from ..api import L4API
from ..config import config
from ..registry import registry
from ..render.server_card import render_server_card
from ..store.transaction import atomic, encode
from . import blocklist
from .maps import map_label


class Wait(BaseModel):
    token: str = Field(default_factory=lambda: uuid4().hex)
    bot: str
    group: int
    user: int
    label: str
    host: str
    port: int
    seats: int = Field(ge=1, le=255)
    expires: int

    @property
    def endpoint(self) -> tuple[str, int]:
        return self.host, self.port

    @property
    def owner(self) -> tuple[str, int, int]:
        return self.bot, self.group, self.user


def _path():
    return config.data_dir / "subscriptions" / "slots.json"


def _save(items: list[Wait]):
    atomic(_path(), encode([it.model_dump() for it in items]))


def pending() -> list[Wait]:
    path = _path()
    if not path.exists():
        return []
    raw = json.loads(path.read_bytes())
    if not isinstance(raw, list):
        raise TypeError("等位数据格式错误")
    now = time.time()
    items = [Wait.model_validate(row) for row in raw]
    active = [it for it in items if it.expires > now]
    if len(active) != len(items):
        _save(active)
    return active


def subscribe(owner: tuple[str, int, int], label: str, seats: int) -> str:
    if not config.l4_wait_interval:
        return "空位提醒已关闭"
    if not 1 <= seats <= 255:
        return "空位数应为 1 到 255"
    for tag in sorted(registry.group_names, key=len, reverse=True):
        suffix = label[len(tag) :]
        if label.startswith(tag) and suffix.isdecimal() and len(suffix) <= 9:
            entry = registry.get_server(tag, suffix)
            if entry:
                break
    else:
        return "未找到服务器，请使用组名加编号，例如 l4等位 云1 2"
    label = f"{tag}{entry['id']}"
    items = pending()
    keep = [it for it in items if not (it.owner == owner and it.label == label)]
    if len(keep) >= config.l4_wait_max:
        return "等位名单已满，请稍后再试"
    bot, group, user = owner
    keep.append(
        Wait(
            bot=bot,
            group=group,
            user=user,
            label=label,
            host=entry["host"],
            port=entry["port"],
            seats=seats,
            expires=int(time.time()) + config.l4_wait_ttl,
        ),
    )
    _save(keep)
    verb = "已更新" if len(keep) == len(items) else "已登记"
    return f"{verb} {label}，有 {seats} 个空位时提醒你。每 {config.l4_wait_interval} 秒检查，{config.l4_wait_ttl // 60} 分钟内有效。"


def cancel(owner: tuple[str, int, int], label: str = "") -> int:
    items = pending()
    keep = [it for it in items if it.owner != owner or (label and it.label != label)]
    if len(items) != len(keep):
        _save(keep)
    return len(items) - len(keep)


async def _card(server, players, host, port):
    if not config.l4_image:
        return None
    try:
        masked = copy(server)
        if hasattr(masked, "map_name"):
            masked.map_name = map_label(masked.map_name)
        masked.server_name = blocklist.mask(server.server_name)
        data = await render_server_card(
            masked,
            blocklist.visible_players(players),
            host,
            port,
            is_img=True,
            draw_address=False,
        )
        return MessageSegment.image(data)
    except Exception as exc:
        logger.warning(f"[l4] 等位详情图失败，使用文字 {exc!r}")
        return None


async def check() -> None:
    bots = get_bots()
    items = [it for it in pending() if it.bot in bots]
    if not items:
        return
    addresses = list(dict.fromkeys(it.endpoint for it in items))
    results = await L4API.a2s_info_batch_ordered(addresses, want_players=False)
    for host, port, server, _ in results:
        free = server.max_players - server.player_count
        ready = [it for it in items if it.endpoint == (host, port) and it.seats <= free]
        if not ready or blocklist.is_blocked(server.server_name):
            continue
        card = None
        if config.l4_image:
            detail = await L4API.a2s_info_batch([(host, port)], want_players=True)
            if not detail:
                continue
            server, players = detail[0]
            free = server.max_players - server.player_count
            if free < min(it.seats for it in ready) or blocklist.is_blocked(
                server.server_name,
            ):
                continue
            card = await _card(server, players, host, port)
        targets = {(it.bot, it.group, it.label) for it in ready if it.seats <= free}
        eligible = {it.token for it in ready if it.seats <= free}
        for bot_id, group, label in targets:
            recipients = [
                row
                for row in pending()
                if row.token in eligible
                and (row.bot, row.group, row.label) == (bot_id, group, label)
            ]
            if not recipients:
                continue
            bot = bots[bot_id]
            msg = Message()
            for row in recipients:
                msg += MessageSegment.at(row.user)
            msg += MessageSegment.text(
                f" {label} 现有 {free} 个空位（{server.player_count}/{server.max_players}）",
            )
            if card:
                msg += card
            try:
                await bot.send_group_msg(group_id=group, message=msg)
            except Exception as exc:
                logger.warning(f"[l4] 等位提醒失败，下轮重试 {exc!r}")
                continue
            # Only acknowledge the exact registration that was sent.
            sent = {row.token for row in recipients}
            _save([row for row in pending() if row.token not in sent])
            if config.l4_show_ip and config.l4_connect:
                try:
                    await bot.send_group_msg(
                        group_id=group,
                        message=MessageSegment.text(f"connect {host}:{port}"),
                    )
                except Exception as exc:
                    logger.warning(f"[l4] 等位直连文字发送失败 {exc!r}")
