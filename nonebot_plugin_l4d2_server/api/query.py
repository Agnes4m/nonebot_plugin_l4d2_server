from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import socket
import time
from copy import deepcopy
from typing import Any, List, Optional, Tuple

import a2s
from nonebot.log import logger

from ..config import config
from .query_cache import QueryCache

# 空 SourceInfo 单例，每次通过 deepcopy 返回独立实例。
_EMPTY_SOURCE_INFO: a2s.SourceInfo = a2s.SourceInfo(
    protocol=0,
    server_name="服务器无响应",
    map_name="无",
    folder="m",
    game="L4D2",
    app_id=114514,
    steam_id=0,
    player_count=0,
    max_players=0,
    bot_count=0,
    server_type="w",
    platform="w",
    password_protected=False,
    vac_enabled=False,
    version="1.0",
    edf=0,
    ping=0,
)


def _empty_source_info() -> a2s.SourceInfo:
    return deepcopy(_EMPTY_SOURCE_INFO)


def _offline_result(index: int) -> Tuple[a2s.SourceInfo, list[a2s.Player]]:
    """构造一条「离线」结果：max_players=0 是上层判定离线的唯一依据。"""
    server = _empty_source_info()
    server.steam_id = index  # type: ignore[attr-defined]
    return server, []


def _checked_info(info: a2s.SourceInfo | None) -> a2s.SourceInfo:
    if info is None or not info.max_players:
        raise ValueError("A2S 未返回有效的服务器容量")
    return info


