from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import socket
import time
from copy import deepcopy
from typing import Any, List, Tuple

import a2s
from a2s.exceptions import BrokenMessageError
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


def _failure_reason(exc: Exception) -> str:
    if isinstance(exc, socket.gaierror):
        return "域名解析失败，请检查服务器地址"
    if isinstance(exc, asyncio.TimeoutError):
        return "服务器无响应（A2S 查询超时）"
    if isinstance(exc, OSError):
        return "服务器无响应（网络或端口不可达）"
    if isinstance(exc, (BrokenMessageError, ValueError)):
        return "服务器返回了无效的 A2S 数据"
    return "查询异常，请检查插件日志"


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
            token = self._request_generation.set(self._generation)
            try:
                task = asyncio.create_task(
                    self._fetch_batch(list(ip_list), want_players, probe),
                )
            finally:
                self._request_generation.reset(token)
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
        单服交互最多三次，其他批量请求最多两次。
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

    def _candidates(self, host: str) -> tuple[str, ...]:
        entry = self._dns_history.get(host)
        if entry and entry[0] > time.monotonic() and config.l4_dns_ttl:
            return entry[1]
        return ()

    def _discard_stale(self, host: str, address: str) -> None:
        if not self._current_request() or host in self._dns:
            return
        entry = self._dns_history.get(host)
        if entry and address in entry[1]:
            remaining = tuple(ip for ip in entry[1] if ip != address)
            if remaining:
                self._dns_history[host] = (entry[0], remaining)
            else:
                self._dns_history.pop(host, None)

    async def _resolve_host(self, host: str, *, single: bool = False) -> str | None:
        generation = self._generation
        timeout = (
            config.l4_single_dns_timeout
            if single
            else min(config.l4_dns_timeout, config.l4_group_timeout / 4)
        )
        for attempt in (1, 2):
            try:
                rows = await asyncio.wait_for(
                    asyncio.get_running_loop().getaddrinfo(
                        host,
                        None,
                        type=socket.SOCK_DGRAM,
                    ),
                    timeout=timeout,
                )
            except (OSError, asyncio.TimeoutError, UnicodeError) as exc:
                logger.debug(f"[l4] DNS {host} 第 {attempt} 次失败 {exc!r}")
                continue
            if not rows:
                continue
            rows = sorted(rows, key=lambda row: row[0] != socket.AF_INET)
            addresses = tuple(dict.fromkeys(row[4][0] for row in rows))
            if (
                config.l4_dns_ttl
                and self._current_request()
                and generation == self._generation
            ):
                now = time.monotonic()
                self._dns[host] = (now + config.l4_dns_ttl, addresses[0])
                self._dns_history[host] = (now + 86400, addresses)
            return addresses[0]
        return None

    async def warm_dns(self, hosts: set[str]) -> None:
        if not config.l4_dns_ttl:
            return
        self._sweep_cache_if_needed()
        pending = set()
        for host in hosts:
            try:
                ipaddress.ip_address(host)
            except ValueError:
                pending.add(host)
        await asyncio.gather(
            *(self._resolve_host(host, single=True) for host in pending),
        )

    async def _resolve_batch(
        self,
        hosts: set[str],
        *,
        single: bool = False,
    ) -> dict[str, str | None]:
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
                    if cached and self._current_request():
                        self._dns.pop(host, None)
                    missing.append(host)
            else:
                addresses[host] = host
        if missing:
            values = await asyncio.gather(
                *(self._resolve_host(h, single=single) for h in missing),
            )
            for host, value in zip(missing, values):
                history = self._candidates(host)
                addresses[host] = value or (history[0] if history else None)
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
        snapshots = {}
        pending = []
        cached_count = negative = 0
        for i, ip in enumerate(ip_list):
            key = self._cache_key(ip)
            cached = self._cache_get(key) if self._ttl > 0 else None
            if cached and cached[0].max_players:
                snapshots[i] = cached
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
        prior_dns = {
            h: self._dns[h] for h in hosts if h in self._dns and self._dns[h][0] > start
        }
        addr = await self._resolve_batch(hosts) if hosts else {}
        targets = {
            i: (addr[ip_list[i][0]], ip_list[i][1])
            for i in [*pending, *need_players]
            if addr.get(ip_list[i][0])
        }
        fresh_indices = pending.copy()
        reasons = {i: "域名解析失败" for i in pending if i not in targets}
        gate = asyncio.Semaphore(self.health.limit or max(1, len(pending)))

        async def probe(endpoint, timeout):
            async with gate:
                return await self._probe_one(endpoint, timeout)

        pending = [i for i in pending if i in targets]
        probe_start = time.monotonic()
        timeout = self._probe_timeout or self._timeout
        passes = min(2, self._probe_passes) if self._probe_timeout else 1
        attempted = 0
        incomplete = 0
        for attempt in range(passes):
            if not pending or time.monotonic() >= deadline:
                break
            if attempt and self._current_request():
                refresh = set()
                for i in pending:
                    host, port = ip_list[i]
                    other = next(
                        (a for a in self._candidates(host) if a != targets[i][0]),
                        None,
                    )
                    if other:
                        targets[i] = (other, port)
                    elif host in prior_dns:
                        refresh.add(host)
                for host in refresh:
                    if self._dns.get(host) is prior_dns[host]:
                        self._dns.pop(host, None)
                if refresh:
                    try:
                        fresh = await asyncio.wait_for(
                            self._resolve_batch(refresh),
                            max(0, deadline - time.monotonic()),
                        )
                    except asyncio.TimeoutError:
                        break
                    for i in pending:
                        host, port = ip_list[i]
                        if host in fresh:
                            if fresh[host]:
                                targets[i] = (fresh[host], port)
                            else:
                                reasons[i] = "域名解析失败"
                                targets.pop(i, None)
                    pending = [i for i in pending if i in targets]
            tasks = {
                i: asyncio.create_task(probe(targets[i], timeout)) for i in pending
            }
            results = await self._until(tasks, deadline)
            if attempt == 0 and self._current_request():
                good = [
                    v
                    for v in results.values()
                    if v is not None and not isinstance(v, Exception) and v.max_players
                ]
                self.health.adjust(
                    len(results),
                    len(results) - len(good),
                    sum((s.ping or 0) >= timeout * 0.75 for s in good),
                )
            attempted += len(results)
            incomplete += len(tasks) - len(results)
            pending = []
            for i, info in results.items():
                if isinstance(info, Exception):
                    reasons[i] = _failure_reason(info)
                    info = None
                if info is None or not info.max_players:
                    self._discard_stale(ip_list[i][0], targets[i][0])
                    if attempt + 1 == passes:
                        self._neg_put(self._cache_key(ip_list[i]))
                    else:
                        pending.append(i)
                    continue
                info.steam_id = i
                resolved[i] = (info, None)
                snapshots[i] = (deepcopy(info), None)
                self._cache_put(self._cache_key(ip_list[i]), snapshots[i])
                if want_players and info.player_count and info.max_players:
                    need_players.add(i)

        if self._current_request():
            for i in fresh_indices:
                if i in resolved:
                    self.health.record(ip_list[i], resolved[i][0])
                else:
                    self.health.record(ip_list[i], reason=reasons.get(i, "整组超时"))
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
            if item and item[1] is snapshots.get(i) and self._current_request():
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
    ) -> a2s.SourceInfo | Exception:
        """保留每次探测失败原因，批次完成后只统计最终结果。"""
        ainfo_cm: contextlib.AbstractAsyncContextManager[Any] = (
            self._probe_sem
            if self._probe_sem is not None
            else contextlib.AsyncExitStack()
        )
        async with ainfo_cm:
            try:
                return _checked_info(
                    await asyncio.wait_for(
                        a2s.ainfo(ip, timeout=timeout, encoding="utf8"),
                        timeout=timeout,
                    ),
                )
            except Exception as exc:
                logger.debug(f"A2S 探测超时/失败 {ip}: {exc!r}")
                return exc

    async def _probe_players(self, ip: Tuple[str, int]) -> list[a2s.Player] | None:
        players_cm: contextlib.AbstractAsyncContextManager[Any] = (
            self._probe_sem
            if self._probe_sem is not None
            else contextlib.AsyncExitStack()
        )
        async with players_cm:
            return await self._player_list(ip, 2)

    async def _player_list(self, ip, attempts):
        deadline = time.monotonic() + self._timeout
        for left in range(attempts, 0, -1):
            budget = (deadline - time.monotonic()) / left
            if budget <= 0:
                break
            try:
                return await asyncio.wait_for(
                    a2s.aplayers(ip, timeout=budget, encoding="utf8"),
                    budget,
                )
            except (
                asyncio.TimeoutError,
                OSError,
                BrokenMessageError,
                ValueError,
            ) as exc:
                logger.debug(f"A2S 名单查询失败 {ip} 剩余 {left - 1} 次: {exc!r}")
            except Exception as exc:
                logger.warning(f"A2S 玩家名单异常 {ip}: {exc!r}")
                break
        return None

    async def _single_info(self, ip: tuple[str, int], *, attempts: int):
        host, port = ip
        try:
            ipaddress.ip_address(host)
        except ValueError:
            resolved = (await self._resolve_batch({host}, single=attempts == 3))[host]
            if not resolved:
                raise socket.gaierror("DNS lookup failed") from None
            address = (resolved, port)
        else:
            address = ip
        deadline = time.monotonic() + self._timeout
        dns = self._dns.get(host)
        choices = iter(a for a in self._candidates(host) if a != address[0])
        for attempt in range(1, attempts + 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise asyncio.TimeoutError
            budget = remaining / (attempts - attempt + 1)
            if attempt == 1 and self._probe_timeout:
                budget = min(self._probe_timeout, remaining / 2)
            try:
                result = _checked_info(
                    await asyncio.wait_for(
                        a2s.ainfo(address, timeout=budget, encoding="utf8"),
                        budget,
                    ),
                )
            except (
                asyncio.TimeoutError,
                OSError,
                BrokenMessageError,
                ValueError,
            ) as exc:
                self._discard_stale(host, address[0])
                if attempt == attempts:
                    raise
                alternate = next(choices, None)
                if alternate:
                    address = (alternate, port)
                elif dns is not None:
                    if self._dns.get(host) is dns and self._current_request():
                        self._dns.pop(host, None)
                    address = ip
                elif address != ip and config.l4_dns_ttl:
                    raise
                logger.debug(
                    f"A2S {ip} 第 {attempt}/{attempts} 次失败 {type(exc).__name__}",
                )
                if not isinstance(exc, asyncio.TimeoutError):
                    await asyncio.sleep(
                        min(0.08, max(0, deadline - time.monotonic()) / 5),
                    )
            else:
                if attempt > 1:
                    logger.debug(f"A2S {ip} 第 {attempt}/{attempts} 次恢复")
                return result, address
        raise asyncio.TimeoutError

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
            address = None
            if cached is None:
                started = time.monotonic()
                try:
                    server, address = await self._single_info(
                        ip,
                        attempts=3 if report_error and want_players else 2,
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
                        if self._current_request():
                            self.health.record(key, reason=_failure_reason(exc))
                        offline, empty = _offline_result(index)
                        if report_error and want_players:
                            offline.query_error = _failure_reason(exc)
                        return offline, empty
                else:
                    if self._current_request():
                        self.health.record(key, server)
                        self._neg_cache.pop(key, None)
                    cached = (deepcopy(server), None)
                    self._cache_put(key, cached)

            server, players = deepcopy(cached)
            server.steam_id = index
            if want_players and server.player_count and players is None:
                dns = self._dns.get(ip[0])
                address = address or (
                    (dns[1], ip[1]) if dns and dns[0] > time.monotonic() else ip
                )
                players = await self._player_list(address, 3 if report_error else 2)
                if players is not None and self._current_request():
                    # 不延长状态有效期，也不覆盖并发查询取得的新状态。
                    item = self._cache.get(key)
                    if item and item[1] is cached:
                        self._cache[key] = (item[0], (cached[0], deepcopy(players)))
            return server, (players or []) if want_players else []
