"""Deterministic local fixtures. No DNS or UDP traffic."""

import asyncio
import socket
from types import SimpleNamespace
from unittest.mock import AsyncMock

from nonebot_plugin_l4d2_server.api import l4d2
from nonebot_plugin_l4d2_server.config import config
from nonebot_plugin_l4d2_server.render import server_list
from nonebot_plugin_l4d2_server.services import server_query as query


def info():
    obj = l4d2._empty_source_info()
    obj.server_name = "Test"
    obj.max_players = 8
    obj.player_count = 3
    return obj


async def test_dns_reuse_128(monkeypatch):
    api = l4d2.L4D2Api()
    api._ttl = 0
    dns = AsyncMock(return_value=[(socket.AF_INET, 0, 0, "", ("192.0.2.1", 0))])
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", dns)
    status = AsyncMock(side_effect=lambda *_a, **_k: info())
    players = AsyncMock()
    monkeypatch.setattr(l4d2.a2s, "ainfo", status)
    monkeypatch.setattr(l4d2.a2s, "aplayers", players)
    hosts = ["a.test"] * 44 + ["b.test"] * 20 + ["c.test"] * 8 + ["192.0.2.2"] * 56
    targets = [(host, 27000 + i) for i, host in enumerate(hosts)]
    for _ in range(2):
        results = await api.a2s_info_batch(targets, want_players=False, probe=True)
        assert [s.steam_id for s, _ in results] == list(range(128))
    assert dns.await_count == 3
    assert status.await_count == 256
    assert all(
        call.args[0][0].startswith("192.0.2.") for call in status.await_args_list
    )
    players.assert_not_awaited()
    api.clear_cache()
    await api.a2s_info_batch(targets[:1], want_players=False, probe=True)
    assert dns.await_count == 4


async def stall(*_args, **_kwargs):
    await asyncio.sleep(60)


async def test_dns_timeout_keeps_direct_ip(monkeypatch):
    api = l4d2.L4D2Api()
    monkeypatch.setattr(config, "l4_dns_timeout", 0.04)
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", stall)
    monkeypatch.setattr(l4d2.a2s, "ainfo", AsyncMock(return_value=info()))
    targets = [("slow.test", 27000), ("192.0.2.1", 27015)]
    result = await asyncio.wait_for(
        api.a2s_info_batch(targets, want_players=False, probe=True),
        1,
    )
    assert [s.max_players for s, _ in result] == [0, 8]
    assert not api._neg_cache


async def test_deadline_keeps_completed_and_drains_tasks(monkeypatch):
    api = l4d2.L4D2Api()
    monkeypatch.setattr(config, "l4_group_timeout", 0.1)
    api._probe_sem = asyncio.Semaphore(2)

    async def mixed(ip, **_kw):
        if ip[1] == 27000:
            return info()
        return await stall()

    monkeypatch.setattr(l4d2.a2s, "ainfo", mixed)
    targets = [("192.0.2.2", 27000 + i) for i in range(128)]
    results = await asyncio.wait_for(
        api.a2s_info_batch(targets, want_players=False, probe=True),
        1,
    )
    assert len(results) == 128
    assert [s.steam_id for s, _ in results if s.max_players] == [0]
    assert not api._neg_cache
    assert api._probe_sem._value == 2


async def test_status_cache_and_player_timeout(monkeypatch):
    api = l4d2.L4D2Api()
    monkeypatch.setattr(config, "l4_group_timeout", 0.1)
    status = AsyncMock(return_value=info())
    monkeypatch.setattr(l4d2.a2s, "ainfo", status)
    monkeypatch.setattr(l4d2.a2s, "aplayers", stall)
    targets = [("192.0.2.3", 27015)]
    await api.a2s_info_batch(targets, want_players=False, probe=True)
    expiry = api._cache[targets[0]][0]
    result = await asyncio.wait_for(
        api.a2s_info_batch(targets, want_players=True, probe=True),
        1,
    )
    assert result[0][0].max_players == 8 and result[0][1] == []
    monkeypatch.setattr(l4d2.a2s, "aplayers", AsyncMock(return_value=["player"]))
    result = await api.a2s_info_batch(targets, want_players=True, probe=True)
    assert result[0][1] == ["player"]
    assert api._cache[targets[0]][0] == expiry
    status.assert_awaited_once()


