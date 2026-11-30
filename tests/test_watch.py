"""``services.watch`` 恢复提醒的登记 / 复查 / 推送。"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

import nonebot_plugin_l4d2_server.services.watch as watch
import nonebot_plugin_l4d2_server.services.watch as watch_mod


@pytest.fixture()
def tmp_watch(tmp_path, monkeypatch):
    """把 watch.json 指到临时目录。"""
    monkeypatch.setattr(watch_mod, "_watch_path", lambda: tmp_path / "watch.json")
    yield tmp_path


@pytest.mark.usefixtures("tmp_watch")
async def test_add_watch_is_deduped() -> None:
    ok1 = await watch.add_watch(
        host="1.1.1.1",
        port=27015,
        target_group_id=100,
        user_id=7,
        label="云1",
    )
    ok2 = await watch.add_watch(
        host="1.1.1.1",
        port=27015,
        target_group_id=100,
        user_id=7,
        label="云1",
    )
    assert ok1 is True
    assert ok2 is False
    items = await watch.list_watches()
    assert len(items) == 1


@pytest.mark.usefixtures("tmp_watch")
async def test_add_watch_different_user_same_server() -> None:
    """同一台服被两个人关注，要各自记一条，都得被 @。"""
    await watch.add_watch(
        host="1.1.1.1",
        port=27015,
        target_group_id=100,
        user_id=7,
        label="云1",
    )
    await watch.add_watch(
        host="1.1.1.1",
        port=27015,
        target_group_id=100,
        user_id=8,
        label="云1",
    )
    assert len(await watch.list_watches()) == 2


@pytest.mark.usefixtures("tmp_watch")
async def test_add_watch_rejects_bad_endpoint() -> None:
    bad_host = await watch.add_watch(
        host="",
        port=27015,
        target_group_id=1,
        user_id=1,
        label="x",
    )
    assert bad_host is False
    bad_port = await watch.add_watch(
        host="1.1.1.1",
        port=0,
        target_group_id=1,
        user_id=1,
        label="x",
    )
    assert bad_port is False


@pytest.mark.usefixtures("tmp_watch")
async def test_remove_watch_by_endpoint() -> None:
    await watch.add_watch(
        host="1.1.1.1",
        port=27015,
        target_group_id=100,
        user_id=7,
        label="云1",
    )
    assert await watch.remove_watch("1.1.1.1", 27015) == 1
    assert await watch.list_watches() == []


@pytest.mark.usefixtures("tmp_watch")
async def test_watch_expires(monkeypatch) -> None:
    await watch.add_watch(
        host="1.1.1.1",
        port=27015,
        target_group_id=100,
        user_id=7,
        label="云1",
    )
    # 把 created_at 改到很久以前，TTL 应该把它丢掉
    items = await watch._load()
    items[0]["created_at"] = int(time.time()) - 90000
    await watch._save(items)
    monkeypatch.setattr(watch_mod.config, "l4_watch_ttl", 86400, raising=False)
    assert await watch.list_watches() == []


@pytest.mark.usefixtures("tmp_watch")
async def test_watch_max_drops_oldest(monkeypatch) -> None:
    monkeypatch.setattr(watch_mod.config, "l4_watch_max", 2, raising=False)
    for i in range(3):
        await watch.add_watch(
            host=f"1.1.1.{i}",
            port=27015,
            target_group_id=100,
            user_id=7,
            label=f"云{i}",
        )
    items = await watch.list_watches()
    assert len(items) == 2
    assert {it["host"] for it in items} == {"1.1.1.1", "1.1.1.2"}


@pytest.mark.usefixtures("tmp_watch")
async def test_run_watch_check_pushes_and_clears(monkeypatch) -> None:
    await watch.add_watch(
        host="1.1.1.1",
        port=27015,
        target_group_id=100,
        user_id=7,
        label="云1",
    )

    sent: list[dict] = []

    class FakeBot:
        async def send_group_msg(self, *, group_id, message) -> None:
            sent.append({"group_id": group_id, "message": str(message)})

    async def fake_ordered(ips, **_kwargs):
        return [
            (h, p, SimpleNamespace(max_players=8, server_name="Anne云服#1"), [])
            for h, p in ips
        ]

    import nonebot_plugin_l4d2_server.api as api_pkg

    monkeypatch.setattr(api_pkg.L4API, "a2s_info_batch_ordered", fake_ordered)

    n = await watch.run_watch_check(FakeBot())
    assert n == 1
    assert sent and sent[0]["group_id"] == 100
    assert "已恢复在线" in sent[0]["message"]
    # 推完要清掉，避免每轮重复 @
    assert await watch.list_watches() == []


@pytest.mark.usefixtures("tmp_watch")
async def test_run_watch_check_keeps_offline(monkeypatch) -> None:
    await watch.add_watch(
        host="1.1.1.1",
        port=27015,
        target_group_id=100,
        user_id=7,
        label="云1",
    )

    class FakeBot:
        async def send_group_msg(self, **_kwargs) -> None:
            raise AssertionError("离线时不应该推送")

    async def fake_ordered(ips, **_kwargs):
        return [
            (h, p, SimpleNamespace(max_players=0, server_name="服务器无响应"), [])
            for h, p in ips
        ]

    import nonebot_plugin_l4d2_server.api as api_pkg

    monkeypatch.setattr(api_pkg.L4API, "a2s_info_batch_ordered", fake_ordered)

    assert await watch.run_watch_check(FakeBot()) == 0
    assert len(await watch.list_watches()) == 1


@pytest.mark.usefixtures("tmp_watch")
async def test_register_watch_job_disabled() -> None:
    class FakeScheduler:
        def __init__(self) -> None:
            self.jobs = []

        def add_job(self, *args, **kwargs) -> None:
            self.jobs.append((args, kwargs))

    sched = FakeScheduler()
    cfg = SimpleNamespace(l4_watch_interval=0)
    assert watch.register_watch_job(sched, cfg) is False
    assert sched.jobs == []


@pytest.mark.usefixtures("tmp_watch")
async def test_register_watch_job_enabled() -> None:
    class FakeScheduler:
        def __init__(self) -> None:
            self.jobs = []

        def add_job(self, *args, **kwargs) -> None:
            self.jobs.append((args, kwargs))

    sched = FakeScheduler()
    cfg = SimpleNamespace(l4_watch_interval=180)
    assert watch.register_watch_job(sched, cfg) is True
    assert len(sched.jobs) == 1
    _args, kwargs = sched.jobs[0]
    assert kwargs["seconds"] == 180
    assert kwargs["id"] == watch.WATCH_JOB_ID
