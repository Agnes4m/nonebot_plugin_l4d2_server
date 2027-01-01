"""Plugin-owned jobs and resources. Never stop the shared scheduler."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

from nonebot.log import logger

from .config import config

JOBS = {
    "l4_dns_warmup": "DNS 预解析",
    "l4_friend_check": "找人提醒",
    "l4_slot_check": "空位提醒",
    "l4_history_record": "历史记录",
    "l4_history_purge": "历史清理",
    "l4_history_hot": "热门巡检",
    "l4_watch_check": "恢复提醒",
    "l4_favorite_check": "收藏巡检",
    "l4_group_warmup": "服组预热",
}


async def warm_dns() -> None:
    from .api import L4API
    from .registry import registry

    hosts = {
        entry["host"]
        for tag in registry.group_names
        for entry in registry.get(tag) or []
    }
    await L4API.warm_dns(hosts)


async def start_jobs() -> None:
    if not config.l4_enable:
        return
    from nonebot_plugin_apscheduler import scheduler

    from .services import friends, slots
    from .services.favorite import init_favorite_scheduler
    from .services.history import purge_older_than

    if config.l4_dns_ttl:
        scheduler.add_job(
            warm_dns,
            "interval",
            seconds=300,
            id="l4_dns_warmup",
            next_run_time=datetime.now(timezone.utc),
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
    await register_warmup()
    await init_favorite_scheduler()
    # 启动后台 A2S 历史记录任务 + 清过期记录
    await _start_history_recorder()
    _start_history_hot_job()
    _start_watch_job()
    for job_id, callback, interval in (
        ("l4_friend_check", friends.check, config.l4_friend_interval),
        ("l4_slot_check", slots.check, config.l4_wait_interval),
    ):
        if not interval:
            continue
        scheduler.add_job(
            callback,
            "interval",
            seconds=max(30, interval) if job_id == "l4_friend_check" else interval,
            id=job_id,
            max_instances=1,
            coalesce=True,
            replace_existing=True,
        )
    await asyncio.to_thread(
        purge_older_than,
        int(config.l4_history_retention_days),
    )
    _start_history_purge_job()


async def shutdown() -> None:
    from apscheduler.jobstores.base import JobLookupError
    from nonebot_plugin_apscheduler import scheduler

    from .api import L4API
    from .services import history

    if scheduler.running:
        for job_id in JOBS:
            try:
                scheduler.remove_job(job_id)
            except JobLookupError:
                continue
    try:
        await L4API.aclose()
    finally:
        await asyncio.to_thread(history.close)


async def register_warmup() -> None:
    from .services import server_query

    if not config.l4_enable or not config.l4_warm_groups or not config.l4_a2s_cache_ttl:
        return
    from nonebot_plugin_apscheduler import scheduler

    scheduler.add_job(
        server_query.warm_groups,
        "interval",
        seconds=config.l4_warm_interval,
        id="l4_group_warmup",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    logger.info(
        f"[l4] 状态预热 {config.l4_warm_groups} interval={config.l4_warm_interval}s",
    )


def _start_history_purge_job() -> None:
    """每天凌晨 4 点清一次过期历史。

    只在启动时清一次是不够的：bot 连续跑几个月不重启，``a2s_history`` 会一直
    涨（每 ``l4_history_interval`` 秒 × 每台服一条）。
    """
    from nonebot_plugin_apscheduler import scheduler

    from .config import config
    from .services.history import purge_older_than

    def _purge() -> None:
        try:
            removed = purge_older_than(int(config.l4_history_retention_days))
        except Exception as exc:
            logger.warning(f"[l4] 清理过期历史失败: {exc}")
            return
        if removed:
            logger.info(f"[l4] 清理过期历史记录 {removed} 条")

    try:
        scheduler.add_job(
            _purge,
            "cron",
            hour=4,
            minute=0,
            id="l4_history_purge",
            replace_existing=True,
        )
    except Exception as exc:
        logger.warning(f"[l4] 注册历史清理任务失败: {exc}")


async def _start_history_recorder() -> None:
    """apscheduler 注册 interval 任务，周期 ``config.l4_history_interval`` 秒。

    任务对 ``registry.group_names`` 内每个组的每台服跑一次 ``record``。
    收藏巡检的 ``run_favorite_check`` 已经会写历史，本任务只覆盖**未被收藏**
    的服，避免「你只查不收藏的服没历史」。

    周期为 0 表示不注册：插件不再自己发 A2S 请求，只有收到查服指令时才查。

    离线服按指数退避跳过（``l4_history_dead_retry_max``）：实测 103 台里
    48 台从来没开过，每轮都查等于每 5 分钟白等 13 秒（占位全天的 1.27 小时）。
    这里**不走** A2S 的 probe 快扫 —— recorder 与整组查询分属两套信号量，
    用 probe 会跟用户的 /云 抢同一个 Semaphore(16)，实测把 /云 从 2.2 秒拖到 8.4 秒。
    """
    from nonebot_plugin_apscheduler import scheduler

    from .config import config
    from .services.history import record_batch

    interval = int(config.l4_history_interval)
    if interval <= 0:
        logger.info(
            "[l4] 历史记录巡检已关闭（l4_history_interval=0），仅在查服指令时请求",
        )
        return

    # 每台服的失败次数 -> 下次允许重试的时刻（monotonic 秒）
    _dead_streak: dict[tuple[str, int], int] = {}
    _retry_at: dict[tuple[str, int], float] = {}
    backoff_cap = int(getattr(config, "l4_history_dead_retry_max", 7200))

    def _next_retry_delay(streak: int) -> int:
        """5 分钟起步翻倍，封顶 ``backoff_cap``。streak=1 → interval。"""
        delay = interval * (2 ** max(0, streak - 1))
        return min(max(interval, delay), backoff_cap)

    async def _record_all() -> None:
        from .api import L4API
        from .registry import registry

        ips: list[tuple[str, int]] = []
        for tag in registry.group_names:
            for entry in registry.get(tag) or []:
                ips.append((entry["host"], int(entry["port"])))
        ips = list(dict.fromkeys(ips))
        if not ips:
            return

        now = time.monotonic()
        # 退避窗口内的死服直接跳过；backoff_cap=0 时永不过滤（旧行为）。
        pending: list[tuple[str, int]] = []
        for ip in ips:
            if backoff_cap > 0 and _retry_at.get(ip, 0.0) > now:
                continue
            pending.append(ip)
        skipped = len(ips) - len(pending)
        if not pending:
            logger.debug(f"[l4] 历史巡检：{len(ips)} 台都在退避窗口内，本轮跳过")
            return

        try:
            results = await L4API.a2s_info_batch(pending, want_players=False)
        except Exception as exc:
            logger.warning(f"[l4] 历史记录批量失败: {exc}")
            return

        await record_batch(
            (host, port, server) for (host, port), (server, _) in zip(pending, results)
        )
        dead = 0
        for (server, _), ip in zip(results, pending):
            # max_players == 0 是离线哨兵；连续离线就退避，直到上限
            if backoff_cap > 0 and int(getattr(server, "max_players", 0) or 0) == 0:
                dead += 1
                streak = _dead_streak.get(ip, 0) + 1
                _dead_streak[ip] = streak
                _retry_at[ip] = time.monotonic() + _next_retry_delay(streak)
            else:
                _dead_streak.pop(ip, None)
                _retry_at.pop(ip, None)

        logger.debug(
            f"[l4] 历史巡检：记录 {len(pending)} 台（离线 {dead}，退避跳过 {skipped}），"
            f"退避中 {len(_retry_at)} 台",
        )

    try:
        scheduler.add_job(
            _record_all,
            "interval",
            seconds=interval,
            id="l4_history_record",
            replace_existing=True,
        )
    except Exception as exc:
        logger.warning(f"[l4] 注册历史记录任务失败: {exc}")


def _start_history_hot_job() -> None:
    """「热服」加密采样：只对最近确实有人的服按短周期补采样。

    背景：整组巡检周期是 1 小时（``l4_history_interval``），热力图的一个格子
    就只有每小时 1 个样本，凑不到 ``heatmap`` 要求的「>=3 个样本」下限，图上
    永远是空的。但把整组周期调回 5 分钟又会让 48 台永久离线的服把每轮拖慢
    十几秒。

    折中：主巡检保持 1 小时管全部服；本任务每 ``l4_history_hot_interval`` 秒
    只挑 ``l4_history_hot_window`` 内出现过玩家的服（实测通常个位数到二十几
    台，单轮 0.1-0.5 秒）补一次采样。没人玩的服自然掉出热服名单，采样成本
    跟着热度走。

    与主巡检一致**不走 probe**：probe 用 ``_probe_sem``，会跟用户的 ``/云``
    抢并发槽位。实现在 ``services/history_hot.py``。
    """
    from nonebot_plugin_apscheduler import scheduler

    from .config import config
    from .services.history_hot import register_hot_job

    register_hot_job(scheduler, config)


def _start_watch_job() -> None:
    """恢复提醒：用户查过某台离线服后，周期复查并在恢复时 @ 他。

    登记发生在 ``commands/query.py``（``/云1`` 或 ``connect`` 查到离线服时），
    本任务只负责复查与推送。复查**不走 probe**：probe 用 ``_probe_sem``，
    会和用户的整组查询抢并发槽位（实测把 ``/云`` 从 2.2 秒拖到 8.4 秒）。
    实现在 ``services/watch.py``。
    """
    from nonebot_plugin_apscheduler import scheduler

    from .config import config
    from .services.watch import register_watch_job

    register_watch_job(scheduler, config)