async def test_large_list_and_stale(monkeypatch):
    data = [
        {"host": "192.0.2.1", "port": 27000 + i, "id": str(i + 1)} for i in range(128)
    ]
    monkeypatch.setattr(
        query,
        "registry",
        SimpleNamespace(get=lambda _: data, group_names=["测试"]),
    )
    monkeypatch.setattr(query, "_snapshots", {})
    monkeypatch.setattr(config, "l4_list_player_limit", 50)
    monkeypatch.setattr(config, "l4_warm_groups", ["测试", "测试"])
    monkeypatch.setattr(config, "l4_stale_ttl", 90)
    fetch = AsyncMock(return_value=[(info(), []) for _ in data])
    monkeypatch.setattr(query.L4API, "a2s_info_batch", fetch)
    await query.warm_groups()
    fetch.assert_awaited_once()
    monkeypatch.setattr(query, "render_server_list", AsyncMock(return_value=b"img"))
    parts = [p async for p in query.iter_group_output("测试")]
    assert parts and not any(c.kwargs["want_players"] for c in fetch.await_args_list)
    fetch.return_value = [l4d2._offline_result(i) for i in range(128)]
    text = "".join([p async for p in query.iter_group_output("测试", is_img=False)])
    assert "秒前的列表" in text
    data[0]["port"] = 29000
    text = "".join([p async for p in query.iter_group_output("测试", is_img=False)])
    assert "秒前的列表" not in text


async def test_render_queue_budget(monkeypatch):
    lock = asyncio.Lock()
    monkeypatch.setattr(server_list, "_render_lock", lock)
    monkeypatch.setattr(config, "l4_render_timeout", 0.04)
    async with lock:
        assert await asyncio.wait_for(server_list._screenshot("queued"), 1) is None


async def test_slow_system_lookup_single_and_warmup(monkeypatch):
    monkeypatch.setattr(config, "l4_dns_timeout", 0.01)
    monkeypatch.setattr(config, "l4_group_timeout", 0.08)
    monkeypatch.setattr(config, "l4_single_dns_timeout", 0.5)

    async def slow(*_args, **_kwargs):
        await asyncio.sleep(0.06)
        return [(socket.AF_INET, 0, 0, "", ("192.0.2.5", 0))]

    dns = AsyncMock(side_effect=slow)
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", dns)
    monkeypatch.setattr(l4d2.a2s, "ainfo", AsyncMock(return_value=info()))
    monkeypatch.setattr(l4d2.a2s, "aplayers", AsyncMock(return_value=[]))
    api = l4d2.L4D2Api()
    await api.warm_dns({"warm.test"})
    assert api._dns["warm.test"][1] == "192.0.2.5"
    rows = await api.a2s_info_batch([("slow.test", 13002)])
    assert rows[0][0].max_players == 8
    assert dns.await_count == 2


async def test_health_and_snapshot(monkeypatch):
    api = l4d2.L4D2Api()
    monkeypatch.setattr(query, "L4API", api)
    monkeypatch.setattr(config, "l4_stale_ttl", 90)
    api._ttl = 0
    key = ("192.0.2.7", 27015)
    success = info()
    success.ping = 0.075
    monkeypatch.setattr(l4d2.a2s, "ainfo", AsyncMock(return_value=success))
    await api.a2s_info_batch([key], want_players=False, probe=True)
    monkeypatch.setattr(l4d2.a2s, "ainfo", AsyncMock(side_effect=TimeoutError()))
    out = await query._render_single(*key, is_img=False)
    assert "快照" in out and "超时" in out and "3/8" in out
    assert "1/2" in api.health.summary(key) and "75 ms" in api.health.summary(key)
    api.clear_cache()
    assert "快照" not in await query._render_single(*key, is_img=False)


def test_adaptive_health_bounds():
    from nonebot_plugin_l4d2_server.api.health import Health

    health = Health(16)
    health.adjust(20, 0, 15)
    assert health.limit == 12
    for _ in range(10):
        health.adjust(20, 8, 0)
    assert health.limit == 4
    for _ in range(10):
        health.adjust(20, 0, 0)
    assert health.limit == 16


def test_chapters_and_overrides(monkeypatch):
    from nonebot_plugin_l4d2_server.services.maps import map_label

    assert map_label("C1M2_streets") == "死亡中心 · 第2章"
    assert map_label("maps/l4d2_city17_03.bsp") == "城市17 · 第3章"
    assert map_label("自定义 1:天台") == "自定义 1:天台"
    monkeypatch.setattr(config, "l4_map_aliases", {"abc": "新地图"})
    assert map_label("abc_m4_end") == "新地图 · 第4章"
