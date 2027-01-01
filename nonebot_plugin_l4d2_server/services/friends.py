"""One-shot nickname alerts for the requesting OneBot group."""

from __future__ import annotations

import json
import time
from uuid import uuid4

from nonebot import get_bots
from nonebot.adapters.onebot.v11 import MessageSegment
from nonebot.log import logger
from pydantic import BaseModel, Field

from ..config import config
from ..registry import registry
from ..store.transaction import atomic, encode
from . import blocklist, server_query


class Alert(BaseModel):
    token: str = Field(default_factory=lambda: uuid4().hex)
    owner: tuple[str, int, int]
    tag: str
    name: str
    expires: int


def _path():
    return config.data_dir / "subscriptions" / "players.json"


def save(items):
    atomic(_path(), encode([item.model_dump(mode="json") for item in items]))


def pending():
    path = _path()
    if not path.exists():
        return []
    rows = json.loads(path.read_bytes())
    items = [Alert.model_validate(row) for row in rows if row["expires"] > time.time()]
    if len(items) != len(rows):
        save(items)
    return items


def manage(owner, args):
    action, *parts = args
    items = pending()
    mine = [it for it in items if it.owner == owner]
    if action == "--列表":
        return (
            "\n".join(f"{it.tag} · {blocklist.mask(it.name)}" for it in mine)
            or "本群没有你的找人提醒"
        )
    if action == "--取消" and not parts:
        save([it for it in items if it.owner != owner])
        return "已取消你在本群的找人提醒"
    if len(parts) < 2:
        return "用法：l4查找 --提醒 云 完整昵称，或将 --提醒 换成 --取消"
    tag, name = parts[0], " ".join(parts[1:])
    keep = [
        it
        for it in items
        if not (
            it.owner == owner
            and it.tag == tag
            and it.name.casefold() == name.casefold()
        )
    ]
    if action == "--取消":
        if len(items) == len(keep):
            return "没有匹配的找人提醒"
        save(keep)
        return "已取消找人提醒"
    if not config.l4_friend_interval:
        return "找人提醒已关闭"
    if (
        tag not in registry.group_names
        or not name.strip()
        or len(name) > 64
        or blocklist.is_blocked(name)
        or blocklist.mask(name) != name
    ):
        return "请检查组名和昵称"
    if len(keep) >= config.l4_wait_max or sum(it.owner == owner for it in keep) >= 5:
        return "找人提醒数量已达上限"
    keep.append(
        Alert(
            owner=owner,
            tag=tag,
            name=name,
            expires=int(time.time()) + config.l4_wait_ttl,
        ),
    )
    save(keep)
    return f"已登记，{config.l4_wait_ttl // 60} 分钟内首次在{tag}组发现同名玩家时在本群提醒一次"


async def check():
    bots = get_bots()
    items = [it for it in pending() if it.owner[0] in bots]
    tags = list(dict.fromkeys(it.tag for it in items))
    async for tag, rows in server_query.scan_groups(tags, want_players=True):
        if not rows:
            continue
        found = {}
        for row in rows:
            for player in row["player"]:
                found.setdefault(player.name.strip().casefold(), f"{tag}{row['id_']}")
        for item in items:
            label = found.get(item.name.casefold())
            if (
                not label
                or item.tag != tag
                or blocklist.is_blocked(item.name)
                or blocklist.mask(item.name) != item.name
            ):
                continue
            if not any(it.token == item.token for it in pending()):
                continue
            bot, group, user = item.owner
            msg = MessageSegment.at(user) + MessageSegment.text(
                f" 在「{label}」发现同名玩家 {item.name}，发送「{label}」查看详情",
            )
            try:
                await bots[bot].send_group_msg(group_id=group, message=msg)
            except Exception as exc:
                logger.warning(f"[l4] 找人提醒发送失败 {type(exc).__name__}")
                continue
            save([it for it in pending() if it.token != item.token])
