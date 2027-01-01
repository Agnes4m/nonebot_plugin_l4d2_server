from __future__ import annotations

import asyncio
import time
from contextvars import ContextVar
from typing import Optional, Tuple

import a2s

from ..config import config
from .health import Health


class QueryCache:
    """Shared A2S status, DNS and negative cache with monotonic expiry."""

    # 每隔这么多秒顺手扫一次过期缓存条目；不需要新线程，挂在批入口即可。
    _CACHE_SWEEP_INTERVAL = 60

    def __init__(self) -> None:
        # concurrency=0 → 不限并发（旧版行为，所有服一次性 asyncio.gather）。
        # 只有显式给 >0 时才走 Semaphore，避免无意义的 await。
        n = int(config.l4_a2s_concurrency)
        self._sem: asyncio.Semaphore | None = asyncio.Semaphore(n) if n > 0 else None
        self._timeout = float(config.l4_a2s_timeout)
        self._ttl = int(config.l4_a2s_cache_ttl)
        # 组查询快扫参数：首轮探测超时 / 探测轮数 / 探测并发 / 离线负缓存时长。
        # 探测并发单独一套 sem：探测超时只有 1s，用全局并发（默认 8）会明显变慢。
        self._probe_timeout = float(config.l4_a2s_probe_timeout)
        self._probe_passes = int(config.l4_a2s_probe_passes)
        pn = int(config.l4_a2s_probe_concurrency)
        self.health = Health(pn)
        self._probe_sem: asyncio.Semaphore | None = (
            asyncio.Semaphore(pn) if pn > 0 else None
        )
        self._neg_ttl = int(config.l4_a2s_negative_ttl)
        # key=(host, port) -> (expire_at_monotonic, (server, players))
        # players 为 None 表示当时没查玩家列表（want_players=False）。
        self._cache: dict[
            tuple[str, int],
            tuple[float, tuple[a2s.SourceInfo, Optional[list[a2s.Player]]]],
        ] = {}
        # 负缓存：探测多轮仍连不上的服 -> 过期时刻。窗口内直接跳过，不再白等超时。
        self._dns: dict[str, tuple[float, str]] = {}
        self._dns_history: dict[str, tuple[float, tuple[str, ...]]] = {}
        self._generation = 0
        self._request_generation: ContextVar[int | None] = ContextVar(
            "a2s_generation",
            default=None,
        )
        self._inflight: dict[tuple, asyncio.Task] = {}
        self._neg_cache: dict[tuple[str, int], float] = {}
        self._last_sweep = time.monotonic()

    def _current_request(self) -> bool:
        return self._request_generation.get() in (None, self._generation)

    def _cache_key(self, ip: Tuple[str, int]) -> tuple[str, int]:
        return (str(ip[0]), int(ip[1]))

    def _cache_get(
        self,
        key: tuple[str, int],
    ) -> Optional[tuple[a2s.SourceInfo, Optional[list[a2s.Player]]]]:
        item = self._cache.get(key)
        if item is None:
            return None
        expire_at, value = item
        if expire_at < time.monotonic():
            self._cache.pop(key, None)
            return None
        return value

    def _cache_put(
        self,
        key: tuple[str, int],
        value: tuple[a2s.SourceInfo, Optional[list[a2s.Player]]],
    ) -> None:
        if self._ttl <= 0 or not self._current_request():
            return
        self._cache[key] = (time.monotonic() + self._ttl, value)

    def clear_cache(self) -> None:
        """清空 A2S 结果缓存，下一次查询直接走 UDP（重载指令用）。"""
        self._generation += 1
        self.health.snapshots.clear()
        self._cache.clear()
        self._neg_cache.clear()
        self._inflight.clear()
        self._dns.clear()
        self._dns_history.clear()

    def _neg_alive(self, key: tuple[str, int], now: float) -> bool:
        """该服是否还在负缓存窗口内（窗口内视为已知离线，直接跳过）。"""
        expire_at = self._neg_cache.get(key)
        if expire_at is None:
            return False
        if expire_at < now:
            self._neg_cache.pop(key, None)
            return False
        return True

    def _neg_put(self, key: tuple[str, int]) -> None:
        if self._neg_ttl <= 0 or not self._current_request():
            return
        self._neg_cache[key] = time.monotonic() + self._neg_ttl

    def _sweep_cache_if_needed(self) -> None:
        now = time.monotonic()
        if now - self._last_sweep < self._CACHE_SWEEP_INTERVAL:
            return
        self._dns = {h: item for h, item in self._dns.items() if item[0] > now}
        self._dns_history = {
            h: item for h, item in self._dns_history.items() if item[0] > now
        }
        self._last_sweep = now
        expired = [k for k, (exp, _) in self._cache.items() if exp < now]
        for k in expired:
            self._cache.pop(k, None)
        dead = [k for k, exp in self._neg_cache.items() if exp < now]
        for k in dead:
            self._neg_cache.pop(k, None)

    def cache_stats(self) -> dict[str, int]:
        now = time.monotonic()
        return {
            "有效状态": sum(t > now for t, _ in self._cache.values()),
            "离线记录": sum(t > now for t in self._neg_cache.values()),
            "DNS": sum(t > now for t, _ in self._dns.values()),
            "查询中": len(self._inflight),
        }