class QueryClient(QueryCache):
    """A2S requests with separate interactive and group concurrency limits."""

    last_batch = "暂无整组查询"
    last_error = "暂无单服错误"

    async def a2s_info_batch(
        self,
        ip_list: List[Tuple[str, int]],
        want_players: bool = True,
        probe: bool = False,
    ):
        """Share only overlapping requests with identical order and detail level."""
        key = (tuple(ip_list), want_players, probe)
        task = self._inflight.get(key)
        if task is None or task.done():
            task = asyncio.create_task(
                self._fetch_batch(list(ip_list), want_players, probe),
            )
            self._inflight[key] = task

            def done(completed: asyncio.Task) -> None:
                if self._inflight.get(key) is completed:
                    self._inflight.pop(key, None)
                if not completed.cancelled():
                    completed.exception()

            task.add_done_callback(done)
        return deepcopy(await asyncio.shield(task))

    async def _fetch_batch(
        self,
        ip_list: List[Tuple[str, int]],
        want_players: bool = True,
        probe: bool = False,
    ) -> List[Tuple[a2s.SourceInfo[str], List[a2s.Player]]]:
        """Query multiple servers concurrently. Order is stable by steam_id.

        ``probe=True`` 走两轮快扫 + 负缓存（见 ``_a2s_batch_probe``），用于整组
        查询这类「大部分服在线、少数死服拖满超时」的场景；默认 ``False`` 保持
        逐台一次性查询的旧行为，单服查询请勿开启。
        """
        if not ip_list:
            return []

        self._sweep_cache_if_needed()

        if probe:
            results = await self._a2s_batch_probe(ip_list, want_players)
        else:
            tasks = [
                asyncio.create_task(
                    self._a2s_one(
                        ip,
                        idx,
                        want_players,
                        report_error=len(ip_list) == 1,
                    ),
                )
                for idx, ip in enumerate(ip_list)
            ]
            responses = await asyncio.gather(*tasks, return_exceptions=True)
            results = [
                _offline_result(i) if isinstance(value, BaseException) else value
                for i, value in enumerate(responses)
            ]

        return sorted(
            results,
            key=lambda pair: (
                getattr(pair[0], "steam_id", float("inf")) is None,
                getattr(pair[0], "steam_id", float("inf")),
            ),
        )

    async def a2s_info_batch_ordered(
        self,
        ip_list: List[Tuple[str, int]],
        want_players: bool = True,
    ) -> List[Tuple[str, int, a2s.SourceInfo, List[a2s.Player]]]:
        """并发查询多服，返回 ``[(host, port, info, players), ...]``，**保持输入顺序**。

        批查询按输入下标排序，复用同一批正在进行的请求。
        """
        if not ip_list:
            return []

        results = await self.a2s_info_batch(ip_list, want_players=want_players)
        return [
            (ip_list[i][0], ip_list[i][1], info, players)
            for i, (info, players) in enumerate(results)
        ]

    async def _resolve_host(self, host: str) -> str | None:
        """Bound resolver wait independently of the A2S receive timeout."""
        try:
            rows = await asyncio.wait_for(
                asyncio.get_running_loop().getaddrinfo(
                    host,
                    None,
                    type=socket.SOCK_DGRAM,
                ),
                timeout=min(config.l4_dns_timeout, config.l4_group_timeout / 2),
            )
        except (OSError, asyncio.TimeoutError, UnicodeError) as exc:
            logger.debug(f"[l4] DNS {host} 失败 {exc!r}")
            return None
        if not rows:
            return None
        address = next((r[4][0] for r in rows if r[0] == socket.AF_INET), rows[0][4][0])
        if config.l4_dns_ttl:
            self._dns[host] = (time.monotonic() + config.l4_dns_ttl, address)
        return address

    async def _resolve_batch(self, hosts: set[str]) -> dict[str, str | None]:
        now = time.monotonic()
        addresses: dict[str, str | None] = {}
        missing = []
        for host in hosts:
            try:
                ipaddress.ip_address(host)
            except ValueError:
                cached = self._dns.get(host)
                if cached and cached[0] > now:
                    addresses[host] = cached[1]
                else:
                    missing.append(host)
            else:
                addresses[host] = host
        if missing:
            values = await asyncio.gather(*(self._resolve_host(h) for h in missing))
            addresses.update(zip(missing, values))
        logger.info(
            f"[l4] DNS hosts={len(hosts)} lookups={len(missing)} failed={sum(v is None for v in addresses.values())} dns_ms={(time.monotonic() - now) * 1000:.0f}",
        )
        return addresses

    @staticmethod
    async def _until(tasks: dict, deadline: float) -> dict:
        """Collect completed tasks only, cancel the queue and drain on every exit."""
        if not tasks:
            return {}
        try:
            done, _ = await asyncio.wait(
                tasks.values(),
                timeout=max(0, deadline - time.monotonic()),
            )
            return {
                i: t.result()
                for i, t in tasks.items()
                if t in done and not t.cancelled() and t.exception() is None
            }
        finally:
            for task in tasks.values():
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks.values(), return_exceptions=True)

    async def _a2s_batch_probe(
        self,
        ip_list: list[tuple[str, int]],
        want_players: bool,
    ) -> list[tuple[a2s.SourceInfo, list[a2s.Player]]]:
        """Use one deadline for DNS, probe retries, queueing and optional players."""
        start = time.monotonic()
        deadline = start + config.l4_group_timeout
        resolved = {}
        pending = []
        cached_count = negative = 0
        for i, ip in enumerate(ip_list):
            key = self._cache_key(ip)
            cached = self._cache_get(key) if self._ttl > 0 else None
            if cached and cached[0].max_players:
                info, players = deepcopy(cached)
                info.steam_id = i
                resolved[i] = (info, players)
                cached_count += 1
            elif self._neg_alive(key, start):
                resolved[i] = _offline_result(i)
                negative += 1
            else:
                pending.append(i)

        need_players = {
            i
            for i, (s, p) in resolved.items()
            if want_players and s.max_players and s.player_count and p is None
        }
        hosts = {ip_list[i][0] for i in [*pending, *need_players]}
        addr = await self._resolve_batch(hosts) if hosts else {}
        targets = {
            i: (addr[ip_list[i][0]], ip_list[i][1])
            for i in [*pending, *need_players]
            if addr.get(ip_list[i][0])
        }
        pending = [i for i in pending if i in targets]
        probe_start = time.monotonic()
        timeout = self._probe_timeout or self._timeout
        passes = self._probe_passes if self._probe_timeout else 1
        attempted = 0
        incomplete = 0
        for attempt in range(passes):
            if not pending or time.monotonic() >= deadline:
                break
            tasks = {
                i: asyncio.create_task(self._probe_one(targets[i], timeout))
                for i in pending
            }
            results = await self._until(tasks, deadline)
            attempted += len(results)
            incomplete += len(tasks) - len(results)
            pending = []
            for i, info in results.items():
                if info is None:
                    if attempt + 1 == passes:
                        self._neg_put(self._cache_key(ip_list[i]))
                    else:
                        pending.append(i)
                    continue
                info.steam_id = i
                resolved[i] = (info, None)
                self._cache_put(self._cache_key(ip_list[i]), (deepcopy(info), None))
                if want_players and info.player_count and info.max_players:
                    need_players.add(i)

        player_start = time.monotonic()
        requested = need_players.intersection(targets)
        tasks = {
            i: asyncio.create_task(self._probe_players(targets[i]))
            for i in requested
            if player_start < deadline
        }
        fetched = await self._until(tasks, deadline)
        for i, players in fetched.items():
            if players is None:
                continue
            info = resolved[i][0]
            resolved[i] = (info, players)
            key = self._cache_key(ip_list[i])
            # Supplement the cache without extending the original status TTL.
            item = self._cache.get(key)
            if item and item[1][0].player_count == info.player_count:
                self._cache[key] = (item[0], (item[1][0], deepcopy(players)))
        end = time.monotonic()
        self.last_batch = (
            f"{len(ip_list)} 台，命中 {cached_count}，离线缓存 {negative}，"
            f"DNS 失败 {sum(v is None for v in addr.values())} 个域名，"
            f"耗时 {(end - start) * 1000:.0f} ms"
        )
        logger.info(
            f"[l4] batch={len(ip_list)} cache={cached_count} negative={negative} attempts={attempted} "
            f"probe_ms={(player_start - probe_start) * 1000:.0f} players={len(need_players)} "
            f"players_missing={len(need_players) - sum(p is not None for p in fetched.values())} players_ms={(end - player_start) * 1000:.0f} "
            f"deadline={int(end >= deadline)} unfinished={incomplete + len(pending)} total_ms={(end - start) * 1000:.0f}",
        )
        return [
            (resolved[i][0], (resolved[i][1] or []) if want_players else [])
            if i in resolved
            else _offline_result(i)
            for i in range(len(ip_list))
        ]

    async def _probe_one(
        self,
        ip: Tuple[str, int],
        timeout: float,
    ) -> Optional[a2s.SourceInfo]:
        """单轮探测：拿不到 ainfo 就返回 None（由调用方决定是否重试）。"""
        ainfo_cm: contextlib.AbstractAsyncContextManager[Any] = (
            self._probe_sem
            if self._probe_sem is not None
            else contextlib.AsyncExitStack()
        )
        async with ainfo_cm:
            try:
                return await asyncio.wait_for(
                    a2s.ainfo(ip, timeout=timeout, encoding="utf8"),
                    timeout=timeout,
                )
            except Exception as exc:
                logger.debug(f"A2S 探测超时/失败 {ip}: {exc!r}")
                return None

    async def _probe_players(self, ip: Tuple[str, int]) -> list[a2s.Player] | None:
        players_cm: contextlib.AbstractAsyncContextManager[Any] = (
            self._probe_sem
            if self._probe_sem is not None
            else contextlib.AsyncExitStack()
        )
        async with players_cm:
            with contextlib.suppress(Exception):
                return await asyncio.wait_for(
                    a2s.aplayers(ip, timeout=self._timeout, encoding="utf8"),
                    timeout=self._timeout,
                )
        return None

    async def _single_info(self, ip: tuple[str, int], *, retry: bool):
        """Retry a dropped status request within the original timeout budget."""
        started = time.monotonic()
        first = min(self._probe_timeout, self._timeout / 2)
        split = retry and first > 0 and self._probe_passes > 1
        timeout = first if split else self._timeout
        dns = self._dns.get(ip[0])
        address = (dns[1], ip[1]) if dns and dns[0] > started else ip
        try:
            return await asyncio.wait_for(
                a2s.ainfo(address, timeout=timeout, encoding="utf8"),
                timeout,
            )
        except asyncio.TimeoutError:
            remaining = self._timeout - (time.monotonic() - started)
            if not split or remaining <= 0:
                raise
            logger.debug(f"A2S 单服首轮超时 {ip}，剩余 {remaining:.2f}s")
            result = await asyncio.wait_for(
                a2s.ainfo(ip, timeout=remaining, encoding="utf8"),
                remaining,
            )
            logger.info(f"A2S 单服重试收到响应 {ip}")
            return result

    async def _a2s_one(
        self,
        ip: Tuple[str, int],
        index: int,
        want_players: bool,
        *,
        report_error: bool = False,
    ) -> Tuple[a2s.SourceInfo, List[a2s.Player]]:
        key = self._cache_key(ip)

        cached = self._cache_get(key) if self._ttl > 0 else None
        if report_error:
            logger.debug(
                f"[l4] A2S 单服 {ip} 状态缓存={cached is not None} "
                f"名单缓存={cached is not None and cached[1] is not None} "
                f"请求名单={want_players} timeout={self._timeout}s",
            )
        if cached and (
            not want_players or cached[1] is not None or not cached[0].player_count
        ):
            server, players = deepcopy(cached)
            server.steam_id = index
            return server, (players or []) if want_players else []

        cm = self._sem if self._sem is not None else contextlib.AsyncExitStack()
        async with cm:
            # 排队期间可能已有整组查询或巡检填充状态。
            cached = self._cache_get(key) if self._ttl > 0 else None
            if cached is None:
                started = time.monotonic()
                try:
                    server = _checked_info(
                        await self._single_info(
                            ip,
                            retry=report_error and want_players,
                        ),
                    )
                except Exception as exc:
                    # 查询期间若收到了同服有效状态，优先复用。
                    cached = self._cache_get(key) if self._ttl > 0 else None
                    if cached is None:
                        elapsed = (time.monotonic() - started) * 1000
                        if report_error:
                            self.last_error = (
                                f"{type(exc).__name__}（{elapsed:.0f} ms）"
                            )
                        log = logger.warning if report_error else logger.debug
                        log(f"A2S 单服超时/失败 {ip} {elapsed:.0f}ms: {exc!r}")
                        return _offline_result(index)
                else:
                    self._neg_cache.pop(key, None)
                    cached = (deepcopy(server), None)
                    self._cache_put(key, cached)

            server, players = deepcopy(cached)
            server.steam_id = index
            if want_players and server.player_count and players is None:
                dns = self._dns.get(ip[0])
                address = (dns[1], ip[1]) if dns and dns[0] > time.monotonic() else ip
                try:
                    players = await asyncio.wait_for(
                        a2s.aplayers(address, timeout=self._timeout, encoding="utf8"),
                        timeout=self._timeout,
                    )
                except Exception as exc:
                    logger.debug(f"A2S 玩家名单查询失败 {ip}，保留服务器状态: {exc!r}")
                else:
                    # 不延长状态有效期，也不覆盖并发查询取得的新状态。
                    item = self._cache.get(key)
                    if item and item[1] is cached:
                        self._cache[key] = (item[0], (cached[0], deepcopy(players)))
            return server, (players or []) if want_players else []
