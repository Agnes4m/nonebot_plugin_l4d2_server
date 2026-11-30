"""服务器恢复提醒（watch）。

用户在群里查一台**离线**的服务器之后，把它加进观察名单；后台任务按
``l4_watch_interval`` 周期复查，一旦它恢复在线就回群里 @ 当时发指令的人。

设计要点：

- 只在「用户查了单体服务器、并且这台服当时是离线的」时才登记。用户主动
  关心过才通知，不做全服订阅（那是 ``favorite`` 的职责）。
- 用**非 probe** 的 ``a2s_info_batch``：probe 走 ``_probe_sem``，会和用户的
  整组查询抢并发槽位（实测把 ``/云`` 从 2.2 秒拖到 8.4 秒）。
- 到期自动丢弃（``l4_watch_ttl``），避免一台永久死服被 @ 半年。
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import aiofiles
import ujson as json
from nonebot import get_bot
from nonebot.log import logger

from ..config import config
from ..consts import WATCH_FILENAME

WATCH_JOB_ID = "l4_watch_check"

# 同一进程内的写锁，避免 scheduler 和用户命令同时改文件
_write_lock = asyncio.Lock()


def _watch_path() -> Path:
    return config.data_dir / WATCH_FILENAME


async def _load() -> list[dict[str, Any]]:
    p = _watch_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.is_file():
        return []
    async with aiofiles.open(p, "r", encoding="utf-8") as f:
        text = await f.read()
    try:
        data = json.loads(text or "[]")
        return data if isinstance(data, list) else []
    except Exception as exc:
        logger.warning(f"[l4] 解析 {WATCH_FILENAME} 失败: {exc}")
        return []


async def _save(items: list[dict[str, Any]]) -> None:
    p = _watch_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    async with aiofiles.open(p, "w", encoding="utf-8") as f:
        await f.write(json.dumps(items, ensure_ascii=False, indent=4) + "\n")


def _key(host: str, port: int) -> str:
    return f"{host}:{port}"


def _prune(items: list[dict[str, Any]], ttl: int) -> list[dict[str, Any]]:
    """丢掉过期的观察项。``ttl<=0`` 表示不限制。"""
    if ttl <= 0:
        return items
    cutoff = int(time.time()) - ttl
    return [it for it in items if int(it.get("created_at", 0)) >= cutoff]


async def add_watch(
    *,
    host: str,
    port: int,
    target_group_id: int,
    user_id: int,
    label: str,
) -> bool:
    """登记「等这台服恢复」。同一 (服, 群, 用户) 只保留一条，返回是否新登。"""
    if not host or port <= 0:
        return False
    ttl = int(config.l4_watch_ttl)
    max_items = int(config.l4_watch_max)
    async with _write_lock:
        items = _prune(await _load(), ttl)
        key = _key(host, port)
        for it in items:
            if (
                _key(str(it.get("host")), int(it.get("port", 0))) == key
                and int(it.get("target_group_id", 0)) == int(target_group_id)
                and int(it.get("user_id", 0)) == int(user_id)
            ):
                # 已经登记过，刷新时间即可（用户又查了一次，说明还在关心）
                it["created_at"] = int(time.time())
                it["label"] = label
                await _save(items)
                return False
        if max_items > 0 and len(items) >= max_items:
            # 满了就丢最早的一条，避免无上限堆积
            items.sort(key=lambda it: int(it.get("created_at", 0)))
            items = items[1:]
        items.append(
            {
                "host": host,
                "port": int(port),
                "target_group_id": int(target_group_id),
                "user_id": int(user_id),
                "label": label,
                "created_at": int(time.time()),
            },
        )
        await _save(items)
        return True


async def remove_watch(
    host: str,
    port: int,
    *,
    target_group_id: int | None = None,
) -> int:
    """删掉某台服的观察项；``target_group_id`` 给了就只删那个群的。返回删除数。"""
    key = _key(host, port)
    async with _write_lock:
        items = await _load()
        kept = [
            it
            for it in items
            if not (
                _key(str(it.get("host")), int(it.get("port", 0))) == key
                and (
                    target_group_id is None
                    or int(it.get("target_group_id", 0)) == int(target_group_id)
                )
            )
        ]
        removed = len(items) - len(kept)
        if removed:
            await _save(kept)
        return removed


async def list_watches() -> list[dict[str, Any]]:
    return _prune(await _load(), int(config.l4_watch_ttl))


async def _resolve_bot(bot: Any) -> Any:
    if bot is not None:
        return bot
    try:
        return get_bot()
    except Exception:
        return None


async def _notify(bot: Any, item: dict[str, Any], server_name: str) -> None:
    """在目标群 @ 发起人，告诉他服恢复了。失败只记日志。"""
    gid = int(item.get("target_group_id", 0) or 0)
    uid = int(item.get("user_id", 0) or 0)
    if gid <= 0:
        return
    label = item.get("label") or _key(str(item.get("host")), int(item.get("port", 0)))
    text = f"{label} 已恢复在线"
    if server_name and server_name != "服务器无响应":
        text += f"（{server_name}）"
    try:
        from nonebot.adapters.onebot.v11 import Message, MessageSegment

        msg = Message()
        if uid > 0:
            msg += MessageSegment.at(uid)
            msg += MessageSegment.text(" ")
        msg += MessageSegment.text(text)
        await bot.send_group_msg(group_id=gid, message=msg)
    except Exception as exc:
        logger.error(f"[l4] 恢复提醒推送失败 group={gid}: {exc}")


async def run_watch_check(bot: Any | None = None) -> int:
    """复查观察名单，返回本轮推送条数。

    只查还在名单里的服；恢复的推完就删，离线且过期的也顺手清掉。
    """
    from ..api import L4API

    items = await list_watches()
    if not items:
        return 0

    bot = await _resolve_bot(bot)
    if bot is None:
        logger.debug("[l4] 恢复提醒：bot 还未连接，跳过本轮")
        return 0

    # 同一台服可能被多个群/多个人关注，按 host:port 去重后只查一次
    deduped: list[tuple[str, int]] = []
    seen: set[str] = set()
    for it in items:
        key = _key(str(it.get("host")), int(it.get("port", 0)))
        if key in seen:
            continue
        seen.add(key)
        deduped.append((str(it.get("host")), int(it.get("port", 0))))

    try:
        ordered = await L4API.a2s_info_batch_ordered(deduped, want_players=False)
    except Exception as exc:
        logger.warning(f"[l4] 恢复提醒批量查询失败: {exc}")
        return 0

    online: dict[str, str] = {}
    for host, port, server, _players in ordered:
        if int(getattr(server, "max_players", 0) or 0) != 0:
            online[_key(host, port)] = str(getattr(server, "server_name", "") or "")

    if not online:
        return 0

    sent = 0
    recovered: list[tuple[str, int]] = []
    for it in items:
        key = _key(str(it.get("host")), int(it.get("port", 0)))
        if key not in online:
            continue
        await _notify(bot, it, online[key])
        sent += 1
        recovered.append((str(it.get("host")), int(it.get("port", 0))))

    for host, port in recovered:
        await remove_watch(host, port)
    if sent:
        logger.info(f"[l4] 恢复提醒：本轮推送 {sent} 条")
    return sent


async def _scheduled_check() -> None:
    await run_watch_check()


def register_watch_job(scheduler: Any, cfg: Any) -> bool:
    """注册 interval 任务；返回是否真的注册了。"""
    interval = int(getattr(cfg, "l4_watch_interval", 0) or 0)
    if interval <= 0:
        logger.info(
            "[l4] 恢复提醒已关闭（L4_WATCH_INTERVAL=0），查离线服不会自动通知",
        )
        return False
    try:
        scheduler.add_job(
            _scheduled_check,
            "interval",
            seconds=interval,
            id=WATCH_JOB_ID,
            replace_existing=True,
        )
    except Exception as exc:
        logger.warning(f"[l4] 注册恢复提醒任务失败: {exc}")
        return False
    logger.success(f"[l4] 恢复提醒已注册：每 {interval} 秒复查一次")
    return True
